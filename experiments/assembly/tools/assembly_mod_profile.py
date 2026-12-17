"""Experimental bridge from a verified local MOD profile to Assembly JSON."""
import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
import stat
import sys
from tempfile import TemporaryDirectory

from mods import profile
from mods.import_package import import_package
from mods.library_profiles import plan_library, private_library
from tools.mod_creator import archive, validate
if __package__:
    from . import compose_demo
else:
    import compose_demo


@dataclass(frozen=True)
class ImportedChoice:
    mod_id: str
    version: int
    sha256: str


def imported_choices(library: Path) -> list[ImportedChoice]:
    """List canonical Assembly records from one explicitly supplied private library."""
    library = private_library(library)
    choices = []
    with os.scandir(library) as entries:
        for index, entry in enumerate(entries):
            if index >= 512:
                break
            digest = entry.name.removesuffix(".json")
            if entry.name != digest + ".json" or not profile.DIGEST.fullmatch(digest):
                continue
            path = Path(entry.path)
            try:
                attrs = entry.stat(follow_symlinks=False)
                if (not stat.S_ISREG(attrs.st_mode)
                        or getattr(attrs, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                    continue
                data, actual = profile.read(path)
                if actual != digest or "assembly_selection" not in data:
                    continue
                _, record = validate(path)
                if record["sha256"] != digest:
                    continue
            except (OSError, ValueError, RecursionError):
                continue
            choices.append(ImportedChoice(record["id"], record["version"], digest))
    return sorted(choices, key=lambda item: (item.mod_id, item.version, item.sha256))


def _selection_values(manifest: dict) -> dict:
    values = manifest.get("assembly_selection")
    profile.need(isinstance(values, dict) and values and set(values) <= {"routes", "fog"},
                 "Assembly selection must contain routes and/or fog only")
    if "routes" in values:
        profile.need(isinstance(values["routes"], str), "Assembly routes must be a bundled ID")
    if "fog" in values:
        profile.need(values["fog"] is None or isinstance(values["fog"], str),
                     "Assembly fog must be a bundled ID or null")
    return values


def export_assembly_mod(destination: Path, mod_id: str, version: int, selection: dict) -> dict:
    """Package only the explicitly selected, bundled Assembly switches."""
    destination = Path(destination)
    if destination.suffix.lower() != ".zip" or destination.name.lower().endswith(".mira-assembly.zip"):
        raise ValueError("请选择普通 .zip 文件名，不是 .mira-assembly.zip 作品包。")
    choices = _selection_values({"assembly_selection": selection})
    catalog = compose_demo.DEMO / "components.json"
    compose_demo._check(catalog.parent, compose_demo._providers(catalog),
                        {**compose_demo.new_selection(), **choices})
    manifest = {"schema": 1, "id": mod_id, "version": version, "provider": "content",
                "default_enabled": False, "requires": {}, "assembly_selection": choices}
    with TemporaryDirectory(prefix="mira-mod-export-") as scratch:
        source = Path(scratch) / "mod.json"
        source.write_text(json.dumps(manifest), encoding="utf-8")
        payload, descriptor = validate(source)
    package = archive(payload, descriptor)
    with destination.open("xb") as output:
        output.write(package)
    return descriptor


def import_assembly_mod(package: Path, library: Path) -> ImportedChoice:
    """Validate one explicitly selected data archive before adding it to the chosen library."""
    package = Path(package)
    path = str(package).replace("\\", "/")
    profile.need(package.is_absolute() and not path.startswith("//")
                 and package.suffix.lower() == ".zip"
                 and not package.name.lower().endswith(".mira-assembly.zip"),
                 "choose a local Assembly MOD ZIP, not a Composer work bundle")
    info = package.lstat()
    profile.need(stat.S_ISREG(info.st_mode)
                 and not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
                 "MOD ZIP must be a regular non-link file")
    library = private_library(library)
    catalog = compose_demo.DEMO / "components.json"
    providers = compose_demo._providers(catalog)

    def require_assembly_content(manifest):
        fields = _selection_values(manifest)
        compose_demo._check(catalog.parent, providers, {**compose_demo.new_selection(), **fields})

    descriptor = import_package(package, library, require_content=require_assembly_content)
    return ImportedChoice(descriptor["id"], descriptor["version"], descriptor["sha256"])


def _prepare(library: Path, pins: Path, base: dict) -> tuple[dict, str | None]:
    catalog = compose_demo.DEMO / "components.json"
    providers = compose_demo._providers(catalog)
    compose_demo._check(catalog.parent, providers, base)
    plan = plan_library(library, pins)
    selected = None
    values = {}
    for item in plan["ordered"]:
        # Re-read only by the validated content address and verify the original bytes.
        manifest, digest = profile.read(library / (item["sha256"] + ".json"))
        profile.need(digest == item["sha256"], "enabled MOD changed after planning")
        if "assembly_selection" not in manifest:
            continue
        profile.need(selected is None, "enable at most one Assembly selection MOD")
        values = _selection_values(manifest)
        selected = item["id"]

    # Use the same bundled provider checks as the unmodified composition CLI.
    child = {**base, **values}
    compose_demo._check(catalog.parent, providers, child)
    return child, selected


def apply(library: Path, pins: Path, parent: Path, output: Path) -> str | None:
    """Produce an ordinary standalone composition, never run or mutate a game."""
    parent_data = compose_demo._read_composition(parent)
    child, selected = _prepare(library, pins, parent_data)
    compose_demo._write_selection(output, child)
    return selected


def apply_imported_choice(library: Path, *, mod_id: str, version: int, sha256: str,
                          draft: dict) -> dict:
    """Try just the selected imported MOD in a draft; no activation/save side effects."""
    library = private_library(library)
    profile.need(profile.identity(mod_id) and profile.version(version)
                 and isinstance(sha256, str) and profile.DIGEST.fullmatch(sha256), "invalid MOD pin")
    attrs = (library / (sha256 + ".json")).lstat()
    profile.need(stat.S_ISREG(attrs.st_mode)
                 and not getattr(attrs, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
                 "selected MOD must be a regular non-link file")
    with TemporaryDirectory(prefix="mira-try-local-mod-") as scratch:
        pins = Path(scratch) / "pins.json"
        pins.write_text(json.dumps({"schema": 1, "pins": {mod_id: {
            "version": version, "sha256": sha256, "enabled": True,
        }}}), encoding="utf-8")
        child, selected = _prepare(library, pins, draft)
    profile.need(selected == mod_id, "selected MOD does not contain Assembly routes or fog")
    return child


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("library", type=Path)
    parser.add_argument("pins", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--parent", type=Path, default=compose_demo.DEMO / "composition.json")
    args = parser.parse_args(argv)
    try:
        selected = apply(args.library, args.pins, args.parent, args.output)
    except (OSError, ValueError, RecursionError) as exc:
        print(f"Cannot prepare Assembly composition: {exc}", file=sys.stderr)
        return 1
    print(f"Assembly composition prepared (MOD: {selected or 'none'}); the game was not started.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
