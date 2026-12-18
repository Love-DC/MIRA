"""Compare local Windows delivery bytes to an existing independently pinned review.

No network requests, archive extraction, signature verification, authorization
creation, installation, or application launch.
"""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import stat
from zipfile import BadZipFile

from platform_core.catalog import check_stream, read_json, validate_release
from platform_core.desktop_bundle import _MAX_ARCHIVE
from platform_core.local_windows_approval import read_local_windows_approval
from platform_core.windows_game_install import _cached_entry_digest


def _ordinary_local_file(path: Path):
    if not path.is_absolute():
        raise ValueError("an absolute local file is required")
    if os.name == "nt":
        from ctypes import c_uint, c_wchar_p, windll

        drive_type = windll.kernel32.GetDriveTypeW
        drive_type.argtypes = (c_wchar_p,)
        drive_type.restype = c_uint
        if path.drive.startswith("\\") or drive_type(path.anchor) not in (2, 3, 6):
            raise ValueError("network or nonlocal review paths are not accepted")
    attributes = path.lstat()
    if (not stat.S_ISREG(attributes.st_mode)
            or getattr(attributes, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or path.resolve(strict=True) != path):
        raise ValueError("a canonical ordinary local file is required")
    return attributes


def _stamp(attributes):
    return (attributes.st_dev, attributes.st_ino, attributes.st_size,
            attributes.st_mtime_ns, attributes.st_ctime_ns)


def check_package(*, archive: Path, release: Path, approval: Path, approval_sha256: str,
                  sequence: int) -> dict:
    """Compare apparent local release metadata and ZIP bytes, not their origin."""
    _ordinary_local_file(approval)
    reviewed = read_local_windows_approval(approval, expected_sha256=approval_sha256)
    version = reviewed._select(sequence)

    _ordinary_local_file(release)
    manifest = read_json(release)
    artifacts = validate_release(manifest, dict(app_id=reviewed.app_id, channel=reviewed.channel))
    if manifest["sequence"] != sequence:
        raise ValueError("release sequence does not match the selected independent review")
    windows = [item for item in artifacts
               if (item["platform"], item["arch"], item["kind"]) == ("windows", "x86_64", "zip")]
    if len(windows) != 1 or windows[0]["sha256"] != version.sha256:
        raise ValueError("Windows target differs from the independently reviewed archive")

    target = windows[0]
    if target["size"] > _MAX_ARCHIVE:
        raise ValueError("archive exceeds the Windows delivery size limit")
    observed = _ordinary_local_file(archive)
    if archive.name != target["target"].rsplit("/", 1)[-1] or observed.st_size != target["size"]:
        raise ValueError("archive name or byte length differs from the release input")
    with archive.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        if _stamp(opened) != _stamp(observed):
            raise ValueError("archive changed while opening")
        check_stream(stream, target["size"], version.sha256)
        stream.seek(0)
        _cached_entry_digest(stream, reviewed.entrypoint, dict(version.sidecars))
        if _stamp(os.fstat(stream.fileno())) != _stamp(opened):
            raise ValueError("archive changed during the local check")

    # Do not disclose paths, identifiers, version numbers, certificates, or hashes.
    return {"local_bytes_match_review": True, "authenticode_checked": False,
            "tuf_checked": False, "grants_install_authorization": False}


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    for option in ("archive", "release", "approval"):
        parser.add_argument("--" + option, type=Path, required=True)
    parser.add_argument("--approval-sha256", required=True)
    parser.add_argument("--sequence", type=int, required=True)
    args = parser.parse_args(argv)
    try:
        result = check_package(**vars(args))
    except (OSError, ValueError, BadZipFile, RuntimeError, RecursionError):
        parser.exit(2, "本地内容核对失败。请核对最终 ZIP、发行清单与独立批准。未验证签名或 TUF，未授予安装权限。\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
