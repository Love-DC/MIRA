"""One GitHub-hosted Windows experiment; not a platform or game launcher."""
from __future__ import annotations

import argparse
import asyncio
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from unittest.mock import patch
from zipfile import ZipFile

from tuf.api.exceptions import DownloadHTTPError
from tuf.ngclient import Updater
from tuf.ngclient.fetcher import FetcherInterface

from platform_core.version_store import VersionStore
from platform_core.windows_game_install import (
    install_approved_windows_app,
    verify_approved_windows_launch,
)
from tools.build_preview_feed import build_preview_series

APP = "openssh-version-fixture"
CHANNEL = "preview"
ENTRY = "ssh.exe"
DLL = "libcrypto.dll"
VERSION_RE = rb"OpenSSH_for_Windows_10\.4p1(?=[,\s])"
ORIGIN = "https://mira-version-fixture.invalid/"
UPSTREAM_ZIP_SHA256 = "b67ff8becd203502190ec42ac7787c24c2cd3325ed7700485fe7a1c83d2a7957"
SSH_SHA256 = "ee115a1b833261034dcb2e5b862e6571f6dcedc084c555ea0df45ae7fd42c5e0"
SIDE_CARS = {DLL: "b4cbfd202d52ec0f094bfa328414c74b05b51234df95d2eb42e5fdb47160c9b5"}
# Source-audited test fixture pin only. Never put this pin in a product policy.
FIXTURE_PUBLISHER = "d33927e4dda9b91def9f8ed282549a49217ed8cacf54577a690963cbc5eff3ed"


def digest(data: bytes) -> str:
    return sha256(data).hexdigest()


def ensure_runner(path: Path):
    runner = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
    if (os.name != "nt" or os.environ.get("GITHUB_ACTIONS") != "true"
            or os.environ.get("MIRA_RUN_EXTERNAL_VERSION_PROBE") != "1"
            or path.resolve(strict=True) != path or not path.is_relative_to(runner) or path == runner):
        raise ValueError("explicit disposable Windows runner approval is required")


class LocalFixtureFeed(FetcherInterface):
    """Serve the current test feed from fixed in-memory files; no network."""
    def __init__(self, root):
        self.files = {"/" + path.relative_to(root).as_posix(): path.read_bytes()
                      for path in root.rglob("*") if path.is_file()}

    def _fetch(self, url):
        parts = urlsplit(url)
        if (parts.scheme != "https" or parts.netloc != "mira-version-fixture.invalid"
                or parts.query or parts.fragment or parts.path not in self.files):
            raise DownloadHTTPError("absent fixture target", 404)
        yield self.files[parts.path]


def official_payload(archive):
    if archive.is_symlink() or not archive.is_file() or archive.stat().st_size > 10 * 1024**2:
        raise ValueError("only the exact approved release ZIP is accepted")
    if digest(archive.read_bytes()) != UPSTREAM_ZIP_SHA256:
        raise ValueError("official release ZIP pin differs")
    with ZipFile(archive) as bundle:
        selected = {}
        for name, pinned in {ENTRY: SSH_SHA256, **SIDE_CARS}.items():
            key = "OpenSSH-Win64/" + name
            match = [info for info in bundle.infolist() if info.filename == key]
            if len(match) != 1 or not 0 < match[0].file_size <= 10 * 1024**2:
                raise ValueError("official member missing or ambiguous")
            value = bundle.read(match[0])
            if digest(value) != pinned:
                raise ValueError("official fixture member pin differs")
            selected[name] = value
    return selected


def write_source(directory, sequence, payload):
    manifest = f"releases/{APP}/{CHANNEL}.json"
    target = f"artifacts/{APP}/{CHANNEL}/{sequence}/fixture.zip"
    path = directory / target
    path.parent.mkdir(parents=True)
    with ZipFile(path, "w") as package:
        for name, value in payload.items():
            package.writestr(name, value)
        # Distinct releases of the test packaging, not different SSH binaries.
        package.comment = f"isolated release {sequence}".encode()
    data = path.read_bytes()
    checksum = digest(data)
    for name, obj in {
        "catalog.json": {"schema": 1, "apps": [{"app_id": APP, "channel": CHANNEL, "manifest": manifest}]},
        manifest: {"schema": 1, "app_id": APP, "channel": CHANNEL, "sequence": sequence,
                   "version": f"{sequence}-fixture", "artifacts": [
                       {"target": target, "platform": "windows", "arch": "x86_64", "kind": "zip",
                        "size": len(data), "sha256": checksum}]},
    }.items():
        output = directory / name
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(obj), encoding="utf-8")
    return checksum


def _run_probe_process(entry: Path, home: Path) -> str:
    system = Path(os.environ["SystemRoot"])
    clean_env = dict(SystemRoot=str(system), WINDIR=str(system), PATH=str(system / "System32"),
                     TEMP=str(home), TMP=str(home), HOME=str(home), USERPROFILE=str(home),
                     PROGRAMDATA=str(home), APPDATA=str(home), LOCALAPPDATA=str(home),
                     HOMEDRIVE=home.drive, HOMEPATH=str(home)[len(home.drive):])
    result = subprocess.run([str(entry), "-V"], cwd=entry.parent, env=clean_env,
                            shell=False, stdin=subprocess.DEVNULL, capture_output=True,
                            timeout=12, check=False)
    output = (result.stdout + b"\n" + result.stderr).replace(b"\x00", b"")
    banner = re.search(VERSION_RE, output)
    if result.returncode != 0 or banner is None:
        raise ValueError("approved version-only fixture did not report its expected identity")
    return banner.group().decode("ascii")


