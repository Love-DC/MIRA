"""Opt-in test: real Go builds, AMD64 PE validation and Linux lifecycle."""
import asyncio
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import struct
import subprocess
import sys
import tempfile
import unittest
from urllib.parse import urlsplit
import zipfile

GO = os.environ.get("FRONTIER_FIXTURE_GO")
BUILD = Path(__file__).resolve().parents[1] / "fixtures" / "windows-app" / "build.py"


@unittest.skipUnless(GO, "set FRONTIER_FIXTURE_GO to a Go compiler to exercise both builds")
class WindowsFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.root = Path(folder.name)
        for target in ("windows", "linux"):
            if target == "linux" and not cls.linux:
                continue
            subprocess.run([sys.executable, str(BUILD), "--go", GO, "--target", target,
                            "--output", str(cls.root / target)], check=True)

    linux = sys.platform.startswith("linux") and platform.machine().lower() in ("amd64", "x86_64")

    def test_windows_x64_zip_contains_only_platform_exe(self):
        hashes = []
        for slot, version in (("A", b"0.1.0"), ("B", b"0.2.0")):
            directory = self.root / "windows" / slot
            binary = (directory / "platform-check.exe").read_bytes()
            with zipfile.ZipFile(directory / "platform-check.zip") as archive:
                self.assertEqual(archive.namelist(), ["platform-check.exe"])
                self.assertEqual(archive.read("platform-check.exe"), binary)
            self.assertEqual(binary[:2], b"MZ")
            offset, = struct.unpack_from("<I", binary, 0x3C)
            self.assertEqual(binary[offset:offset+4], b"PE\0\0")
            self.assertEqual(struct.unpack_from("<H", binary, offset+4)[0], 0x8664)
            self.assertEqual(struct.unpack_from("<H", binary, offset+24)[0], 0x20B)
            self.assertIn(version, binary)
            hashes.append(sha256(binary).hexdigest())
        self.assertNotEqual(*hashes)

    @unittest.skipUnless(linux, "runs fixture natively on Linux amd64")
    def test_native_first_launch_update_rollback_and_marker_conservation(self):
        a, b = (self.root / "linux" / slot / "platform-check" for slot in ("A", "B"))
        with tempfile.TemporaryDirectory(dir=self.root) as path:
            saved = Path(path)
            marker = saved / "platform-check-fixture-v1.marker"
            launch = subprocess.check_output([a], cwd=saved, text=True)
            self.assertIn("Platform Check 0.1.0", launch)
            self.assertEqual(list(saved.iterdir()), [])
            def run(exe, *args, check=True):
                return subprocess.run([exe, *args], check=check, text=True,
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            self.assertNotEqual(run(a, "--test-state", "read", saved, check=False).returncode, 0)
            run(a, "--test-state", "write", saved)
            before = marker.read_bytes()
            self.assertNotEqual(run(b, "--test-state", "write", saved, check=False).returncode, 0)
            self.assertIn("0.2.0", run(b, "--test-state", "read", saved).stdout)
            self.assertIn("0.1.0", run(a, "--test-state", "read", saved).stdout)
            self.assertEqual(marker.read_bytes(), before)
            self.assertNotEqual(run(a, "--test-state", "read", ".", check=False).returncode, 0)
            marker.write_bytes(b"x" * len(before))
            self.assertNotEqual(run(a, "--test-state", "read", saved, check=False).returncode, 0)


    def test_signed_windows_packages_activate_reject_and_rollback(self):
        from tuf.api.exceptions import DownloadHTTPError
        from tuf.ngclient import Updater
        from tuf.ngclient.fetcher import FetcherInterface

        from platform_core.desktop_bundle import prepare_desktop_candidate
        from platform_core.signed_release import stage_signed_release
        from platform_core.version_store import VersionStore
        from tools.build_preview_feed import build_preview_series

        fixture_root = self.root / "windows"
        app_id, channel = "platform-check", "preview"
        manifest = f"releases/{app_id}/{channel}.json"

        class StageFetcher(FetcherInterface):
            def __init__(self, stage):
                self.stage = stage

            def _fetch(self, url):
                path = self.stage / urlsplit(url).path.lstrip("/")
                if not path.is_file():
                    raise DownloadHTTPError("missing test target", 404)
                with path.open("rb") as stream:
                    yield from iter(lambda: stream.read(65536), b"")

        def source(root, sequence, release, archive):
            target = f"artifacts/{app_id}/{channel}/{sequence}/platform-check.zip"
            files = {
                "catalog.json": json.dumps({"schema": 1, "apps": [
                    {"app_id": app_id, "channel": channel, "manifest": manifest}]}).encode(),
                manifest: json.dumps({"schema": 1, "app_id": app_id, "channel": channel,
                    "sequence": sequence, "version": release, "artifacts": [{
                        "target": target, "platform": "windows", "arch": "x86_64", "kind": "zip",
                        "size": len(archive), "sha256": sha256(archive).hexdigest()}]}).encode(),
                target: archive,
            }
            for name, data in files.items():
                destination = root / name
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(data)
            return root

        async def verify(case):
            stable_fixtures = [
                (fixture_root / slot / "platform-check.zip").read_bytes() for slot in ("A", "B")]
            expected = [sha256((fixture_root / slot / "platform-check.exe").read_bytes()).hexdigest()
                        for slot in ("A", "B")]
            with zipfile.ZipFile(case / "missing-launcher.zip", "w") as raw:
                raw.writestr("readme.txt", "No executable in this intentionally incomplete candidate.")
            products = (*stable_fixtures, (case / "missing-launcher.zip").read_bytes())
            sources = [source(case / f"source-{index}", index, f"0.{index}.0", data)
                       for index, data in enumerate(products, 1)]
            feed = case / "feed"
            build_preview_series(sources, feed)

            cache = case / "metadata-cache"
            cache.mkdir(mode=0o700)
            trusted = (feed / "1/metadata/root.json").read_bytes()
            stage_root = case / "dry-run-candidates"
            stage_root.mkdir(mode=0o700)
            store = VersionStore(case / "versions", app_id, channel)
            sentinel = case / "test-save.txt"
            sentinel.write_bytes(b"not a platform-owned file")

            def validate(path, record):
                with prepare_desktop_candidate(path, record, scratch=stage_root,
                                               entrypoint="platform-check.exe") as candidate:
                    return sha256(candidate.executable.read_bytes()).hexdigest() == expected[record.sequence - 1]

            def updater(index):
                origin = "https://fixture.invalid/"
                return Updater(str(cache), origin + "metadata/", target_base_url=origin + "targets/",
                    bootstrap=trusted, fetcher=StageFetcher(feed / str(index)))

            async def activate(index):
                with stage_signed_release(updater(index), app_id=app_id, channel=channel,
                                          platform="windows", arch="x86_64",
                                          highest_sequence=store.state()["highest"]) as package:
                    return await store.activate(package, validate=validate, health=lambda _p, _r: True)

            self.assertEqual((await activate(1)).sequence, 1)
            self.assertEqual((await activate(2)).sequence, 2)
            before = store.pointer.read_bytes()
            with self.assertRaisesRegex(ValueError, "缺少指定"):
                await activate(3)
            self.assertEqual(store.pointer.read_bytes(), before)
            self.assertEqual((await store.rollback(validate=validate, health=lambda _p, _r: True)).sequence, 1)
            self.assertEqual(store.state()["highest"], 2)
            self.assertEqual(store.state()["previous"].sequence, 2)
            self.assertEqual(list(stage_root.iterdir()), [])
            self.assertEqual(sentinel.read_bytes(), b"not a platform-owned file")

        with tempfile.TemporaryDirectory(dir=self.root) as path:
            asyncio.run(verify(Path(path)))
