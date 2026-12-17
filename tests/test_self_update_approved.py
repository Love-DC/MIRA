from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from test_signed_release import CryptoSigner, LocalFixture, ORIGIN

if CryptoSigner is not None:
    from tuf.api.exceptions import RepositoryError
    from tuf.ngclient import Updater
    from platform_core.self_update_approved import INSTALLER, verify_approved_update
    from platform_core.windows_publisher import verify_installer
    from tools.build_preview_feed import build_preview_feed


@unittest.skipIf(CryptoSigner is None, "requires TUF")
class ApprovedInstallerTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        work = Path(tmp.name)
        self.installed = work / "installed"
        self.installed.write_bytes(b"installed program never modified")
        self.scratch, self.cache = work / "scratch", work / "cache"
        for directory in (self.scratch, self.cache):
            directory.mkdir(mode=0o700)
        self.build_feed(work, b"MZ synthetic installer never run")

    def build_feed(self, work, payload):
        manifest, target = "releases/mira/preview.json", "artifacts/mira/preview/4/setup.zip"
        source, self.feed = work / "source", work / "feed"
        self.payload = payload
        archive = source / target
        archive.parent.mkdir(parents=True)
        with ZipFile(archive, "w") as bundle:
            bundle.writestr(INSTALLER, self.payload)
        data = archive.read_bytes()
        self.digest = sha256(data).hexdigest()
        for name, info in {
            "catalog.json": dict(schema=1, apps=[dict(app_id="mira", channel="preview", manifest=manifest)]),
            manifest: dict(schema=1, app_id="mira", channel="preview", sequence=4, version="4-test",
                           artifacts=[dict(target=target, platform="windows", arch="x86_64", kind="zip",
                                           size=len(data), sha256=self.digest)]),
        }.items():
            output = source / name
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(json.dumps(info), encoding="utf-8")
        build_preview_feed(source, self.feed)
        self.root = (self.feed / "metadata/root.json").read_bytes()
        self.files = {"/" + p.relative_to(self.feed).as_posix(): p.read_bytes()
                      for p in self.feed.rglob("*") if p.is_file()}

    def approved(self, **kwargs):
        updated = Updater(str(self.cache), ORIGIN+"metadata/", target_base_url=ORIGIN+"targets/",
                          bootstrap=self.root, fetcher=LocalFixture(self.files))
        defaults = dict(highest_sequence=3, approved_sequence=4, approved_sha256=self.digest,
                        publisher_sha256="a"*64, scratch=self.scratch)
        return verify_approved_update(updated, **{**defaults, **kwargs})

    def test_signed_feed_and_independent_publisher_both_required(self):
        def verify_os_signature(path):
            self.assertEqual(path.name, INSTALLER)
            self.assertEqual(path.read_bytes(), self.payload)
            return "a"*64
        with patch("platform_core.windows_publisher._windows_verifier",
                   side_effect=verify_os_signature) as native:
            receipt = self.approved()
            self.assertEqual(receipt["sha256"], self.digest)
            self.assertEqual(receipt["installer_sha256"], sha256(self.payload).hexdigest())
            self.assertEqual(receipt["activation"], "not-performed")
            native.assert_called_once()
        with patch("platform_core.windows_publisher._windows_verifier", return_value="b"*64):
            with self.assertRaisesRegex(ValueError, "pinned publisher"):
                self.approved()
        self.assertEqual(list(self.scratch.iterdir()), [])
        self.assertEqual(self.installed.read_bytes(), b"installed program never modified")

    def test_newly_signed_but_unapproved_identity_never_reaches_windows(self):
        with patch("platform_core.windows_publisher._windows_verifier") as native:
            for override in (dict(approved_sha256="0"*64), dict(approved_sequence=5)):
                with self.assertRaisesRegex(ValueError, "changed since approval"):
                    self.approved(**override)
            native.assert_not_called()
        self.assertEqual(list(self.scratch.iterdir()), [])

    @unittest.skipUnless(os.name == "nt" and os.environ.get("MIRA_NATIVE_SIGNED_FIXTURE"),
                         "requires a signed fixture provided by the isolated Windows job")
    def test_native_authenticode_positive_with_independent_pin(self):
        work = self.scratch.parent / "native-fixture"
        self.build_feed(work, Path(os.environ["MIRA_NATIVE_SIGNED_FIXTURE"]).read_bytes())
        pin = os.environ["MIRA_NATIVE_PUBLISHER_SHA256"]
        receipt = self.approved(publisher_sha256=pin)
        self.assertEqual(receipt["sha256"], self.digest)
        self.assertEqual(receipt["installer_sha256"], sha256(self.payload).hexdigest())
        self.assertEqual(receipt["activation"], "not-performed")

        wrong_pin = ("0" if pin[0] != "0" else "1") + pin[1:]
        with self.assertRaisesRegex(ValueError, "independently pinned publisher"):
            self.approved(publisher_sha256=wrong_pin)

        target = "/targets/artifacts/mira/preview/4/setup.zip"
        original = self.files[target]
        self.files[target] = bytes([original[0] ^ 1]) + original[1:]
        with self.assertRaises(RepositoryError):
            self.approved(publisher_sha256=pin)
        self.assertEqual(list(self.scratch.iterdir()), [])
        self.assertEqual(self.installed.read_bytes(), b"installed program never modified")

    @unittest.skipUnless(os.name == "nt" and os.environ.get("MIRA_NATIVE_UNTRUSTED_FIXTURE"),
                         "requires a freshly signed fixture with no runner trust")
    def test_native_signed_fixture_without_os_trust_is_rejected(self):
        path = Path(os.environ["MIRA_NATIVE_UNTRUSTED_FIXTURE"])
        with self.assertRaisesRegex(ValueError, "valid embedded Authenticode"):
            verify_installer(path, expected_sha256=sha256(path.read_bytes()).hexdigest(),
                             publisher_sha256=os.environ["MIRA_NATIVE_UNTRUSTED_SHA256"])
