"""Local MIRA experiment: derive a locked profile, without consulting any source.

Catalog/profile inputs and outputs use the existing resolver's shape. Edit
records are in-process experiment arguments, not an import/export protocol.
The existing resolver still validates manifest bytes, conflicts and load order.
"""
from copy import deepcopy

from mods.profile import DIGEST, fields, identity, need, version


def _check_spec(spec):
    fields(spec, "id version sha256 requires conflicts", "locked module")
    need(identity(spec["id"]) and version(spec["version"]), "invalid module identity/version")
    digest = spec["sha256"]
    need(isinstance(digest, str) and DIGEST.fullmatch(digest), "invalid locked digest")
    deps = spec["requires"]
    need(isinstance(deps, dict) and
         all(identity(name) and version(pin) for name, pin in deps.items()),
         "invalid dependency locks")
    conflicts = spec["conflicts"]
    need(isinstance(conflicts, list) and all(identity(name) for name in conflicts) and
         len(set(conflicts)) == len(conflicts) and spec["id"] not in conflicts,
         "invalid conflict locks")


def _check_dependencies(modules, states):
    enabled = {name for name, state in states.items() if state}
    need(len(enabled) <= 32, "too many enabled modules")
    for name in sorted(enabled):
        for dep, pin in sorted(modules[name]["requires"].items()):
            need(dep in enabled and modules[dep]["version"] == pin,
                 f"{name}: enable dependency {dep} at version {pin}")


def derive_locked(catalog, profile, edits):
    """Return new (catalog, profile) without mutating the parent or querying a feed.

    `disable` takes an ID. `replace` takes a complete lock for an enabled ID.
    `add` takes a complete lock for a new or disabled ID; a disabled ID may
    only be re-added with the same lock. To upgrade it, add and then replace.
    Edits execute in caller order; dependencies are validated after the batch,
    so an explicit dependency and dependent upgrade can happen together.
    """
    fields(catalog, "schema modules", "catalog")
    fields(profile, "schema states", "profile")
    need(all(type(doc["schema"]) is int and doc["schema"] == 1
             for doc in (catalog, profile)), "unsupported schema")
    need(isinstance(catalog["modules"], list) and len(catalog["modules"]) <= 256,
         "invalid module list")
    modules = {}
    for spec in deepcopy(catalog["modules"]):
        _check_spec(spec)
        name = spec["id"]
        need(name not in modules, f"duplicate module: {name}")
        modules[name] = spec
    states = profile["states"]
    need(isinstance(states, dict) and all(name in modules and type(value) is bool
                                         for name, value in states.items()),
         "invalid locked profile state")
    states = states.copy()
    _check_dependencies(modules, states)

    for edit in edits:
        op = edit.get("op") if isinstance(edit, dict) else None
        if op == "disable":
            fields(edit, "op id", "disable")
            name = edit["id"]
            need(identity(name) and name in modules, "unknown module to disable")
            states[name] = False
        elif op in ("add", "replace"):
            fields(edit, "op lock", op)
            spec = edit["lock"]
            _check_spec(spec)
            name = spec["id"]
            if op == "replace":
                need(states.get(name) is True, f"{name}: replace requires an enabled module")
            else:
                need(states.get(name) is not True, f"{name}: already enabled")
                need(name not in modules or modules[name] == spec,
                     f"{name}: re-add requires the original lock")
            modules[name] = deepcopy(spec)
            states[name] = True
        else:
            need(False, "unknown profile edit")
    need(len(modules) <= 256, "too many locked modules")
    _check_dependencies(modules, states)
    return dict(schema=1, modules=list(modules.values())), dict(schema=1, states=states)
