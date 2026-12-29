"""Resolve exact local MOD pins into a preview plan, without activating anything."""
import argparse
import json
import os
from pathlib import Path
import stat
from tempfile import TemporaryDirectory

from mods import profile
from tools.mod_creator import canonical, validate


def private_library(library):
    library = Path(library)
    attrs = library.lstat()
    profile.need(stat.S_ISDIR(attrs.st_mode)
                 and not getattr(attrs, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
                 "expected a real private library directory")
    if os.name == "posix":
        profile.need(attrs.st_uid == os.geteuid() and not attrs.st_mode & 0o077, "library must be private")
    return library


def plan_library(library, selection):
    selected, _ = profile.read(Path(selection))
    return plan_library_selection(library, selected)


def _validated_pins(selected):
    profile.fields(selected, "schema pins", "selection")
    pins = selected["pins"]
    profile.need(type(selected["schema"]) is int and selected["schema"] == 1
                 and isinstance(pins, dict) and len(pins) <= 256, "invalid profile")
    for mod_id, pin in pins.items():
        profile.fields(pin, "version sha256 enabled", "pin")
        digest = pin["sha256"]
        profile.need(profile.identity(mod_id) and profile.version(pin["version"])
                     and isinstance(digest, str) and profile.DIGEST.fullmatch(digest)
                     and type(pin["enabled"]) is bool, "invalid pin")
    profile.check_enabled_count(sum(pin["enabled"] for pin in pins.values()))
    return pins


def review_library_preset(library, selection, *, include_disabled_details=False, expected_digest=None):
    """Report exact missing pins, or a plan with optional read-only disabled-pin details."""
    selected, digest = profile.read(Path(selection))
    profile.need(expected_digest is None or digest == expected_digest, "上次收到的预设文件已变化")
    pins = _validated_pins(selected)
    try:
        library = private_library(library)
    except FileNotFoundError:
        library = None
    missing = []
    for mod_id, pin in sorted(pins.items()):
        if library is not None:
            try:
                (library / (pin["sha256"] + ".json")).lstat()
                continue
            except FileNotFoundError:
                pass
        missing.append({"id": mod_id, "version": pin["version"], "sha256": pin["sha256"]})
    if missing:
        return {"missing": missing, "plan": None}
    if not pins:
        return {"missing": [], "plan": {"schema": 1, "ordered": [], "disabled": []}}
    plan = plan_library_selection(library, selected)
    if include_disabled_details:
        plan["disabled_records"] = [
            {"id": name, "version": pins[name]["version"], "sha256": pins[name]["sha256"]}
            for name in plan["disabled"]
        ]
    return {"missing": [], "plan": plan}


def plan_library_selection(library, selected):
    """Validate an in-memory exact selection through the existing preview planner."""
    library = private_library(library)
    pins = _validated_pins(selected)
    with TemporaryDirectory(prefix="mod-profile-") as folder:
        bundle = Path(folder)
        descriptors, states = [], {}
        for mod_id, pin in sorted(pins.items()):
            digest = pin["sha256"]
            manifest = library / (digest + ".json")
            content, actual = profile.read(manifest)
            profile.need(actual == digest and content.get("id") == mod_id, "library pin SHA or identity mismatch")
            copy = bundle / (mod_id + ".json")
            copy.write_bytes(canonical(content))
            _, descriptor = validate(copy)
            profile.need(descriptor["sha256"] == digest and descriptor["version"] == pin["version"],
                         "library pin version or canonical hash mismatch")
            descriptors.append(descriptor)
            states[mod_id] = pin["enabled"]
        (bundle / "catalog.json").write_bytes(canonical({"schema": 1, "modules": descriptors}))
        (bundle / "profile.json").write_bytes(canonical({"schema": 1, "states": states}))
        result = profile.plan(bundle)
        for item in result["ordered"]:
            item["file"] = item["sha256"] + ".json"
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("library", type=Path)
    parser.add_argument("selection", type=Path, help="JSON: schema=1, pins={id: {version, sha256, enabled}}")
    args = parser.parse_args()
    try:
        print(json.dumps(plan_library(args.library, args.selection), ensure_ascii=False, indent=2))
    except (OSError, ValueError, RecursionError) as error:
        parser.exit(1, f"无法生成 MOD 预览计划：{error}\n")


if __name__ == "__main__":
    main()
