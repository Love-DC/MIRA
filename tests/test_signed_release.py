"""Sign in-memory TUF roles using ephemeral keys; no network or external programs."""
import hashlib
import io
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import ZipFile

from platform_core.signed_release import stage_signed_release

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

    def _fetch(self, url):
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.netloc != "frontier-test.invalid" or parts.query or parts.fragment:
            raise DownloadHTTPError("unauthorized fixture path", 400)
        if parts.path not in self.files:
            raise DownloadHTTPError("fixture path missing", 404)
        yield self.files[parts.path]


@unittest.skipIf(CryptoSigner is None, "install requirements-release.txt")
class SignedReleaseTests(unittest.TestCase):
    def fixture(self, *, wrong_digest=False, expired=False, executable_field=False):
        buf = io.BytesIO()
        with ZipFile(buf, "w") as package:
            package.writestr("readme.txt", "Independent fixture; no executable.")
        blob = buf.getvalue()
        row = {"app_id": APP, "channel": CHANNEL, "manifest": MANIFEST}
        artifact = {"target": PACKAGE, "platform": "windows", "arch": "x86_64", "kind": "zip",
                    "size": len(blob), "sha256": "0" * 64 if wrong_digest else hashlib.sha256(blob).hexdigest()}
        release = {"schema": 1, "app_id": APP, "channel": CHANNEL, "sequence": 2,
                   "version": "0.2-test", "artifacts": [artifact]}
        if executable_field:
            release["command"] = "do-not-run"
        data = {"catalog.json": encode({"schema": 1, "apps": [row]}), MANIFEST: encode(release), PACKAGE: blob}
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

    def updater(self, files):
        cache = tempfile.TemporaryDirectory()
        self.addCleanup(cache.cleanup)
        return Updater(cache.name, ORIGIN + "metadata/", target_base_url=ORIGIN + "targets/",
                       bootstrap=files["/metadata/root.json"], fetcher=LocalFixture(files))

    def run_stage(self, files, **kwargs):
        return stage_signed_release(self.updater(files), app_id=APP, channel=CHANNEL,
                                    platform="windows", arch="x86_64", **kwargs)

    def test_verifies_real_signatures_and_cleans_private_stage(self):
        files, original = self.fixture()
        with self.run_stage(files) as release:
            self.assertEqual(release.path.read_bytes(), original)
            self.assertEqual(release.sequence, 2)
        self.assertFalse(release.path.exists())

    def test_artifact_tampering_at_same_length_fails(self):
        files, original = self.fixture()
        files["/targets/" + PACKAGE] = b"!" + original[1:]
        with self.assertRaises(RepositoryError), self.run_stage(files):
            self.fail("tampered product reached caller")

    def test_signed_manifest_hash_must_agree_with_signed_target(self):
        files, _ = self.fixture(wrong_digest=True)
        with self.assertRaisesRegex(ValueError, "不一致"), self.run_stage(files):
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
