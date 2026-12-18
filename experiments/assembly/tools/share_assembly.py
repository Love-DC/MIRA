"""Pack or unpack an offline Assembly composition and optional display-only names."""

import argparse
from dataclasses import dataclass
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import stat
from zipfile import BadZipFile, ZIP_STORED, ZipFile, ZipInfo

if __package__:
    from . import compose_demo, scout_names
else:
    import compose_demo
    import scout_names


SUFFIX = ".mira-assembly.zip"
RECIPE = "composition.json"
NAMES = RECIPE + scout_names.SUFFIX
LINEAGE = "lineage.json"
LIMITS = {RECIPE: 16 * 1024, NAMES: scout_names.MAX_BYTES, LINEAGE: 128}
PACKAGE_LIMIT = 32 * 1024


@dataclass(frozen=True)
class ImportedWork:
    composition: Path
    fingerprint: str
    declared_upstream: str | None


def _fingerprint(value):
    if not isinstance(value, str) or len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
        raise ValueError("lineage must be one lowercase SHA-256 fingerprint")
    return value


def _read_regular(path, limit):
    attrs = path.lstat()
    if (not stat.S_ISREG(attrs.st_mode)
            or getattr(attrs, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError(f"{path}: expected a regular local file, not a link")
    with path.open("rb") as stream:
        payload = stream.read(limit + 1)
    if not 0 < len(payload) <= limit:
        raise ValueError(f"{path}: empty or oversized file")
    return payload


def _json(payload):
    def unique(pairs):
        values = {}
        for key, value in pairs:
            if key in values:
                raise ValueError("duplicate JSON field in Assembly work")
            values[key] = value
        return values
    return json.loads(payload.decode("utf-8"), object_pairs_hook=unique)


def _validate(members):
    recipe = _json(members[RECIPE])
    if not isinstance(recipe, dict) or type(recipe.get("schema")) is not int or recipe["schema"] not in (1, 2):
        raise ValueError("expected a schema-1 or schema-2 Assembly composition")
    compose_demo._check(compose_demo.DEMO, compose_demo._providers(compose_demo.DEMO / "components.json"), recipe)
    display_names = ()
    if NAMES in members:
        names = _json(members[NAMES])
        if not isinstance(names, dict) or set(names) != {"scout_names"}:
            raise ValueError("name attachment must only contain scout_names")
        display_names = scout_names.validate(names["scout_names"])
    return recipe, display_names


def _archive(members):
    payload = io.BytesIO()
    with ZipFile(payload, "w", compression=ZIP_STORED, allowZip64=False) as archive:
        for name in LIMITS:
            if name in members:
                info = ZipInfo(name)
                info.create_system = 3
                info.external_attr = (stat.S_IFREG | 0o600) << 16
                archive.writestr(info, members[name], compress_type=ZIP_STORED)
    return payload.getvalue()


def _package_path(path):
    path = Path(path)
    if not path.name.lower().endswith(SUFFIX):
        raise ValueError(f"Assembly package names must end in {SUFFIX}")
    return path


def _publish(files):
    created = []
    try:
        for path, payload in files.items():
            with path.open("xb") as stream:
                created.append((path, os.fstat(stream.fileno())))
                stream.write(payload)
    except OSError as error:
        incomplete = []
        for path, attrs in reversed(created):
            try:
                if os.path.samestat(attrs, path.lstat()):
                    path.unlink()
            except FileNotFoundError:
                pass
            except OSError:
                incomplete.append(path.name)
        if incomplete:
            raise OSError("Share failed; could not remove new files: " + ", ".join(incomplete)) from error
        raise


def pack(composition, destination, *, expected=None, direct_upstream=None):
    composition = Path(composition)
    if composition.suffix.lower() != ".json":
        raise ValueError("choose a saved Assembly composition JSON")
    destination = _package_path(destination)
    members = {RECIPE: _read_regular(composition, LIMITS[RECIPE])}
    try:
        members[NAMES] = _read_regular(scout_names.attachment_for(composition), LIMITS[NAMES])
    except FileNotFoundError:
        pass
    saved = _validate(members)
    if expected is not None and saved != expected:
        raise ValueError("已保存的组合或姓名附件已变化，请重新打开或另存。")
    if direct_upstream is not None:
        members[LINEAGE] = json.dumps(
            {"upstream_sha256": _fingerprint(direct_upstream)}, separators=(",", ":"),
        ).encode("ascii")
    _publish({destination: _archive(members)})
    return destination


def copy_work(package, destination, *, fingerprint):
    """Re-share exactly the received or saved bytes, without creating a new edge."""
    raw = _read_regular(_package_path(package), PACKAGE_LIMIT)
    if sha256(raw).hexdigest() != fingerprint:
        raise ValueError("作品包已变化，请重新打开后再分享。")
    destination = _package_path(destination)
    _publish({destination: raw})
    return destination


def _decode_work(raw):
    members = {}
    with ZipFile(io.BytesIO(raw)) as archive:
        entries = archive.infolist()
        if not 1 <= len(entries) <= len(LIMITS):
            raise ValueError("unexpected number of Assembly package entries")
        for entry in entries:
            name = entry.filename
            if (name not in LIMITS or name in members or entry.orig_filename != name
                    or entry.is_dir() or entry.flag_bits or entry.compress_type != ZIP_STORED
                    or not 0 < entry.file_size <= LIMITS[name] or entry.compress_size != entry.file_size):
                raise ValueError("unexpected or invalid Assembly package entry")
            with archive.open(entry) as stream:
                members[name] = stream.read(LIMITS[name] + 1)
            if len(members[name]) != entry.file_size:
                raise ValueError("Assembly package size mismatch")
    if RECIPE not in members or raw != _archive(members):
        raise ValueError("not a canonical Assembly work package")
    recipe, _ = _validate(members)
    declared_upstream = None
    if LINEAGE in members:
        record = _json(members.pop(LINEAGE))
        if not isinstance(record, dict) or set(record) != {"upstream_sha256"}:
            raise ValueError("lineage must contain only upstream_sha256")
        declared_upstream = _fingerprint(record["upstream_sha256"])
    return members, recipe, declared_upstream


class WorkFingerprintMismatch(ValueError):
    """The selected local archive is not the declared upstream bytes."""


class LocalWorkPathError(ValueError):
    """The selected path is not a supported local, non-redirected path."""


def read_matching_work(package, *, fingerprint):
    """Validate an exact local work archive in memory without extracting it."""
    package = _package_path(package)
    if not package.is_absolute() or package.as_posix().startswith("//") or ".." in package.parts:
        raise LocalWorkPathError("请选择本地磁盘上的完整作品包路径")
    if os.name == "nt":
        from ctypes import WinDLL, c_uint, c_wchar_p

        drive_type = WinDLL("kernel32", use_last_error=True).GetDriveTypeW
        drive_type.argtypes = (c_wchar_p,)
        drive_type.restype = c_uint
        if drive_type(package.anchor) not in (2, 3, 5, 6):
            raise LocalWorkPathError("请选择实际的本地磁盘，不使用网络或未识别的驱动器")
    # Compare file properties, not Windows path spellings: a short/long-name
    # spelling may resolve differently even when no links are traversed.
    for ancestor in reversed(package.parents):
        attrs = ancestor.lstat()
        if (not stat.S_ISDIR(attrs.st_mode)
                or getattr(attrs, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise LocalWorkPathError("请选择不经链接或重定向的本地作品包")
    raw = _read_regular(package, PACKAGE_LIMIT)
    if sha256(raw).hexdigest() != _fingerprint(fingerprint):
        raise WorkFingerprintMismatch("所选文件与声明的上游指纹不一致")
    _, recipe, _ = _decode_work(raw)
    return recipe


def open_work(package, destination):
    """Read one package and bind its fingerprint to the exact validated bytes."""
    raw = _read_regular(_package_path(package), PACKAGE_LIMIT)
    members, _, declared_upstream = _decode_work(raw)
    destination = Path(destination)
    destination.mkdir()
    try:
        _publish({destination / name: payload for name, payload in members.items()})
    except OSError:
        try:
            destination.rmdir()  # Only remove the directory we created, if it is empty.
        except OSError:
            pass
        raise
    return ImportedWork(destination / RECIPE, sha256(raw).hexdigest(), declared_upstream)


def unpack(package, destination):
    return open_work(package, destination).composition


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for command, source_help, destination_help in [
        ("pack", "saved Assembly composition JSON", "new .mira-assembly.zip path"),
        ("unpack", "received .mira-assembly.zip", "new destination directory"),
    ]:
        op = sub.add_parser(command)
        op.add_argument("source", type=Path, help=source_help)
        op.add_argument("destination", type=Path, help=destination_help)
    args = parser.parse_args()
    try:
        result = (pack if args.command == "pack" else unpack)(args.source, args.destination)
    except (BadZipFile, OSError, ValueError, RuntimeError, RecursionError) as error:
        parser.exit(1, f"Assembly share failed: {error}\n")
    print(result)


if __name__ == "__main__":
    main()
