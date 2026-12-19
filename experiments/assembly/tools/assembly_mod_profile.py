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
from mods.import_package import import_package, verify_package
from mods.library_profiles import plan_library, private_library, review_library_preset
from tools.mod_creator import archive, canonical, validate
if __package__:
    from . import compose_demo
else:
    import compose_demo


@dataclass(frozen=True)
class ImportedChoice:
    mod_id: str
    version: int
    sha256: str


def _matching_choices(library: Path, match) -> list[ImportedChoice]:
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
                if actual != digest or not match(data):
                    continue
                _, record = validate(path)
                if record["sha256"] != digest:
                    continue
            except (OSError, ValueError, RecursionError):
                continue
            choices.append(ImportedChoice(record["id"], record["version"], digest))
    return sorted(choices, key=lambda item: (item.mod_id, item.version, item.sha256))


def imported_choices(library: Path) -> list[ImportedChoice]:
    """List canonical Assembly records from one explicitly supplied private library."""
    return _matching_choices(library, lambda data: "assembly_selection" in data)


def _pin_path(library, selected):
    profile.need(profile.identity(selected.mod_id) and profile.version(selected.version)
                 and isinstance(selected.sha256, str) and profile.DIGEST.fullmatch(selected.sha256),
                 "invalid MOD pin")
    path = library / (selected.sha256 + ".json")
    attrs = path.lstat()
    profile.need(stat.S_ISREG(attrs.st_mode)
                 and not getattr(attrs, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
                 "selected MOD must be a regular non-link file")
    return path


def _exact_manifest(library, selected):
    path = _pin_path(library, selected)
    data, digest = profile.read(path)
    _, record = validate(path)
    profile.need(digest == record["sha256"] == selected.sha256
                 and (record["id"], record["version"]) == (selected.mod_id, selected.version),
                 "library pin SHA or identity mismatch")
    return data


def _required_support(library, main):
    data = _exact_manifest(library, main)
    _selection_values(data)
    declared = data.get("requires", {})
    profile.need(len(declared) == 1, "创作器只支持一项直接依赖，不会自动选择依赖")
    return next(iter(declared.items()))


def dependency_request(library: Path, main: ImportedChoice) -> tuple[str, int]:
    """Read only the verified main pin's one declared direct dependency."""
    return _required_support(private_library(library), main)


def _is_support(data):
    return "assembly_selection" not in data and not data.get("requires", {})


def dependency_choices(library: Path, main: ImportedChoice) -> list[ImportedChoice]:
    """Show existing exact-version leaf support packages; never select one."""
    library = private_library(library)
    needed = _required_support(library, main)
    return _matching_choices(library, lambda data: _is_support(data)
                             and (data.get("id"), data.get("version")) == needed)


class NonAssemblyContentError(profile.Invalid):
    """A verified data MOD has no Assembly route/fog selection."""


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


def export_assembly_mod(destination: Path, mod_id: str, version: int, selection: dict, *,
                        support_zip: Path | None = None, expected_support: ImportedChoice | None = None) -> dict:
    """Package only the explicitly selected, bundled Assembly switches."""
    destination = Path(destination)
    if destination.suffix.lower() != ".zip" or destination.name.lower().endswith(".mira-assembly.zip"):
        raise ValueError("请选择普通 .zip 文件名，不是 .mira-assembly.zip 作品包。")
    choices = _selection_values({"assembly_selection": selection})
    catalog = compose_demo.DEMO / "components.json"
    compose_demo._check(catalog.parent, compose_demo._providers(catalog),
                        {**compose_demo.new_selection(), **choices})
    profile.need(expected_support is None or support_zip is not None, "没有选择支持 ZIP")
    requires = {}
    if support_zip is not None:
        support = verify_support_zip(support_zip)
        profile.need(expected_support is None or support == expected_support,
                     "所选支持 ZIP 在预览后已变化，请重新选择")
        requires[support.mod_id] = support.version
    manifest = {"schema": 1, "id": mod_id, "version": version, "provider": "content",
                "default_enabled": False, "requires": requires, "assembly_selection": choices}
    with TemporaryDirectory(prefix="mira-mod-export-") as scratch:
        source = Path(scratch) / "mod.json"
        source.write_text(json.dumps(manifest), encoding="utf-8")
        payload, descriptor = validate(source)
    package = archive(payload, descriptor)
    with destination.open("xb") as output:
        output.write(package)
    return descriptor


def _local_mod_zip(package: Path) -> Path:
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
    return package


def import_assembly_mod(package: Path, library: Path) -> ImportedChoice:
    """Validate one explicitly selected data archive before adding it to the chosen library."""
    package = _local_mod_zip(package)
    library = private_library(library)
    catalog = compose_demo.DEMO / "components.json"
    providers = compose_demo._providers(catalog)

    def require_assembly_content(manifest):
        if "assembly_selection" not in manifest:
            raise NonAssemblyContentError("Assembly selection must contain routes and/or fog only")
        fields = _selection_values(manifest)
        compose_demo._check(catalog.parent, providers, {**compose_demo.new_selection(), **fields})

    descriptor = import_package(package, library, require_content=require_assembly_content)
    return ImportedChoice(descriptor["id"], descriptor["version"], descriptor["sha256"])


_SUPPORT_ZIP_FIELDS = {"schema", "id", "version", "provider", "default_enabled",
                       "requires", "work_time_factor"}


def _require_simple_support(data):
    profile.need(_is_support(data) and set(data) <= _SUPPORT_ZIP_FIELDS,
                 "依赖 ZIP 仅接受简单 data 清单，不支持嵌套依赖、组装选项、植物或配方")


def verify_support_zip(package: Path) -> ImportedChoice:
    """Identify an explicit leaf support ZIP without touching any library."""
    record = verify_package(_local_mod_zip(package), require_content=_require_simple_support)
    return ImportedChoice(record["id"], record["version"], record["sha256"])


def import_support_zip(package: Path, library: Path, main: ImportedChoice) -> ImportedChoice:
    """Import only a verified main MOD's single, leaf, data-only dependency."""
    package = _local_mod_zip(package)
    library = private_library(library)
    needed = _required_support(library, main)

    def require_support(data):
        # Re-check the original exact main record at the import boundary. The
        # generic importer validated canonical bytes and the catalog first.
        profile.need(_required_support(library, main) == needed, "主 MOD 的依赖已变化")
        profile.need((data["id"], data["version"]) == needed,
                     f"依赖 ZIP 必须为 {needed[0]} 版本 {needed[1]}")
        _require_simple_support(data)

    record = import_package(package, library, require_content=require_support)
    return ImportedChoice(record["id"], record["version"], record["sha256"])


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
                          draft: dict, dependency: ImportedChoice | None = None) -> dict:
    """Validate the selected Assembly MOD and optional explicitly pinned leaf support."""
    library = private_library(library)
    main = ImportedChoice(mod_id, version, sha256)
    _pin_path(library, main)
    chosen = (main,)
    if dependency is not None:
        needed = _required_support(library, main)
        profile.need((dependency.mod_id, dependency.version) == needed,
                     f"依赖必须为 {needed[0]} 版本 {needed[1]}")
        profile.need(_is_support(_exact_manifest(library, dependency)),
                     "创作器不支持嵌套依赖或第二套 Assembly 选项")
        chosen = (main, dependency)
    with TemporaryDirectory(prefix="mira-try-local-mod-") as scratch:
        pins = Path(scratch) / "pins.json"
        pins.write_text(json.dumps({"schema": 1, "pins": {item.mod_id: {
            "version": item.version, "sha256": item.sha256, "enabled": True,
        } for item in chosen}}), encoding="utf-8")
        child, selected = _prepare(library, pins, draft)
    profile.need(selected == mod_id, "selected MOD does not contain Assembly routes or fog")
    return child


