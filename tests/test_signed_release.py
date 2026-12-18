"""Sign in-memory TUF roles using ephemeral keys; no network or external programs."""
import asyncio
from contextlib import contextmanager
from dataclasses import replace
import hashlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit
from zipfile import ZipFile

from platform_core.local_windows_approval import LocalWindowsTestLaunch, read_local_windows_approval
from platform_core.signed_release import read_signed_catalog, stage_signed_release
from platform_core.version_store import VersionStore
from platform_core.windows_game_install import install_approved_windows_app

try:
    from securesystemslib.signer import CryptoSigner
    from tuf.api.exceptions import DownloadHTTPError, RepositoryError
    from tuf.api.metadata import MetaFile, Metadata, Root, Snapshot, TargetFile, Targets, Timestamp
    from tuf.ngclient import Updater
    from tuf.ngclient.fetcher import FetcherInterface
except ImportError:
    CryptoSigner = None
    FetcherInterface = object

APP = "platform-check"
CHANNEL = "preview"
MANIFEST = f"releases/{APP}/{CHANNEL}.json"
PACKAGE = f"artifacts/{APP}/{CHANNEL}/2/check.zip"
ORIGIN = "https://frontier-test.invalid/"


def encode(obj):
    return json.dumps(obj, separators=(",", ":")).encode("utf-8")


class LocalFixture(FetcherInterface):
    """Test transport only; keys and content remain in memory."""
    def __init__(self, files):
        self.files = files
        self.requests = []

    def _fetch(self, url):
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.netloc != "frontier-test.invalid" or parts.query or parts.fragment:
            raise DownloadHTTPError("unauthorized fixture path", 400)
        self.requests.append(parts.path)
        if parts.path not in self.files:
            raise DownloadHTTPError("fixture path missing", 404)
        yield self.files[parts.path]


