from hashlib import sha256
import os
from pathlib import Path
from subprocess import CalledProcessError
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from platform_core.windows_publisher import verify_installer


class WindowsPublisherTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "installer [$].exe"
        self.path.write_bytes(b"MZ opaque fixture bytes")
        self.expected = sha256(self.path.read_bytes()).hexdigest()
        self.pin = "a" * 64

    def verify(self):
        verify_installer(self.path, expected_sha256=self.expected, publisher_sha256=self.pin)

    def test_hash_bound_before_native_call(self):
        with patch("platform_core.windows_publisher._windows_verifier", return_value=self.pin) as native:
            self.verify()
            self.path.write_bytes(b"changed bytes")
            with self.assertRaisesRegex(ValueError, "differs from TUF"):
                self.verify()
            native.assert_called_once_with(self.path)

    def test_wrong_and_malformed_signers_rejected(self):
        for signer in ("b" * 64, "é" * 64, None):
            with self.subTest(signer=signer), patch(
                "platform_core.windows_publisher._windows_verifier", return_value=signer
            ), self.assertRaisesRegex(ValueError, "independently pinned publisher"):
                self.verify()

    def test_changes_after_signature_check_rejected(self):
        def mutate(path):
            path.write_bytes(b"changed bytes")
            return self.pin

        with patch("platform_core.windows_publisher._windows_verifier", side_effect=mutate):
            with self.assertRaisesRegex(ValueError, "changed during publisher verification"):
                self.verify()

    @unittest.skipUnless(os.name == "nt" and os.environ.get("MIRA_UNSIGNED_PREVIEW_INSTALLER"),
                         "requires this Windows job's unsigned installer")
    def test_native_preview_installer_refused_with_correct_digest(self):
        installer = Path(os.environ["MIRA_UNSIGNED_PREVIEW_INSTALLER"])
        original = sha256(installer.read_bytes()).hexdigest()
        with self.assertRaisesRegex(ValueError, "valid embedded Authenticode") as refused:
            verify_installer(installer, expected_sha256=original, publisher_sha256=self.pin)
        cause = refused.exception.__cause__
        self.assertIsInstance(cause, CalledProcessError)
        self.assertIn(b"Missing valid embedded Authenticode publisher", cause.stderr)
        self.assertEqual(sha256(installer.read_bytes()).hexdigest(), original)