def run_approved_version_probe(store, *, approved_sequence: int, approved_sha256: str) -> str:
    """An explicit test-only action, with no configurable command or arguments."""
    ensure_runner(store.home)
    if (store.app_id, store.channel) != (APP, CHANNEL):
        raise ValueError("this is only the independent OpenSSH version fixture")
    with store._writer():
        # No action uses a stale launch receipt or a path from the feed.
        verify_approved_windows_launch(
            store, platform="windows", arch="x86_64", approved_sequence=approved_sequence,
            approved_sha256=approved_sha256, publisher_sha256=FIXTURE_PUBLISHER,
            entrypoint=ENTRY, sidecars=SIDE_CARS)
        entry = store.home / "installed" / approved_sha256 / ENTRY
        # Bind the startup to this independently known exact program, not just
        # the trusted publisher (which can sign other executables).
        if digest(entry.read_bytes()) != SSH_SHA256:
            raise ValueError("verified installed fixture is not the approved command")
        with TemporaryDirectory(dir=store.home, prefix=".isolated-profile-") as userdata:
            return _run_probe_process(entry, Path(userdata))


async def exercise(archive: Path, root: Path):
    ensure_runner(root)
    payload = official_payload(archive)
    sources = tuple(root / f"source-{i}" for i in (1, 2))
    hashes = [write_source(folder, i, payload) for i, folder in enumerate(sources, 1)]
    feed = root / "ephemeral-feed"
    build_preview_series(sources, feed)
    trust = (feed / "1/metadata/root.json").read_bytes()
    store = VersionStore(root / "isolated-fixture-app", APP, CHANNEL)
    front_end = root / "unrelated-platform-file"
    front_end.write_bytes(b"not a fixture path")
    user_save = root / "unrelated-save"
    user_save.write_bytes(b"not fixture data")
    installed = None
    for seq, checksum in enumerate(hashes, 1):
        with TemporaryDirectory(dir=root) as cache:
            updater = Updater(cache, ORIGIN + "metadata/", target_base_url=ORIGIN + "targets/",
                              bootstrap=trust, fetcher=LocalFixtureFeed(feed / str(seq)))
            installed = await install_approved_windows_app(
                updater, store, platform="windows", arch="x86_64", approved_sequence=seq,
                approved_sha256=checksum, publisher_sha256=FIXTURE_PUBLISHER,
                entrypoint=ENTRY, sidecars=SIDE_CARS)
    if installed is None:
        raise RuntimeError("fixture absent")
    previous = store.state()["previous"]
    if previous is None or previous.sequence != 1:
        raise RuntimeError("fixture packaging versions were not isolated")
    pointer = store.pointer.read_bytes()

    def require_refusal(action, text):
        try:
            action()
        except ValueError as error:
            if text not in str(error):
                raise
        else:
            raise RuntimeError("failed fixture approval reached process selection")

    with patch.object(sys.modules[__name__], "_run_probe_process",
                      side_effect=AssertionError("refused fixture reached the process call")):
        require_refusal(lambda: run_approved_version_probe(store, approved_sequence=1,
                                                           approved_sha256=hashes[0]),
                        "differs from the explicit approval")
        sidecar = installed.directory / DLL
        sidecar.write_bytes(b"invalid isolated fixture sidecar")
        try:
            require_refusal(lambda: run_approved_version_probe(store, approved_sequence=2,
                                                               approved_sha256=hashes[1]),
                            "sidecar does not match")
        finally:
            sidecar.write_bytes(payload[DLL])
    print("MIRA_EXPLICIT_VERSION_PROBE rejected=stale_approval,changed_sidecar", flush=True)

    real_probe = _run_probe_process

    def check_lock(entry, home):
        if not (store.home / ".writer").is_file() or not entry.is_absolute():
            raise RuntimeError("expected an absolute executable and held writer lock")
        return real_probe(entry, home)

    with patch.object(sys.modules[__name__], "_run_probe_process", side_effect=check_lock) as probe:
        version = run_approved_version_probe(store, approved_sequence=2, approved_sha256=hashes[1])
        probe.assert_called_once()
    if (store.home / ".writer").exists() or store.pointer.read_bytes() != pointer:
        raise RuntimeError("version probe changed active state")
    if front_end.read_bytes() != b"not a fixture path" or user_save.read_bytes() != b"not fixture data":
        raise RuntimeError("version probe changed unrelated files")
    print("MIRA_EXPLICIT_VERSION_PROBE version=" + version + " exit=0", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--approved-isolated-version-probe", action="store_true", required=True)
    parser.add_argument("archive", type=Path)
    parser.add_argument("scratch", type=Path)
    args = parser.parse_args()
    asyncio.run(exercise(args.archive, args.scratch))


if __name__ == "__main__":
    main()
