"""Copy explicitly selected, permitted original MOD packages for one local preset."""
import os
from pathlib import Path
import stat
from tempfile import TemporaryDirectory

from mods import profile
from mods.import_package import MAX_ZIP, verify_package
from mods.library_profiles import plan_library_selection, private_library


def _small_file(path, limit):
    attrs = path.lstat()
    profile.need(stat.S_ISREG(attrs.st_mode)
                 and not getattr(attrs, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
                 "只接受普通本地文件")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    profile.need(len(data) <= limit, "文件过大")
    return data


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