@unittest.skipIf(CryptoSigner is None, "install requirements-release.txt")
class SignedReleaseTests(unittest.TestCase):
    def fixture(self, *, wrong_digest=False, expired=False, executable_field=False, sequence=2,
                windows_candidate=False, app_id=APP, signing_key=None, clock=None, roles_version=1):
        buf = io.BytesIO()
        with ZipFile(buf, "w") as package:
            package.writestr("readme.txt", f"Independent fixture {sequence}; no executable.")
            if windows_candidate:
                package.writestr("test.exe", b"test-only bytes; mock native verification")
        blob = buf.getvalue()
        manifest = f"releases/{app_id}/{CHANNEL}.json"
        row = {"app_id": app_id, "channel": CHANNEL, "manifest": manifest}
        package_path = f"artifacts/{app_id}/{CHANNEL}/{sequence}/check.zip"
        artifact = {"target": package_path, "platform": "windows", "arch": "x86_64", "kind": "zip",
                    "size": len(blob), "sha256": "0" * 64 if wrong_digest else hashlib.sha256(blob).hexdigest()}
        release = {"schema": 1, "app_id": app_id, "channel": CHANNEL, "sequence": sequence,
                   "version": "0.2-test", "artifacts": [artifact]}
        if executable_field:
            release["command"] = "do-not-run"
        data = {"catalog.json": encode({"schema": 1, "apps": [row]}), manifest: encode(release), package_path: blob}
        key = signing_key or CryptoSigner.generate_ed25519()
        now = clock or datetime.now(timezone.utc).replace(microsecond=0)
        future = now + timedelta(days=2)
        root = Root(expires=future, consistent_snapshot=False)
        for role in ("root", "targets", "timestamp", "snapshot"):
            root.add_key(key.public_key, role)
        m_targets = Targets(version=roles_version, expires=future,
                            targets={n: TargetFile.from_data(n, v, ["sha256"]) for n, v in data.items()})
        m_snapshot = Snapshot(version=roles_version, expires=future,
                              meta={"targets.json": MetaFile(version=roles_version)})
        m_timestamp = Timestamp(version=roles_version, expires=now - timedelta(seconds=1) if expired else future,
                                snapshot_meta=MetaFile(version=roles_version))
        files = {"/targets/" + n: v for n, v in data.items()}
        for name, role in (("root", root), ("targets", m_targets), ("snapshot", m_snapshot), ("timestamp", m_timestamp)):
            md = Metadata(role)
            md.sign(key)
            files["/metadata/" + name + ".json"] = md.to_bytes()
        return files, blob

    def updater(self, files, *, fetcher=None):
        cache = tempfile.TemporaryDirectory()
        self.addCleanup(cache.cleanup)
        return Updater(cache.name, ORIGIN + "metadata/", target_base_url=ORIGIN + "targets/",
                       bootstrap=files["/metadata/root.json"], fetcher=fetcher or LocalFixture(files))

    def run_stage(self, files, **kwargs):
        return stage_signed_release(self.updater(files), app_id=APP, channel=CHANNEL,
                                    platform="windows", arch="x86_64", **kwargs)

    def test_verifies_real_signatures_and_cleans_private_stage(self):
        files, original = self.fixture()
        with self.run_stage(files) as release:
            self.assertEqual(release.path.read_bytes(), original)
            self.assertEqual(release.sequence, 2)
        self.assertFalse(release.path.exists())

    def test_approved_windows_install_rejects_changed_metadata_before_package_download(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        store = VersionStore(Path(home).resolve() / "private", APP, CHANNEL)
        first, one = self.fixture(sequence=1, windows_candidate=True)
        newest, two = self.fixture(sequence=2, windows_candidate=True)
        pin = "a" * 64

        def install(files, approved, approved_sha, sidecar_sequence, on_stage=None):
            fetcher = LocalFixture(files)
            updater = self.updater(files, fetcher=fetcher)
            action = install_approved_windows_app(
                updater, store, platform="windows", arch="x86_64",
                approved_sequence=approved, approved_sha256=approved_sha,
                publisher_sha256=pin, entrypoint="test.exe", on_local_verification=on_stage,
                sidecars={"readme.txt": hashlib.sha256(
                    f"Independent fixture {sidecar_sequence}; no executable.".encode()).hexdigest()})
            return action, fetcher

        with patch("platform_core.windows_game_install.verify_installer") as signer:
            install_first, _ = install(first, 1, hashlib.sha256(one).hexdigest(), 1)
            previous = asyncio.run(install_first)
            self.assertEqual(signer.call_count, 1)
            before = {p.relative_to(store.home).as_posix(): p.read_bytes()
                      for p in store.home.rglob("*") if p.is_file()}
            signer.reset_mock()

            for seq, pin_digest in ((3, hashlib.sha256(two).hexdigest()), (2, "0" * 64)):
                rejected = Mock()
                action, seen = install(newest, seq, pin_digest, 2, rejected)
                with self.subTest(sequence=seq, digest=pin_digest[:5]):
                    with self.assertRaisesRegex(ValueError, "独立批准不一致；未下载"):
                        asyncio.run(action)
                    self.assertIn("/targets/" + MANIFEST, seen.requests)
                    self.assertNotIn("/targets/" + PACKAGE, seen.requests)
                    after = {p.relative_to(store.home).as_posix(): p.read_bytes()
                             for p in store.home.rglob("*") if p.is_file()}
                    self.assertEqual(after, before)
                    self.assertEqual(store.state()["current"], previous.record)
                    signer.assert_not_called()
                    rejected.assert_not_called()

            stage_calls = []

            def stage():
                self.assertIn("/targets/" + PACKAGE, seen.requests)
                self.assertEqual(store.state()["current"], previous.record)
                signer.assert_not_called()
                stage_calls.append("verified-download")

            install_next, seen = install(newest, 2, hashlib.sha256(two).hexdigest(), 2, stage)
            current = asyncio.run(install_next)
            self.assertEqual(stage_calls, ["verified-download"])
            self.assertIn("/targets/" + PACKAGE, seen.requests)
            self.assertEqual(current.record, store.verified_state()["current"])
            self.assertEqual((current.directory / "test.exe").read_bytes(), b"test-only bytes; mock native verification")
            signer.assert_called_once()
            self.assertEqual(signer.call_args.kwargs["publisher_sha256"], pin)

    def test_host_windows_lifecycle_with_one_approved_store_and_separate_platform(self):
        app = "mira-host-install-demo"
        row = {"app_id": app, "channel": CHANNEL}
        home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        store = VersionStore(home / "private", app, CHANNEL)
        user_files = {
            home / "saves" / "test-world.sav": b"\x00exact-save\xff",
            home / "mod-library" / "test-mod.zip": b"exact-local-mod",
        }
        for path, content in user_files.items():
            path.parent.mkdir()
            path.write_bytes(content)

        def check_user_files():
            self.assertEqual({path: path.read_bytes() for path in user_files}, user_files)

        cache = self.enterContext(tempfile.TemporaryDirectory())
        key = CryptoSigner.generate_ed25519()
        clock = datetime.now(timezone.utc).replace(microsecond=0)
        sources = {n: self.fixture(sequence=n, app_id=app, windows_candidate=True,
                                   signing_key=key, clock=clock, roles_version=n)
                   for n in (1, 2)}
        bootstrap = sources[1][0]["/metadata/root.json"]
        self.assertEqual(bootstrap, sources[2][0]["/metadata/root.json"])
        version = 1
        requested = []
        p = home / "approval.json"
        raw = encode({"schema": 1, "scope": "mira-local-windows-test", **row,
                      "platform": "windows", "arch": "x86_64", "publisher_sha256": "a" * 64,
                      "entrypoint": "test.exe", "versions": [
                          {"sequence": n, "sha256": hashlib.sha256(blob).hexdigest(),
                           "sidecars": {"readme.txt": hashlib.sha256(
                               f"Independent fixture {n}; no executable.".encode()).hexdigest()}}
                          for n, (_files, blob) in sources.items()]})
        p.write_bytes(raw)
        approval = read_local_windows_approval(p, expected_sha256=hashlib.sha256(raw).hexdigest())

        @contextmanager
        def open_updater():
            transport = LocalFixture(sources[version][0])
            requested.append(transport.requests)
            yield Updater(cache, ORIGIN + "metadata/", target_base_url=ORIGIN + "targets/",
                          bootstrap=bootstrap, fetcher=transport)

        host = LocalWindowsTestLaunch(approval, store, 1, install_sequence=1, open_updater=open_updater)
        with (patch("platform_core.windows_game_install.os", SimpleNamespace(name="nt")),
              patch("platform_core.windows_game_install.verify_installer") as signer,
              patch("platform_core.windows_game_install.subprocess.Popen") as process):
            self.assertIsNone(host.install_candidate({"app_id": "unbroken-frontier", "channel": CHANNEL}))
            self.assertIsNone(replace(host, open_updater=None).install_candidate(row))
            offer = host.install_candidate(row)
            self.assertIsNotNone(offer)
            self.assertEqual(requested, [])
            self.assertFalse(store.pointer.exists())
            current = asyncio.run(host.install(row, offer))
            self.assertTrue(current.available(row))
            self.assertIsNone(current.install_candidate(row))
            self.assertIn(f"/targets/artifacts/{app}/{CHANNEL}/1/check.zip", requested[-1])
            old = store.state()["current"]
            state_bytes = store.pointer.read_bytes()
            installed = store.home / "installed" / old.sha256
            self.assertTrue(installed.is_dir())
            check_user_files()

            # The only simulated operations are the native signature boundary
            # and process creation; nothing launches as part of installation.
            process.assert_not_called()
            current.start(row)
            process.assert_called_once_with([str(installed / "test.exe")], cwd=installed, shell=False)
            check_user_files()

            version = 2
            update = replace(current, install_sequence=2)
            offer_b = update.install_candidate(row)
            self.assertIsNotNone(offer_b)
            signer.side_effect = ValueError("fixture publisher declined")
            with self.assertRaisesRegex(ValueError, "publisher declined"):
                asyncio.run(update.install(row, offer_b))
            self.assertIn(f"/targets/artifacts/{app}/{CHANNEL}/2/check.zip", requested[-1])
            self.assertEqual(store.pointer.read_bytes(), state_bytes)
            self.assertTrue(installed.is_dir())
            self.assertFalse((store.home / "installed" / offer_b.sha256).exists())
            self.assertFalse((store.blobs / offer_b.sha256).exists())
            self.assertEqual(process.call_count, 1)
            check_user_files()

            def unexpected_ledger_change(*_args, **_kwargs):
                self.assertTrue((store.home / ".writer").is_file())
                changed = json.loads(state_bytes)
                changed["highest"] = 2
                store.pointer.write_bytes(encode(changed))

            signer.side_effect = unexpected_ledger_change
            with self.assertRaisesRegex(ValueError, "安装验证期间活动版本记录发生变化"):
                asyncio.run(update.install(row, offer_b))
            self.assertEqual(store.state()["current"], old)
            self.assertEqual(store.state()["highest"], 2)
            self.assertFalse((store.home / "installed" / offer_b.sha256).exists())
            self.assertFalse((store.blobs / offer_b.sha256).exists())
            check_user_files()

            # Only the test removes its injected out-of-band mutation.
            store.pointer.write_bytes(state_bytes)
            signer.side_effect = None
            updated = asyncio.run(update.install(row, offer_b))
            self.assertTrue(updated.available(row))
            self.assertEqual(store.state()["previous"], old)
            latest = store.state()["current"]
            self.assertEqual(latest.sequence, 2)
            other_tree = store.home / "installed" / latest.sha256
            self.assertTrue(installed.is_dir())
            self.assertEqual(process.call_count, 1)
            check_user_files()

            updated.start(row)
            self.assertEqual(process.call_count, 2)
            process.assert_called_with([str(other_tree / "test.exe")], cwd=other_tree, shell=False)
            check_user_files()

            shown = updated.rollback_candidate(row)
            self.assertEqual(shown, (latest, old))
            reverted = asyncio.run(updated.rollback(row, shown))
            self.assertEqual(store.state(), {"current": old, "previous": latest, "highest": 2})
            self.assertTrue(reverted.available(row))
            self.assertEqual(process.call_count, 2)
            check_user_files()

            shown = reverted.uninstall_candidate(row)
            result = reverted.uninstall(row, shown)
            self.assertEqual(result.removed, (old.sha256, latest.sha256))
            self.assertEqual(result.remaining, ())
            self.assertEqual(store.state(), {"current": None, "previous": None, "highest": 2})
            self.assertFalse(installed.exists())
            self.assertFalse(other_tree.exists())
            self.assertTrue(all((store.blobs / record.sha256).is_file() for record in (old, latest)))
            self.assertEqual(process.call_count, 2)
            check_user_files()

        # Reopen the platform in a fresh interpreter after the app is gone.
        # This runs MIRA, not the dummy application or any Windows executable.
        reopened = subprocess.run([sys.executable, "-m", "desktop.app", "--headless"],
                                  cwd=Path(__file__).resolve().parents[1], check=True,
                                  capture_output=True, text=True, timeout=15)
        self.assertEqual(json.loads(reopened.stdout), [])
        self.assertIsNone(VersionStore(store.home, app, CHANNEL, create=False).state()["current"])
        check_user_files()

    def test_library_is_verified_without_downloading_manifest_or_artifact(self):
        files, _ = self.fixture()
        del files["/targets/" + MANIFEST], files["/targets/" + PACKAGE]
        self.assertEqual(read_signed_catalog(self.updater(files)),
                         [{"app_id": APP, "channel": CHANNEL, "manifest": MANIFEST}])

    def test_invalid_signed_library_fails_instead_of_falling_back(self):
        files, _ = self.fixture()
        files["/targets/catalog.json"] = encode({"schema": 1, "apps": []})
        with self.assertRaises(RepositoryError):
            read_signed_catalog(self.updater(files))


    def test_artifact_tampering_at_same_length_fails(self):
        files, original = self.fixture()
        files["/targets/" + PACKAGE] = b"!" + original[1:]
        with self.assertRaises(RepositoryError), self.run_stage(files):
            self.fail("tampered product reached caller")

    def test_signed_manifest_hash_must_agree_with_signed_target(self):
        files, _ = self.fixture(wrong_digest=True)
        for approval in (None, (999, "f" * 64)):
            with (self.assertRaisesRegex(ValueError, "清单和 TUF 制品要求不一致"),
                  self.run_stage(files, expected_candidate=approval)):
                self.fail("mismatched product reached caller")

    def test_signed_executable_hook_not_supported(self):
        files, _ = self.fixture(executable_field=True)
        with self.assertRaisesRegex(ValueError, "不符合协议"), self.run_stage(files):
            self.fail("unexpected field reached caller")

    def test_signed_replay_rejected(self):
        files, _ = self.fixture()
        with self.assertRaisesRegex(ValueError, "旧版本"), self.run_stage(files, highest_sequence=2):
            self.fail("stale product reached caller")

    def test_expired_tuf_rejected(self):
        files, _ = self.fixture(expired=True)
        with self.assertRaises(RepositoryError), self.run_stage(files):
            self.fail("expired metadata reached caller")

    def test_different_signing_identity_rejected(self):
        files, _ = self.fixture()
        alien_files, _ = self.fixture()
        files["/metadata/timestamp.json"] = alien_files["/metadata/timestamp.json"]
        with self.assertRaises(RepositoryError), self.run_stage(files):
            self.fail("wrong publisher reached caller")


    def test_real_signed_a_to_b_then_health_rejects_and_restores_a(self):
        async def scenario():
            with tempfile.TemporaryDirectory() as work:
                store = VersionStore(Path(work) / "private", APP, CHANNEL)
                player_file = Path(work) / "player-save.txt"
                player_file.write_bytes(b"unrelated user data")
                artifact_a = artifact_b = None
                for seq in (1, 2):
                    files, payload = self.fixture(sequence=seq)
                    with self.run_stage(files, highest_sequence=store.state()["highest"]) as staged:
                        await store.activate(staged, validate=lambda p, r: p.read_bytes() == payload,
                                             health=lambda _p, _r: True)
                    if seq == 1:
                        artifact_a = store.state()["current"]
                    else:
                        artifact_b = store.state()["current"]
                self.assertEqual(store.state(), {"current": artifact_b, "previous": artifact_a, "highest": 2})
                stable = store.pointer.read_bytes()
                files, _ = self.fixture(sequence=3)

                async def rejected(_p, _r):
                    await asyncio.sleep(0)
                    raise RuntimeError("fixture health failure")

                with self.run_stage(files, highest_sequence=2) as staged:
                    with self.assertRaisesRegex(RuntimeError, "health failure"):
                        await store.activate(staged, validate=lambda _p, _r: True, health=rejected)
                self.assertEqual(store.pointer.read_bytes(), stable)
                self.assertEqual(await store.rollback(validate=lambda _p, _r: True, health=lambda _p, _r: True), artifact_a)
                self.assertEqual(store.state(), {"current": artifact_a, "previous": artifact_b, "highest": 2})
                self.assertEqual(player_file.read_bytes(), b"unrelated user data")

        asyncio.run(scenario())
