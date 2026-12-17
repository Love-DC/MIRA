"""Stage one local Windows x64 ZIP as MIRA catalog input; never grants install permission."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
from zipfile import BadZipFile, ZipFile

from platform_core.catalog import ARTIFACT_MAX, identity, require, validate_catalog, validate_release


def stage_windows_release(source: Path, output: Path, *, app_id: str, channel: str,
                          sequence: int, version: str) -> None:
    """Prepare a new caller-owned directory without extracting or running the ZIP."""
    identity(app_id, channel)
    row = dict(app_id=app_id, channel=channel, manifest=f"releases/{app_id}/{channel}.json")
    catalog = dict(schema=1, apps=[row])
    artifact = dict(target=f"artifacts/{app_id}/{channel}/{sequence}/windows-x64.zip",
                    platform="windows", arch="x86_64", kind="zip", size=1, sha256="0" * 64)
    release = dict(schema=1, app_id=app_id, channel=channel, sequence=sequence,
                   version=version, artifacts=[artifact])
    validate_catalog(catalog)
    validate_release(release, row)
    require(source.suffix.lower() == ".zip" and source.is_file() and not source.is_symlink(),
            "输入必须是普通 ZIP 文件")
    output = output.parent.resolve(strict=True) / output.name
    require(not output.exists() and not output.is_symlink(), "输出目录不可已存在")

    with tempfile.TemporaryDirectory(prefix=".windows-release-", dir=output.parent) as tmp:
        stage = Path(tmp)
        package = stage / artifact["target"]
        package.parent.mkdir(parents=True)
        size = 0
        with source.open("rb") as incoming, package.open("wb") as staged:
            while data := incoming.read(1024 * 1024):
                size += len(data)
                require(size <= ARTIFACT_MAX, "无效的制品大小")
                staged.write(data)
        # Only inspect the copied ZIP directory. Member extraction and native
        # signatures are separate installer checks, never inferred from this step.
        with ZipFile(package) as archive:
            require(any(not member.is_dir() for member in archive.infolist()), "ZIP 不含文件")
        with package.open("rb") as copied:
            digest = hashlib.file_digest(copied, "sha256").hexdigest()
        artifact.update(size=size, sha256=digest)
        validate_release(release, row)
        manifest = stage / row["manifest"]
        manifest.parent.mkdir(parents=True)
        manifest.write_text(json.dumps(release, indent=2) + "\n", encoding="utf-8")
        (stage / "catalog.json").write_text(json.dumps(catalog, indent=2) + "\n", encoding="utf-8")

        # Same new-directory reservation as the preview feed: a destination
        # created by another invocation is neither replaced nor deleted.
        output.mkdir(mode=0o700, exist_ok=False)
        try:
            for entry in stage.iterdir():
                entry.rename(output / entry.name)
        except OSError:
            shutil.rmtree(output)
            raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--app-id", required=True)
    parser.add_argument("--channel", required=True)
    parser.add_argument("--sequence", type=int, required=True)
    parser.add_argument("--version", required=True)
    args = parser.parse_args()
    try:
        stage_windows_release(args.source, args.output, app_id=args.app_id, channel=args.channel,
                              sequence=args.sequence, version=args.version)
    except (OSError, ValueError, BadZipFile, NotImplementedError) as error:
        print(f"未生成本地发行目录：{error}", file=sys.stderr)
        return 1
    print("本地 Windows x64 发行目录已生成；未验证架构或发布者签名，不授予安装许可。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
