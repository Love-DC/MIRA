"""Build a disposable LOCAL TUF feed, not a production publishing tool.

Run from the checkout: python -m tools.build_preview_feed INPUT OUTPUT
INPUT contains catalog.json and its declared release/artifact paths.
OUTPUT must not exist. Bootstrap clients with OUTPUT/metadata/root.json
transferred separately as trusted test data. Each run has new identities.
"""
from __future__ import annotations

import argparse
import hashlib
from datetime import datetime, timedelta, timezone
from pathlib import Path
import shutil
import sys
import tempfile

from securesystemslib.signer import CryptoSigner
from tuf.api.metadata import MetaFile, Metadata, Root, Snapshot, TargetFile, Targets, Timestamp

from platform_core.catalog import METADATA_MAX, local_file, read_json, require, validate_catalog, validate_release


def _copy_metadata(source, target):
    with source.open("rb") as stream:
        raw = stream.read(METADATA_MAX + 1)
    require(len(raw) <= METADATA_MAX, "元数据过大")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(raw)
    return read_json(target)


def _copy_artifact(source, target, size, expected):
    target.parent.mkdir(parents=True, exist_ok=True)
    digest, remaining = hashlib.sha256(), size
    with source.open("rb") as stream, target.open("xb") as out:
        while remaining:
            block = stream.read(min(remaining, 1024 * 1024))
            require(bool(block), "制品短于声明大小")
            digest.update(block)
            out.write(block)
            remaining -= len(block)
        require(not stream.read(1), "制品长于声明大小")
    require(digest.hexdigest() == expected, "制品 SHA-256 不匹配")


def _sign_feed(metadata_dir, targets):
    expiry = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(days=2)
    root = Root(expires=expiry, consistent_snapshot=False)
    keys = {role: CryptoSigner.generate_ed25519() for role in ("root", "targets", "snapshot", "timestamp")}
    for role, key in keys.items():
        root.add_key(key.public_key, role)

    def write(role, value):
        metadata = Metadata(value)
        metadata.sign(keys[role])
        data = metadata.to_bytes()
        (metadata_dir / f"{role}.json").write_bytes(data)
        return data

    write("root", root)
    targets_bytes = write("targets", Targets(expires=expiry, targets=targets))
    snapshot_bytes = write("snapshot", Snapshot(
        expires=expiry, meta={"targets.json": MetaFile.from_data(1, targets_bytes, ["sha256"])}))
    write("timestamp", Timestamp(expires=expiry, snapshot_meta=MetaFile.from_data(1, snapshot_bytes, ["sha256"])))


def build_preview_feed(source: Path, output: Path) -> tuple[int, int]:
    """Read a stable caller-owned local tree and sign only its declared files."""
    source, output = Path(source), Path(output)
    require(source.is_dir() and not source.is_symlink(), "输入必须是真实目录")
    source = source.resolve(strict=True)
    output = output.parent.resolve(strict=True) / output.name
    require(not output.exists() and not output.is_symlink(), "输出目录不可已存在")
    require(not output.is_relative_to(source), "输出不可位于输入目录内")

    # Stage privately, then reserve a new destination without overwriting.
    # The feed is ready for consumers only after the command exits successfully.
    with tempfile.TemporaryDirectory(prefix=".preview-feed-", dir=output.parent) as tmp:
        stage = Path(tmp)
        targets_dir, metadata_dir = stage / "targets", stage / "metadata"
        metadata_dir.mkdir()
        rows = validate_catalog(_copy_metadata(local_file(source, "catalog.json"), targets_dir / "catalog.json"))
        target_paths = ["catalog.json"]
        count = 0
        for row in rows:
            manifest = row["manifest"]
            release = _copy_metadata(local_file(source, manifest), targets_dir / manifest)
            target_paths.append(manifest)
            for artifact in validate_release(release, row):
                name = artifact["target"]
                _copy_artifact(local_file(source, name), targets_dir / name, artifact["size"], artifact["sha256"])
                target_paths.append(name)
                count += 1
        targets = {p: TargetFile.from_file(p, str(targets_dir / p), ["sha256"]) for p in target_paths}
        _sign_feed(metadata_dir, targets)
        output.mkdir(mode=0o700, exist_ok=False)
        try:
            targets_dir.rename(output / "targets")
            metadata_dir.rename(output / "metadata")
        except OSError:
            shutil.rmtree(output)
            raise
    return len(rows), count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        apps, artifacts = build_preview_feed(args.source, args.output)
    except (OSError, ValueError, RecursionError) as error:
        print(f"未生成预览源：{error}", file=sys.stderr)
        return 1
    print(f"本地测试源：{apps} 个目录项，{artifacts} 个制品；不可用于正式发行。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
