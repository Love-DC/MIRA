"""Build a disposable LOCAL TUF feed, not a production publishing tool.

Run from the checkout: python -m tools.build_preview_feed INPUT OUTPUT
INPUT contains catalog.json and its declared release/artifact paths.
OUTPUT must not exist. Bootstrap clients with OUTPUT/metadata/root.json
transferred separately as trusted test data. Each run has new identities.
Add --next INPUT_B [--next INPUT_C] for numbered feeds under OUTPUT,
sharing one disposable bootstrap and increasing TUF role versions.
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


class _PreviewSigner:
    def __init__(self):
        self.expiry = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(days=2)
        root = Root(expires=self.expiry, consistent_snapshot=False)
        self.keys = {role: CryptoSigner.generate_ed25519()
                     for role in ("root", "targets", "snapshot", "timestamp")}
        for role, key in self.keys.items():
            root.add_key(key.public_key, role)
        self.root_bytes = self._signed("root", root)

    def _signed(self, role, value):
        metadata = Metadata(value)
        metadata.sign(self.keys[role])
        return metadata.to_bytes()

    def write_feed(self, metadata_dir, targets, version):
        def write(role, value):
            data = self._signed(role, value)
            (metadata_dir / f"{role}.json").write_bytes(data)
            return data

        (metadata_dir / "root.json").write_bytes(self.root_bytes)
        targets_bytes = write("targets", Targets(version=version, expires=self.expiry, targets=targets))
        snapshot_bytes = write("snapshot", Snapshot(version=version, expires=self.expiry,
            meta={"targets.json": MetaFile.from_data(version, targets_bytes, ["sha256"])}))
        write("timestamp", Timestamp(version=version, expires=self.expiry,
            snapshot_meta=MetaFile.from_data(version, snapshot_bytes, ["sha256"])))


def _stage_feed(source, destination, signer, version):
    targets_dir, metadata_dir = destination / "targets", destination / "metadata"
    metadata_dir.mkdir(parents=True)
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
    signer.write_feed(metadata_dir, targets, version)
    return len(rows), count


def _build_feeds(sources, output, *, series):
    output = Path(output)
    output = output.parent.resolve(strict=True) / output.name
    require(not output.exists() and not output.is_symlink(), "输出目录不可已存在")
    verified_sources = []
    for source in sources:
        source = Path(source)
        require(source.is_dir() and not source.is_symlink(), "输入必须是真实目录")
        source = source.resolve(strict=True)
        require(not output.is_relative_to(source), "输出不可位于输入目录内")
        verified_sources.append(source)

    # Stage privately, then reserve a new destination without overwriting.
    # The feed is ready for consumers only after the command exits successfully.
    with tempfile.TemporaryDirectory(prefix=".preview-feed-", dir=output.parent) as tmp:
        stage = Path(tmp)
        signer = _PreviewSigner()
        counts = [
            _stage_feed(source, stage / str(version) if series else stage, signer, version)
            for version, source in enumerate(verified_sources, start=1)
        ]
        output.mkdir(mode=0o700, exist_ok=False)
        try:
            for entry in stage.iterdir():
                entry.rename(output / entry.name)
        except OSError:
            shutil.rmtree(output)
            raise
    return tuple(counts)


def build_preview_feed(source: Path, output: Path) -> tuple[int, int]:
    """Read a stable caller-owned local tree and sign only its declared files."""
    return _build_feeds((source,), output, series=False)[0]


def build_preview_series(sources: tuple[Path, ...], output: Path) -> tuple[tuple[int, int], ...]:
    """Build 2–3 local feeds under one test trust root; never retain private keys."""
    require(2 <= len(sources) <= 3, "测试序列必须含两个或三个输入目录")
    return _build_feeds(sources, output, series=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--next", action="append", default=[], type=Path, help="additional local input tree")
    args = parser.parse_args()
    try:
        if args.next:
            counts = build_preview_series((args.source, *args.next), args.output)
            print(f"本地测试源序列：{len(counts)} 个版本；不可用于正式发行。")
            return 0
        apps, artifacts = build_preview_feed(args.source, args.output)
    except (OSError, ValueError, RecursionError) as error:
        print(f"未生成预览源：{error}", file=sys.stderr)
        return 1
    print(f"本地测试源：{apps} 个目录项，{artifacts} 个制品；不可用于正式发行。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
