"""Inspect and derive local MIRA Assembly Field compositions (experiment only)."""

import argparse
import json
import os
from pathlib import Path
import re
import stat
import sys


DEMO = Path(__file__).resolve().parents[1]
SLOTS = {
    "terrain": "terrain.cells",
    "orders": "units.orders",
    "routes": "routes.cardinal",
    "fog": "vision.tiles",
    "snapshot": "snapshot.unit_tiles",
}
CONTRACT = 1
MAX_SELECTION_BYTES = 16 * 1024  # Same external recipe limit as Assembly Player.
RELAY_TERRAIN = "canal_crossings"
RELAY_SITES = ("east_relay", "lower_relay", "split_relay")


class ComponentUnavailable(ValueError):
    """A composition names a component that this local build cannot use."""

    def __init__(self, slot, description):
        super().__init__(description)
        self.slot = slot


class ComponentIncompatible(ValueError):
    """A known provider cannot fulfill this composition slot's contract."""

    def __init__(self, slot, description):
        super().__init__(description)
        self.slot = slot


def _ordinary_local_path(path, *, new_file=False):
    candidate = path.absolute()
    if new_file and (".." in candidate.parts or candidate.is_reserved()):
        raise ValueError("choose a new ordinary local file")
    if candidate.as_posix().startswith("//"):
        raise ValueError("choose a local manifest file, not a network path")
    if os.name == "nt":
        from ctypes import WinDLL, c_uint, c_wchar_p
        drive_type = WinDLL("kernel32", use_last_error=True).GetDriveTypeW
        drive_type.argtypes = (c_wchar_p,)
        drive_type.restype = c_uint
        if drive_type(candidate.anchor) not in (2, 3, 5, 6):
            raise ValueError("choose a local manifest file, not a network drive")
        if any(":" in part for part in candidate.parts[1:]):
            raise ValueError("choose an ordinary local manifest file")
    # Do not look inside a redirected parent or symlink.
    checked = (*reversed(candidate.parents),) if new_file else (*reversed(candidate.parents), candidate)
    for part in checked:
        info = part.lstat()
        if part.is_symlink() or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("choose a manifest that is not redirected")
    if new_file:
        if not candidate.parent.is_dir():
            raise ValueError("choose an existing local directory")
    elif not candidate.is_file():
        raise ValueError("choose an ordinary local manifest file")
    return candidate


def _local_manifest(path):
    """Require an ordinary local file before validating a received manifest."""
    return _ordinary_local_path(path)


def _unique_fields(pairs):
    values = {}
    for key, value in pairs:
        if key in values:
            raise ValueError("duplicate JSON field in Assembly data")
        values[key] = value
    return values


def _read_with_schemas(path, allowed, *, limit=None):
    with path.open("rb") as stream:
        payload = stream.read() if limit is None else stream.read(limit + 1)
    if limit is not None and len(payload) > limit:
        raise ValueError(f"{path}: composition exceeds {limit // 1024} KiB")
    value = json.loads(payload.decode("utf-8"), object_pairs_hook=_unique_fields)
    if not isinstance(value, dict) or type(value.get("schema")) is not int or value["schema"] not in allowed:
        choices = " or ".join(f"schema-{version}" for version in allowed)
        raise ValueError(f"{path}: expected an assembly {choices} object")
    return value


def _read_schema_1(path):
    return _read_with_schemas(path, (1,))


def _read_composition(path):
    return _read_with_schemas(path, (1, 2), limit=MAX_SELECTION_BYTES)


def _providers(path):
    providers = _read_schema_1(path).get("providers")
    if not isinstance(providers, dict):
        raise ValueError(f"{path}: expected a providers object")
    for provider_id, info in providers.items():
        if (not provider_id or not isinstance(info, dict)
                or not isinstance(info.get("capability"), str) or not info["capability"]
                or type(info.get("contract")) is not int
                or not isinstance(info.get("script"), str)):
            raise ValueError(f"{path}: malformed provider {provider_id!r}")
    return providers


def _available(root, info):
    script = info["script"]
    if (not script.endswith(".gd") or "/" in script or "\\" in script or ":" in script):
        return False
    path = root / script
    return not path.is_symlink() and path.is_file()


def _alternatives(root, providers, capability):
    return ", ".join(sorted(
        name for name, info in providers.items()
        if info["capability"] == capability and info["contract"] == CONTRACT and _available(root, info)
    )) or "(none installed)"


