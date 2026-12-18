"""Import creator preview data; never enable, execute, or publish a module."""
import argparse
import io
import json
import os
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZIP_STORED, ZipFile

from mods import profile
from tools.mod_creator import canonical, validate

MAX_ZIP = 2 * profile.MAX + 4096


def _verified_archive(package: Path, temp: Path, require_content):
    """Validate one untrusted archive into a caller-owned scratch directory."""
    profile.need(stat.S_ISREG(package.lstat().st_mode), "需要普通 ZIP 文件")
    with package.open("rb") as stream:
        data = stream.read(MAX_ZIP + 1)
    profile.need(len(data) <= MAX_ZIP, "MOD 包过大")
    with ZipFile(io.BytesIO(data)) as archive:
        members = archive.infolist()
        profile.need(len(members) == 2 and len({m.filename for m in members}) == 2, "只接受两个不同的清单文件")
        for m in members:
            profile.need(m.filename == m.orig_filename and m.compress_type == ZIP_STORED
                         and not m.flag_bits & 1 and 0 < m.file_size <= profile.MAX
                         and stat.S_IFMT(m.external_attr >> 16) == stat.S_IFREG,
                         "只接受普通、未压缩、未加密的小型清单")
        profile.need("catalog.json" in archive.namelist(), "缺少目录清单")
        cat = temp / "catalog.json"
        cat.write_bytes(archive.read("catalog.json"))
        catalog, _ = profile.read(cat)
        profile.fields(catalog, "schema modules", "catalog")
        modules = catalog["modules"]
        profile.need(isinstance(modules, list) and len(modules) == 1, "需要单个 MOD")
        spec = modules[0]
        profile.fields(spec, "id version sha256 requires conflicts", "module")
        name = spec["id"]
        profile.need(profile.identity(name) and set(archive.namelist()) == {"catalog.json", name + ".json"},
                     "MOD 包文件名与目录不匹配")
        manifest = temp / "manifest.json"
        original = archive.read(name + ".json")
        manifest.write_bytes(original)
        payload, verified = validate(manifest)
        profile.need(original == payload and cat.read_bytes() == canonical({"schema": 1, "modules": [verified]}),
                     "清单内容与规范化目录或摘要不一致")
        if require_content is not None:
            require_content(json.loads(payload))
        return manifest, payload, verified


def verify_package(package: Path, *, require_content=None):
    """Return a validated descriptor without importing, enabling or moving the ZIP."""
    with TemporaryDirectory(prefix="mira-mod-inspect-") as folder:
        _, _, verified = _verified_archive(Path(package), Path(folder), require_content)
        return verified


def import_package_with_receipt(package: Path, library: Path, *, require_content=None):
    """Return (verified descriptor, newly published) after exact content validation."""
    package, library = Path(package), Path(library)
    profile.need(stat.S_ISDIR(library.lstat().st_mode), "本地库必须是真实目录")
    if os.name == "posix":
        attrs = library.stat()
        profile.need(attrs.st_uid == os.geteuid() and not attrs.st_mode & 0o077, "本地库必须私有")
    with TemporaryDirectory(prefix=".mod-import-", dir=library) as folder:
        manifest, payload, verified = _verified_archive(package, Path(folder), require_content)
        destination = library / (verified["sha256"] + ".json")
        try:
            os.link(manifest, destination)
        except FileExistsError:
            existing, digest = profile.read(destination)
            profile.need(digest == verified["sha256"] and canonical(existing) == payload, "本地库摘要不匹配")
            return verified, False
    return verified, True


def import_package(package: Path, library: Path, *, require_content=None):
    """Return the verified descriptor. Optional game validation runs before publication."""
    verified, _ = import_package_with_receipt(package, library, require_content=require_content)
    return verified


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    parser.add_argument("library", type=Path, help="现有的私有本地内容库")
    args = parser.parse_args()
    try:
        print(json.dumps(import_package(args.package, args.library), ensure_ascii=False))
    except (BadZipFile, OSError, ValueError, RecursionError, NotImplementedError) as error:
        parser.exit(1, f"导入失败：{error}\n")


if __name__ == "__main__":
    main()
