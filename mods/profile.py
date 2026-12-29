"""Offline metadata and selected data manifests. No game, installation or hooks."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import stat

MAX = 65_536
IDENT = re.compile(r"[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*")
DIGEST = re.compile(r"[0-9a-f]{64}")


class Invalid(ValueError):
    pass


class DependencyNotSelected(Invalid):
    """A declared exact dependency was not among the enabled explicit pins."""

    def __init__(self, module_id, dependency_id, version):
        self.dependency_id = dependency_id
        self.version = version
        super().__init__(f"{module_id}: enable dependency {dependency_id} at version {version}")


class DependencyVersionMismatch(Invalid):
    """The dependency is selected, but not at the exact required version."""

    def __init__(self, module_id, dependency_id, required_version, selected_version):
        self.module_id = module_id
        self.dependency_id = dependency_id
        self.required_version = required_version
        self.selected_version = selected_version
        super().__init__(
            f"{module_id}: {dependency_id} must be version {required_version} (selected {selected_version})"
        )


def need(ok, label):
    if not ok:
        raise Invalid(label)


def identity(value):
    return isinstance(value, str) and len(value) <= 48 and bool(IDENT.fullmatch(value)) and not value.startswith("uf.")


def version(value):
    return type(value) is int and 1 <= value <= 2_147_483_647


def no_duplicates(entries):
    result = {}
    for key, value in entries:
        need(key not in result, f"duplicate JSON key: {key}")
        result[key] = value
    return result


def reject_constant(value):
    raise Invalid(f"non-JSON number: {value}")


def read(path):
    need(stat.S_ISREG(path.lstat().st_mode), f"not a regular file: {path.name}")
    with path.open("rb") as file:
        data = file.read(MAX + 1)
    need(len(data) <= MAX, f"oversized: {path.name}")
    try:
        value = json.loads(data.decode("utf-8"), object_pairs_hook=no_duplicates, parse_constant=reject_constant)
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise Invalid(f"{path.name}: {exc}") from exc
    need(isinstance(value, dict), f"expected JSON object: {path.name}")
    return value, hashlib.sha256(data).hexdigest()


def fields(value, keys, label):
    need(isinstance(value, dict) and set(value) == set(keys.split()), f"{label}: invalid fields")


def plan(root):
    root = Path(root)
    need(root.is_dir() and not root.is_symlink(), "expected a local, non-symlink bundle directory")
    catalog, _ = read(root / "catalog.json")
    profile, _ = read(root / "profile.json")
    fields(catalog, "schema modules", "catalog")
    fields(profile, "schema states", "profile")
    need(type(catalog["schema"]) is int and catalog["schema"] == 1 and
         type(profile["schema"]) is int and profile["schema"] == 1, "unsupported schema")
    need(isinstance(catalog["modules"], list) and len(catalog["modules"]) <= 256, "invalid module list")
    modules = {}
    for spec in catalog["modules"]:
        fields(spec, "id version sha256 requires conflicts", "module")
        name = spec["id"]
        need(identity(name) and name not in modules, f"invalid or duplicate module: {name}")
        need(version(spec["version"]), f"{name}: invalid version")
        sha = spec["sha256"]
        need(isinstance(sha, str) and DIGEST.fullmatch(sha), f"{name}: invalid SHA-256")
        deps, conflicts = spec["requires"], spec["conflicts"]
        need(isinstance(deps, dict) and all(identity(k) and version(v) for k, v in deps.items()),
             f"{name}: invalid requirements")
        need(isinstance(conflicts, list) and all(identity(k) for k in conflicts)
             and len(set(conflicts)) == len(conflicts) and name not in conflicts, f"{name}: invalid conflicts")
        modules[name] = spec
    states = profile["states"]
    need(isinstance(states, dict) and all(k in modules and type(v) is bool for k, v in states.items()),
         "unknown module or non-boolean profile state")
    enabled = {k for k, v in states.items() if v}
    need(len(enabled) <= 32, "too many enabled modules")
    edges = {}
    for name in sorted(enabled):
        spec = modules[name]
        for other in sorted(enabled.intersection(spec["conflicts"])):
            raise Invalid(f"conflict: {name} / {other}")
        for other, exact in sorted(spec["requires"].items()):
            if other not in enabled:
                raise DependencyNotSelected(name, other, exact)
            actual = modules[other]["version"]
            if actual != exact:
                raise DependencyVersionMismatch(name, other, exact, actual)
        edges[name] = set(spec["requires"])
    ordered = []
    while edges:
        ready = min((k for k, deps in edges.items() if not deps), default=None)
        if ready is None:
            # Every remaining module has a dependency. Drop the prefix leading into the cycle.
            path = []
            node = min(edges)
            while node not in path:
                path.append(node)
                node = min(edges[node])
            cycle = path[path.index(node):] + [node]
            raise Invalid("dependency cycle: " + " -> ".join(cycle))
        spec = modules[ready]
        filename = ready + ".json"  # Never a user-supplied path.
        data, sha = read(root / filename)
        # Match existing declarative UF envelope. The platform does not interpret game-owned fields.
        game_deps = data.get("requires", {})
        need(isinstance(game_deps, dict) and all(version(v) for v in game_deps.values()),
             f"{ready}: invalid manifest dependency version")
        need(data.get("id") == ready and version(data.get("version")) and data["version"] == spec["version"]
             and type(data.get("schema")) is int and data["schema"] == 1 and data.get("default_enabled") is False
             and game_deps == spec["requires"], f"{ready}: manifest identity/version/requirements mismatch")
        need(sha == spec["sha256"], f"{ready}: SHA-256 mismatch")
        ordered.append({"id": ready, "version": spec["version"], "sha256": sha, "file": filename})
        del edges[ready]
        for deps in edges.values():
            deps.discard(ready)
    return {"schema": 1, "ordered": ordered, "disabled": sorted(modules.keys() - enabled)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("bundle", help="local, stable directory; read only")
    args = parser.parse_args()
    try:
        print(json.dumps(plan(args.bundle), ensure_ascii=False, indent=2))
    except (OSError, Invalid) as exc:
        parser.exit(1, f"invalid MOD selection: {exc}\n")


if __name__ == "__main__":
    main()
