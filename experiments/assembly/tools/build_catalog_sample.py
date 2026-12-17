"""Package the public Assembly Field export for offline MIRA catalog discovery."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import struct
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile

from platform_core.catalog import ARTIFACT_MAX, check_stream, local_file, verify_local

APP_ID = "mira-assembly-field"
CHANNEL = "preview"
EXE = "MIRA-Assembly.exe"
FILES = (
    EXE, "SOURCE-COMMIT.txt",
    "upstream/Godot-LICENSE.txt", "upstream/Godot-COPYRIGHT.txt",
    "upstream/GridSearch-LICENSE.txt", "upstream/GridSearch.md",
    "upstream/SymmetricShadowcasting-CC0.txt", "upstream/SymmetricShadowcasting.md",
)


def _small_ascii(path):
    with path.open("rb") as stream:
        data = stream.read(256)
    if len(data) == 256:
        raise ValueError("Unexpectedly long export metadata")
    return data.decode("ascii").strip()


def _check_windows_export(exe, size):
    if not 90 <= size <= ARTIFACT_MAX:
        raise ValueError("Invalid Assembly Field export size")
    with exe.open("rb") as stream:
        dos = stream.read(64)
        offset = int.from_bytes(dos[60:64], "little")
        if dos[:2] != b"MZ" or not 64 <= offset <= size - 26:
            raise ValueError("Expected the Windows Assembly Field PE export")
        stream.seek(offset)
        signature, machine = struct.unpack("<4sH", stream.read(6))
        stream.seek(offset + 24)
        optional_magic = int.from_bytes(stream.read(2), "little")
        if signature != b"PE\0\0" or machine != 0x8664 or optional_magic != 0x20B:
            raise ValueError("Expected an x86-64 Windows Assembly Field export")


def _write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def build_catalog(source, output):
    """Validate bytes for a local preview only. Never sign, install, or run them."""
    source, output = Path(source), Path(output)
    inputs = {name: local_file(source, name) for name in FILES}
    commit = _small_ascii(inputs["SOURCE-COMMIT.txt"])
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("Expected the exact source commit from the export workflow")
    checksum = _small_ascii(local_file(source, "SHA256SUMS.txt"))
    match = re.fullmatch(r"([0-9a-f]{64})  MIRA-Assembly\.exe", checksum)
    if match is None:
        raise ValueError("Expected an Assembly Field export SHA256SUMS entry")
    app = {"app_id": APP_ID, "channel": CHANNEL,
           "manifest": f"releases/{APP_ID}/{CHANNEL}.json"}
    target = f"artifacts/{APP_ID}/{CHANNEL}/1/MIRA-Assembly.zip"
    output = output.parent.resolve(strict=True) / output.name
    if output.exists() or output.is_symlink() or output.is_relative_to(source.resolve(strict=True)):
        raise ValueError("Choose a new catalog directory outside the export directory")
    size = inputs[EXE].stat().st_size
    _check_windows_export(inputs[EXE], size)
    with tempfile.TemporaryDirectory(prefix="mira-assembly-catalog-", dir=output.parent) as scratch:
        stage = Path(scratch)
        package = stage / target
        package.parent.mkdir(parents=True)
        with ZipFile(package, "x", compression=ZIP_DEFLATED) as archive:
            for name, path in inputs.items():
                archive.write(path, arcname=name)
        with ZipFile(package) as archive, archive.open(EXE) as stream:
            check_stream(stream, size, match[1])
        with package.open("rb") as stream:
            package_digest = hashlib.file_digest(stream, "sha256").hexdigest()
        _write_json(stage / app["manifest"], {
            "schema": 1, "app_id": APP_ID, "channel": CHANNEL, "sequence": 1,
            "version": f"0.1.0-preview.{commit[:12]}",
            "artifacts": [{"target": target, "platform": "windows", "arch": "x86_64", "kind": "zip",
                           "size": package.stat().st_size, "sha256": package_digest}],
        })
        _write_json(stage / "catalog.json", {"schema": 1, "apps": [app]})
        verify_local(stage)
        shutil.copytree(stage, output)
    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", required=True, type=Path, help="unpacked official Assembly export")
    parser.add_argument("--output", required=True, type=Path, help="new offline catalog directory")
    args = parser.parse_args()
    try:
        build_catalog(args.export, args.output)
    except (OSError, ValueError) as error:
        parser.exit(1, f"Could not package Assembly Field: {error}\n")
    print(f"{APP_ID} catalog created; consistency only, not signed or authorized for installation.")


if __name__ == "__main__":
    main()
