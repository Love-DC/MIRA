"""Inspect or copy original MOD packages for one local preset; never activate them."""
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
from itertools import islice
import os
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZIP_STORED, ZipFile

from mods import profile
from mods.import_package import MAX_ZIP, import_package, verify_package
from mods.library_profiles import _validated_pins, plan_library_selection, private_library, review_library_preset
from tools.mod_creator import canonical


def _small_file(path, limit):
    attrs = path.lstat()
    profile.need(stat.S_ISREG(attrs.st_mode)
                 and not getattr(attrs, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
                 "只接受普通本地文件")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    profile.need(len(data) <= limit, "文件过大")
    return data


def _verified_original_copies(library, preset, archives):
    preset_bytes = _small_file(Path(preset), profile.MAX)
    with TemporaryDirectory(prefix="mira-mod-handoff-") as folder:
        scratch = Path(folder)
        source = scratch / "preset.json"
        source.write_bytes(preset_bytes)
        selection, _ = profile.read(source)
        plan_library_selection(library, selection)
        pins = selection["pins"]
        profile.need(0 < len(pins) <= 32 and len(archives) == len(pins),
                     "每个精确条目都需要一个原始 ZIP（最多 32 个）")

        copies = {"preset.json": preset_bytes}
        seen_ids, seen_names = set(), set()
        staged = scratch / "verify.zip"
        for item in archives:
            archive = Path(item)
            filename = archive.name
            key = filename.casefold()
            profile.need(archive.suffix.lower() == ".zip" and key not in seen_names,
                         "请使用名称不重复的原始 ZIP")
            data = _small_file(archive, MAX_ZIP)
            staged.write_bytes(data)
            manifest = verify_package(staged)
            mod_id = manifest["id"]
            pin = pins.get(mod_id)
            profile.need(mod_id not in seen_ids and pin is not None
                         and pin["version"] == manifest["version"] and pin["sha256"] == manifest["sha256"],
                         "所选 ZIP 与预设的精确版本或清单 SHA-256 不匹配")
            seen_ids.add(mod_id)
            seen_names.add(key)
            copies[filename] = data

    return copies


def export_original_packages(library, preset, archives, destination, *, redistribution_confirmed=False):
    """Export byte-identical originals only after an explicit local rights confirmation."""
    profile.need(redistribution_confirmed is True, "尚未确认有权分享所选文件")
    library = private_library(library)
    destination = Path(destination)
    attrs = destination.lstat()
    profile.need(stat.S_ISDIR(attrs.st_mode)
                 and not getattr(attrs, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
                 and not destination.resolve().is_relative_to(library.resolve()),
                 "请选择 MOD 库以外的真实空文件夹")
    profile.need(not any(destination.iterdir()), "请选择新的空文件夹")
    copies = _verified_original_copies(library, preset, archives)

    # All packages are proven first. Refuse overwrite even if another file arrives meanwhile.
    created = []
    try:
        for filename, content in copies.items():
            target = destination / filename
            with target.open("xb") as stream:
                attrs = os.fstat(stream.fileno())
                created.append((target, attrs.st_dev, attrs.st_ino))
                stream.write(content)
    except OSError:
        for target, device, inode in reversed(created):
            try:
                attrs = target.lstat()
                if (attrs.st_dev, attrs.st_ino) == (device, inode) and inode:
                    target.unlink()
            except OSError:
                pass
        raise
    return len(archives)


def export_original_archive(library, preset, archives, destination, *, redistribution_confirmed=False):
    """Wrap the exact ordinary handoff contents in a single portable ZIP."""
    profile.need(redistribution_confirmed is True, "尚未确认有权分享所选文件")
    library = private_library(library)
    destination = Path(destination)
    profile.need(destination.name.lower().endswith(".mira-mod-handoff.zip")
                 and not destination.parent.resolve().is_relative_to(library.resolve()),
                 "请选择 MOD 库以外的 .mira-mod-handoff.zip 文件")
    copies = _verified_original_copies(library, preset, archives)
    payload = BytesIO()
    # A bounded number of bounded inner ZIPs; names in the outer container
    # are portable and cannot encode paths. The original ZIP bytes are intact.
    with ZipFile(payload, "w", compression=ZIP_STORED) as bundle:
        bundle.writestr("preset.json", copies.pop("preset.json"))
        for index, (_, data) in enumerate(sorted(copies.items()), 1):
            bundle.writestr(f"mod-{index:02d}.zip", data)
    created = None
    try:
        with destination.open("xb") as stream:
            created = os.fstat(stream.fileno())
            stream.write(payload.getbuffer())
    except OSError:
        if created is not None and created.st_ino:
            try:
                if os.path.samestat(created, destination.lstat()):
                    destination.unlink()
            except OSError:
                pass
        raise
    return len(copies)


MAX_HANDOFF_ZIP = profile.MAX + 32 * MAX_ZIP + 8192


@contextmanager
def staged_received_archive(path, *, expected_digest=None):
    """Temporarily stage MIRA's bounded, flat outer container; never extract paths."""
    data = _small_file(Path(path), MAX_HANDOFF_ZIP)
    digest = sha256(data).hexdigest()
    profile.need(expected_digest is None or digest == expected_digest,
                 "交接文件已经变化，请重新核对")
    with ZipFile(BytesIO(data)) as bundle:
        entries = bundle.infolist()
        count = len(entries)
        profile.need(2 <= count <= 33, "交接文件需要预设和 1–32 个原始 ZIP")
        limits = {"preset.json": profile.MAX}
        limits.update({f"mod-{index:02d}.zip": MAX_ZIP for index in range(1, count)})
        profile.need({entry.filename for entry in entries} == limits.keys(),
                     "交接 ZIP 的条目不符合 MIRA 格式")
        with TemporaryDirectory(prefix="mira-single-mod-handoff-") as temp:
            folder = Path(temp)
            for entry in entries:
                mode = entry.external_attr >> 16
                profile.need(entry.orig_filename == entry.filename and entry.compress_type == ZIP_STORED
                             and entry.flag_bits & 1 == 0 and not entry.is_dir()
                             and stat.S_IFMT(mode) in (0, stat.S_IFREG)
                             and entry.file_size == entry.compress_size <= limits[entry.filename],
                             "交接 ZIP 含有不支持的条目")
                with bundle.open(entry) as stream:
                    content = stream.read(limits[entry.filename] + 1)
                profile.need(len(content) == entry.file_size, "交接 ZIP 条目尺寸不符")
                (folder / entry.filename).write_bytes(content)
            yield folder, digest


def inspect_received_handoff(folder, library):
    """Compare only direct sibling ZIPs with a bounded, validated preset; write no user data."""
    report, _ = inspect_received_handoff_snapshot(folder, library)
    return report


def inspect_received_handoff_snapshot(folder, library):
    """Also return the hash of the exact preset bytes inspected in this read."""
    folder = Path(folder)
    attrs = folder.lstat()
    profile.need(stat.S_ISDIR(attrs.st_mode)
                 and not getattr(attrs, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
                 "请选择真实的交接文件夹")
    items = list(islice(folder.iterdir(), 65))
    profile.need(len(items) <= 64, "交接文件夹内容过多，仅支持最多 64 项")
    preset_bytes = _small_file(folder / "preset.json", profile.MAX)
    with TemporaryDirectory(prefix="mira-mod-received-handoff-") as temp:
        scratch = Path(temp)
        preset = scratch / "preset.json"
        preset.write_bytes(preset_bytes)
        selection, preset_digest = profile.read(preset)
        pins = _validated_pins(selection)
        profile.need(0 < len(pins) <= 32, "交接预设需要 1–32 个精确条目")
        matches = {name: [] for name in pins}
        descriptors = []
        issues = []
        dependency_version = None
        staged = scratch / "verify.zip"
        for item in sorted(items, key=lambda path: (path.name.casefold(), path.name)):
            if item.suffix.lower() != ".zip":
                continue
            try:
                staged.write_bytes(_small_file(item, MAX_ZIP))
                verified_content = []
                manifest = verify_package(staged, require_content=verified_content.append)
            except (BadZipFile, OSError, ValueError, RecursionError, NotImplementedError):
                issues.append(("无法验证", item.name))
                continue
            name = manifest["id"]
            pin = pins.get(name)
            if pin is None:
                issues.append(("多余 ZIP（预设未选择）", item.name))
            elif pin["version"] != manifest["version"] or pin["sha256"] != manifest["sha256"]:
                issues.append(("版本或 SHA-256 不匹配", item.name))
            else:
                matches[name].append(item.name)
                descriptors.append(manifest)
                (scratch / (name + ".json")).write_bytes(canonical(verified_content[0]))
        if not issues and all(len(files) == 1 for files in matches.values()):
            states = {name: pin["enabled"] for name, pin in pins.items()}
            (scratch / "catalog.json").write_bytes(canonical({"schema": 1, "modules": descriptors}))
            (scratch / "profile.json").write_bytes(canonical({"schema": 1, "states": states}))
            try:
                profile.plan(scratch)
            except profile.DependencyNotSelected as error:
                reason = "在预设中已停用" if error.dependency_id in pins else "不在交接预设中"
                issues.append(("缺少启用的依赖", f"{error.dependency_id} 需要版本 {error.version}，{reason}。"
                               "请向分享者索取修正后的完整交接。"))
            except profile.DependencyVersionMismatch as error:
                dependency_version = {"id": error.dependency_id, "required_version": error.required_version,
                                      "selected_version": error.selected_version}
                issues.append(("依赖版本不匹配", f"{error.module_id} 需要 {error.dependency_id} 版本 "
                               f"{error.required_version}，预设选的是版本 {error.selected_version}。"
                               "请向分享者索取修正后的完整交接。"))
            except profile.Invalid:
                issues.append(("预设无法组合", "所选条目未通过依赖或冲突检查。请向分享者索取修正后的交接。"))
        try:
            local = review_library_preset(library, preset)
        except (OSError, ValueError, RecursionError):
            local = None
        report = {"pins": pins, "matches": matches, "issues": issues, "local": local}
        if dependency_version is not None:
            report["dependency_version"] = dependency_version
        return report, preset_digest


def import_received_handoff(folder, library, reviewed, *, confirmed=False):
    """Import reviewed data into an existing vault, without enabling a preset."""
    profile.need(confirmed is True, "尚未确认导入")
    library = private_library(library)
    folder = Path(folder)
    current = inspect_received_handoff(folder, library)
    profile.need(current == reviewed and current["local"] is not None and not current["issues"]
                 and all(len(files) == 1 for files in current["matches"].values()),
                 "交接或本地库已变化，请重新检查")
    pins = current["pins"]
    missing = {item["id"] for item in current["local"]["missing"]}
    copied = []
    with TemporaryDirectory(prefix=".mira-handoff-", dir=library) as folder_tmp:
        scratch = Path(folder_tmp)
        stage = scratch / "library"
        stage.mkdir(mode=0o700)
        source = scratch / "verify.zip"
        for name, pin in sorted(pins.items()):
            source.write_bytes(_small_file(folder / current["matches"][name][0], MAX_ZIP))
            actual = import_package(source, stage)
            profile.need(actual["id"] == name and actual["version"] == pin["version"]
                         and actual["sha256"] == pin["sha256"], "交接 ZIP 已变化")
            if name not in missing:
                existing = library / (pin["sha256"] + ".json")
                profile.need(_small_file(existing, profile.MAX) == (stage / existing.name).read_bytes(),
                             "本地精确记录已变化")
        plan_library_selection(stage, {"schema": 1, "pins": pins})
        try:
            for name in sorted(missing):
                filename = pins[name]["sha256"] + ".json"
                staged = stage / filename
                dest = library / filename
                os.link(staged, dest)
                copied.append((staged, dest))
        except OSError:
            for staged, dest in reversed(copied):
                try:
                    if os.path.samestat(staged.stat(), dest.lstat()):
                        dest.unlink()
                except OSError:
                    pass
            raise
    return len(copied)