def _check(root, providers, composition, *, replace_unavailable=None):
    has_relay_site = composition["schema"] == 2
    expected = {"schema", *SLOTS} | ({"relay_site"} if has_relay_site else set())
    if set(composition) != expected:
        raise ValueError("composition fields do not match its schema")
    if has_relay_site and (composition["terrain"] != RELAY_TERRAIN
                           or composition["relay_site"] not in RELAY_SITES):
        raise ValueError("schema-2 requires one of the two fixed relay sites on Canal Crossings")
    for slot, capability in SLOTS.items():
        provider_id = composition[slot]
        if slot == "fog" and provider_id is None:
            continue
        suggestion = f"available {capability} providers: {_alternatives(root, providers, capability)}"
        if not isinstance(provider_id, str):
            raise ValueError(f"{slot}: unknown provider {provider_id!r}; {suggestion}")
        replaceable = slot == replace_unavailable and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", provider_id)
        if provider_id not in providers:
            if replaceable:
                continue
            raise ComponentUnavailable(slot, f"{slot}: unknown provider {provider_id!r}; {suggestion}")
        info = providers[provider_id]
        if (info["capability"], info["contract"]) != (capability, CONTRACT):
            raise ComponentIncompatible(
                slot, f"{slot}: {provider_id!r} declares {info['capability']} contract {info['contract']}; "
                f"expected {capability} contract {CONTRACT}; {suggestion}"
            )
        if not _available(root, info):
            if replaceable:
                continue
            raise ComponentUnavailable(slot, f"{slot}: {provider_id!r} has no local demo script; {suggestion}")


def new_selection():
    """Start with this workbench's known components, not an existing composition file."""
    return {
        "schema": 1, "terrain": "chunk_map", "orders": "rts_units",
        "routes": "grid_astar", "fog": "simple_fog", "snapshot": "local_json",
    }


def _write_selection(output, value):
    payload = json.dumps(value, indent=2, ensure_ascii=False) + "\n"
    with output.open("x", encoding="utf-8", newline="\n") as file:
        file.write(payload)


def derive_child(parent, *, terrain=None, routes=None, fog=None, relay_site=None):
    """Make a new choice. An explicit relay upgrades it; leaving Canal Crossings removes it."""
    child = dict(parent)
    if terrain is not None:
        child["terrain"] = terrain
    if routes is not None:
        child["routes"] = routes
    if fog is not None:
        child["fog"] = None if fog.casefold() == "none" else fog
    if relay_site is not None:
        child["schema"] = 2
        child["relay_site"] = relay_site
    elif child["terrain"] != RELAY_TERRAIN and child["schema"] == 2:
        child["schema"] = 1
        child.pop("relay_site")
    return child


def validated_derivative(root, providers, parent, *, terrain=None, routes=None, fog=None, relay_site=None):
    """Apply the existing CLI contract for exactly one explicitly replaced missing slot."""
    changes = [slot for slot, value in (("terrain", terrain), ("routes", routes), ("fog", fog))
               if value is not None]
    replaceable = changes[0] if len(changes) == 1 and relay_site is None else None
    _check(root, providers, parent, replace_unavailable=replaceable)
    child = derive_child(parent, terrain=terrain, routes=routes, fog=fog, relay_site=relay_site)
    _check(root, providers, child)
    return child


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Inspect local demo providers or write a new composition; never loads game code.",
    )
    parser.add_argument("--catalog", type=Path, default=DEMO / "components.json",
                        help="demo-local components.json (default: bundled catalog)")
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("list", help="show providers, compatibility and local script availability")
    validate = sub.add_parser("validate", help="check an existing local composition without opening Godot")
    validate.add_argument("composition", type=Path, help="existing local JSON; no output or edits")
    derive = sub.add_parser(
        "derive", help="write a new composition without changing its parent",
        epilog="To replace a single unavailable component, give only its explicit slot option and a new output.",
    )
    derive.add_argument("--parent", type=Path, default=DEMO / "composition.json",
                        help="parent composition (default: bundled composition.json)")
    derive.add_argument("--terrain", help="choose an installed terrain provider ID")
    derive.add_argument("--relay-site", choices=RELAY_SITES, help="choose a fixed Canal Crossings relay challenge")
    derive.add_argument("--routes", help="choose a compatible routes provider")
    derive.add_argument("--fog", help="choose a compatible vision provider, or 'none'")
    derive.add_argument("--output", type=Path, required=True, help="new file; existing paths are refused")
    args = parser.parse_args(argv)
    try:
        if args.action == "validate":
            composition = _local_manifest(args.composition)
            catalog = _local_manifest(args.catalog)
            _check(catalog.parent, _providers(catalog), _read_composition(composition))
            print("Local composition is compatible; no code was loaded. Play to verify behavior.")
            return 0

        root = args.catalog.parent
        providers = _providers(args.catalog)
        if args.action == "list":
            for name, info in sorted(providers.items()):
                compatible = info["capability"] in SLOTS.values() and info["contract"] == CONTRACT
                status = ("incompatible" if not compatible else
                          "installed" if _available(root, info) else "missing local script")
                print(f"{name}: {info['capability']} contract {info['contract']} ({status})")
            return 0

        parent = _read_composition(args.parent)
        child = validated_derivative(root, providers, parent, terrain=args.terrain,
                                     routes=args.routes, fog=args.fog, relay_site=args.relay_site)
        _write_selection(args.output, child)
        print(f"Wrote {args.output}. The parent is unchanged; no game was launched.")
        return 0
    except FileExistsError:
        print(f"compose_demo: output already exists: {args.output}; choose a new file", file=sys.stderr)
    except (OSError, ValueError) as exc:
        print(f"compose_demo: {exc}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
