"""Sign in-memory TUF roles using ephemeral keys; no network or external programs."""
import asyncio
import hashlib
import io
import json
import tempfile
import unittest
from unittest.mock import patch
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import ZipFile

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
    def fixture(self, *, wrong_digest=False, expired=False, executable_field=False, sequence=2, windows_candidate=False):
        buf = io.BytesIO()
        with ZipFile(buf, "w") as package:
            package.writestr("readme.txt", f"Independent fixture {sequence}; no executable.")
            if windows_candidate:
                package.writestr("test.exe", b"test-only bytes; mock native verification")
        blob = buf.getvalue()
        row = {"app_id": APP, "channel": CHANNEL, "manifest": MANIFEST}
        package_path = f"artifacts/{APP}/{CHANNEL}/{sequence}/check.zip"
        artifact = {"target": package_path, "platform": "windows", "arch": "x86_64", "kind": "zip",
                    "size": len(blob), "sha256": "0" * 64 if wrong_digest else hashlib.sha256(blob).hexdigest()}
        release = {"schema": 1, "app_id": APP, "channel": CHANNEL, "sequence": sequence,
                   "version": "0.2-test", "artifacts": [artifact]}
        if executable_field:
            release["command"] = "do-not-run"
        data = {"catalog.json": encode({"schema": 1, "apps": [row]}), MANIFEST: encode(release), package_path: blob}
        key = CryptoSigner.generate_ed25519()
        now = datetime.now(timezone.utc).replace(microsecond=0)
        future = now + timedelta(days=2)
        root = Root(expires=future, consistent_snapshot=False)
        for role in ("root", "targets", "timestamp", "snapshot"):
            root.add_key(key.public_key, role)
        m_targets = Targets(expires=future, targets={n: TargetFile.from_data(n, v, ["sha256"]) for n, v in data.items()})
        m_snapshot = Snapshot(expires=future, meta={"targets.json": MetaFile(version=1)})
        m_timestamp = Timestamp(expires=now - timedelta(seconds=1) if expired else future, snapshot_meta=MetaFile(version=1))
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

        def install(files, approved, approved_sha, sidecar_sequence):
            fetcher = LocalFixture(files)
            updater = self.updater(files, fetcher=fetcher)
            action = install_approved_windows_app(
                updater, store, platform="windows", arch="x86_64",
                approved_sequence=approved, approved_sha256=approved_sha,
                publisher_sha256=pin, entrypoint="test.exe", sidecars={"readme.txt": hashlib.sha256(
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
                action, seen = install(newest, seq, pin_digest, 2)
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

            install_next, seen = install(newest, 2, hashlib.sha256(two).hexdigest(), 2)
            current = asyncio.run(install_next)
            self.assertIn("/targets/" + PACKAGE, seen.requests)
            self.assertEqual(current.record, store.verified_state()["current"])
            self.assertEqual((current.directory / "test.exe").read_bytes(), b"test-only bytes; mock native verification")
            signer.assert_called_once()
            self.assertEqual(signer.call_args.kwargs["publisher_sha256"], pin)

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
