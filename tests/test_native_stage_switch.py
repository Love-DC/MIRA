"""Native Windows checks for a virtual application version pointer, never UF or MIRA."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from zipfile import ZipFile

import test_signed_release as signed

if signed.CryptoSigner is not None:
    from tuf.ngclient import Updater

    from platform_core.desktop_bundle import prepare_desktop_candidate
    from platform_core.preview_launch import PINS
    from platform_core.signed_release import stage_signed_release
    from platform_core.version_store import VersionStore
    from platform_core.windows_publisher import verify_installer
    from tools.build_preview_feed import build_preview_series


APP = "native-transaction-fixture"
MANIFEST = f"releases/{APP}/preview.json"
ENTRY = "platform-check.exe"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def source_tree(directory, sequence, payload):
    target = f"artifacts/{APP}/preview/{sequence}/fixture.zip"
    archive = directory / target
    archive.parent.mkdir(parents=True)
    with ZipFile(archive, "w") as pack:
        pack.writestr(ENTRY, payload)
    data = archive.read_bytes()
    for name, body in {
        "catalog.json": dict(schema=1, apps=[dict(app_id=APP, channel="preview", manifest=MANIFEST)]),
        MANIFEST: dict(schema=1, app_id=APP, channel="preview", sequence=sequence, version=f"{sequence}-test",
                       artifacts=[dict(target=target, platform="windows", arch="x86_64", kind="zip",
                                       size=len(data), sha256=digest(data))]),
    }.items():
        document = directory / name
        document.parent.mkdir(parents=True, exist_ok=True)
        document.write_text(json.dumps(body), encoding="utf-8")
    return directory


@unittest.skipUnless(os.name == "nt" and signed.CryptoSigner is not None
                     and os.environ.get("GITHUB_ACTIONS") == "true"
                     and os.environ.get("MIRA_NATIVE_STAGE_FIXTURES"),
                     "requires the isolated native Windows integration fixture job")
class NativeStageSwitchTests(unittest.IsolatedAsyncioTestCase):
    async def test_native_rejection_or_failed_process_health_keeps_previous_active_build(self):
        directory = Path(os.environ["MIRA_NATIVE_STAGE_FIXTURES"]).resolve(strict=True)
        trusted_fixture = Path(os.environ["MIRA_NATIVE_SIGNED_FIXTURE"]).resolve(strict=True)
        runner = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
        self.assertTrue(directory.is_relative_to(runner) and trusted_fixture.is_relative_to(runner))
        fixture = {slot: (directory / slot / ENTRY).read_bytes() for slot in ("A", "B")}
        self.assertEqual({slot: digest(data) for slot, data in fixture.items()}, PINS["Windows"])
        vendor_bytes = trusted_fixture.read_bytes()
        pin = os.environ["MIRA_NATIVE_PUBLISHER_SHA256"]
        wrong_pin = ("0" if pin[0] != "0" else "1") + pin[1:]
        with tempfile.TemporaryDirectory(dir=runner) as temporary:
            work = Path(temporary)
            scratch = work / "private-scratch"
            scratch.mkdir(mode=0o700)
            marker = work / "unrelated-save.txt"
            marker.write_bytes(b"player file not touched")
            data = dict((i, source_tree(work / f"release-{i}", i, payload))
                        for i, payload in enumerate((fixture["A"], vendor_bytes, fixture["B"]), 1))
            feed = work / "feed"
            build_preview_series(tuple(data[i] for i in (1, 2, 3)), feed)
            trusted_root = (feed / "1/metadata/root.json").read_bytes()
            store = VersionStore(work / "store", APP, "preview")
            missing_state = work / "missing-marker"
            missing_state.mkdir()

            def select(i):
                folder = feed / str(i)
                files = {"/" + path.relative_to(folder).as_posix(): path.read_bytes()
                         for path in folder.rglob("*") if path.is_file()}
                cache = work / f"metadata-{i}"
                cache.mkdir()
                updater = Updater(str(cache), signed.ORIGIN + "metadata/",
                                  target_base_url=signed.ORIGIN + "targets/",
                                  bootstrap=trusted_root, fetcher=signed.LocalFixture(files))
                return stage_signed_release(updater, app_id=APP, channel="preview", platform="windows",
                                            arch="x86_64", highest_sequence=store.state()["highest"])

            def prepare(path, record):
                return prepare_desktop_candidate(path, record, scratch=scratch, entrypoint=ENTRY)

            def permitted_fixture(path, record, slot):
                with prepare(path, record) as candidate:
                    self.assertEqual(digest(candidate.executable.read_bytes()), PINS["Windows"][slot])
                return True

            def healthy_a(path, record):
                with prepare(path, record) as candidate:
                    self.assertEqual(digest(candidate.executable.read_bytes()), PINS["Windows"]["A"])
                    result = subprocess.run([str(candidate.executable), "--version"], cwd=candidate.directory,
                                            stdin=subprocess.DEVNULL, capture_output=True, timeout=10, check=True)
                    self.assertEqual(result.stdout.strip(), b"Platform Check 0.1.0")
                return True

            def deny_publisher(path, record):
                with prepare(path, record) as candidate:
                    verify_installer(candidate.executable, expected_sha256=digest(vendor_bytes),
                                     publisher_sha256=wrong_pin)
                return True

            def unexpected_health(*args):
                self.fail("Rejected publisher must not reach native health checking")

            def not_healthy_b(path, record):
                with prepare(path, record) as candidate:
                    self.assertEqual(digest(candidate.executable.read_bytes()), PINS["Windows"]["B"])
                    result = subprocess.run([str(candidate.executable), "--test-state", "read", str(missing_state)],
                                            cwd=candidate.directory, stdin=subprocess.DEVNULL,
                                            capture_output=True, timeout=10, check=False)
                    self.assertEqual(result.returncode, 1)
                    self.assertIn(b"platform-check-fixture-v1.marker", result.stderr)
                return False

            with select(1) as a:
                current = await store.activate(a, validate=lambda p, r: permitted_fixture(p, r, "A"),
                                               health=healthy_a)
            pointer = store.pointer.read_bytes()
            with select(2) as bad_publisher:
                with self.assertRaisesRegex(ValueError, "independently pinned publisher"):
                    await store.activate(bad_publisher, validate=deny_publisher, health=unexpected_health)
            self.assertEqual(store.pointer.read_bytes(), pointer)
            self.assertEqual(store.verified_state()["current"], current)
            with select(3) as failing_process:
                with self.assertRaisesRegex(ValueError, "健康检查"):
                    await store.activate(failing_process, validate=lambda p, r: permitted_fixture(p, r, "B"),
                                         health=not_healthy_b)
            self.assertEqual(store.pointer.read_bytes(), pointer)
            self.assertEqual(store.verified_state(), {"current": current, "previous": None, "highest": 1})
            self.assertEqual([blob.name for blob in store.blobs.iterdir()], [current.sha256])
            self.assertEqual(list(scratch.iterdir()), [])
            self.assertEqual(marker.read_bytes(), b"player file not touched")