class AssemblyPresetScopeError(profile.Invalid):
    """Exact local pins exist, but the preset is not one Assembly selection."""


class AssemblyPresetInactiveError(profile.Invalid):
    """All exact pins were verified, but every one is explicitly disabled."""


def prepare_preset_trial(library: Path, pins: Path, draft: dict) -> tuple[dict, tuple[ImportedChoice, ...]]:
    """Validate an exact local preset against Creator's existing one-selection boundary."""
    library = private_library(library)
    plan = plan_library(library, pins)
    planned = plan["ordered"]
    if not planned and plan["disabled"]:
        raise AssemblyPresetInactiveError("这份预设的 MOD 全部停用")
    if not 1 <= len(planned) <= 2:
        raise AssemblyPresetScopeError("预设需包含一套组装选项，及最多一项直接依赖")
    choices = tuple(ImportedChoice(item["id"], item["version"], item["sha256"]) for item in planned)
    manifests = [_exact_manifest(library, choice) for choice in choices]
    primary = [choice for choice, manifest in zip(choices, manifests) if "assembly_selection" in manifest]
    if not primary:
        raise NonAssemblyContentError("预设中的数据 MOD 未声明 Assembly 组装选项")
    if len(primary) != 1:
        raise AssemblyPresetScopeError("预设需包含且仅包含一套组装选项")
    main = primary[0]
    support = next((choice for choice in choices if choice != main), None)
    child = apply_imported_choice(library, mod_id=main.mod_id, version=main.version, sha256=main.sha256,
                                  draft=draft, dependency=support)
    return child, choices


@dataclass(frozen=True)
class PresetTrialSnapshot:
    preset_digest: str
    draft_bytes: bytes
    trial_bytes: bytes
    choices: tuple[ImportedChoice, ...]
    scout_names: tuple[str, ...]


def snapshot_preset_trial(library: Path, pins: Path, draft: dict, names=()) -> PresetTrialSnapshot:
    """Freeze the original bytes and verified effects for an explicit user confirmation."""
    _, digest = profile.read(pins)
    trial, choices = prepare_preset_trial(library, pins, draft)
    _, confirmed_digest = profile.read(pins)
    profile.need(confirmed_digest == digest, "核对期间预设已变化")
    return PresetTrialSnapshot(digest, canonical(draft), canonical(trial), choices, tuple(names))


def confirm_preset_trial(library: Path, pins: Path, draft: dict, names, expected: PresetTrialSnapshot) -> dict:
    """Revalidate the exact preset and current context; never launch or change app data."""
    current = snapshot_preset_trial(library, pins, draft, names)
    profile.need(current == expected, "确认前原预设、草稿或所选 MOD 已变化")
    return json.loads(current.trial_bytes)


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
