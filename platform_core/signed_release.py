"""TUF-authenticated staging of opaque archives. No unpacking or launch."""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from .catalog import (METADATA_MAX, check_stream, identity, read_json, require,
                      validate_catalog, validate_release)


@dataclass(frozen=True)
class StagedRelease:
    app_id: str
    channel: str
    version: str
    sequence: int
    kind: str
    sha256: str
    path: Path


def _target(updater, name, limit):
    result = updater.get_targetinfo(name)
    require(result is not None and 0 < result.length <= limit, "TUF 目标缺失或超出大小限制：" + name)
    require(result.path == name and "sha256" in result.hashes, "TUF 目标身份或哈希无效")
    return result


def _metadata(updater, name, directory, filename):
    target = _target(updater, name, METADATA_MAX)
    path = directory / filename
    updater.download_target(target, str(path))
    with path.open("rb") as stream:
        check_stream(stream, target.length, target.hashes["sha256"])
    return read_json(path)


def read_signed_catalog(updater):
    """Refresh and read a trusted library listing without fetching any application."""
    updater.refresh()
    with TemporaryDirectory(prefix="frontier-catalog-") as temp:
        catalog = _metadata(updater, "catalog.json", Path(temp), "catalog.json")
        return validate_catalog(catalog)


@contextmanager
def stage_signed_release(updater, *, app_id, channel, platform, arch, highest_sequence=0,
                         expected_candidate: tuple[int, str] | None = None):
    """Yield bytes in a private temporary directory after TUF validation.

    The caller supplies a python-tuf Updater initialized with its independently
    trusted pinned root, persistent metadata cache and restricted HTTPS origin.
    The caller serializes update checks for a given channel. This function does
    not activate anything or replace native signature/package-identity checks.
    """
    identity(app_id, channel)
    require(type(highest_sequence) is int and 0 <= highest_sequence <= 2**53 - 1, "无效的最高发行序号")
    updater.refresh()
    with TemporaryDirectory(prefix="frontier-staging-") as temp:
        directory = Path(temp)
        apps = validate_catalog(_metadata(updater, "catalog.json", directory, "catalog.json"))
        app = next((row for row in apps if (row["app_id"], row["channel"]) == (app_id, channel)), None)
        require(app is not None, "应用或渠道未发布")
        release = _metadata(updater, app["manifest"], directory, "release.json")
        products = validate_release(release, app)
        require(release["sequence"] > highest_sequence, "已检查过该发行序号或发现旧版本")
        artifact = next((p for p in products if (p["platform"], p["arch"]) == (platform, arch)), None)
        require(artifact is not None, "无此平台制品")
        target = _target(updater, artifact["target"], artifact["size"])
        require((target.length, target.hashes["sha256"]) == (artifact["size"], artifact["sha256"]),
                "清单和 TUF 制品要求不一致")
        if expected_candidate is not None:
            require((release["sequence"], artifact["sha256"]) == expected_candidate,
                    "已验证的发行版本或摘要与独立批准不一致；未下载制品。")
        path = directory / ("package." + artifact["kind"])
        updater.download_target(target, str(path))
        with path.open("rb") as stream:
            check_stream(stream, artifact["size"], artifact["sha256"])
        yield StagedRelease(app_id, channel, release["version"], release["sequence"],
                            artifact["kind"], artifact["sha256"], path)
