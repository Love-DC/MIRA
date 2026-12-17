"""Offline tests; the real source pin is additionally checked with upstream bytes."""
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import verify_upstream as verifier


class VerifyUpstream(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.source = root / "GridSearch.py"
        self.license = root / "LICENSE"
        self.notice = root / "kept-license.txt"
        data = b'raise RuntimeError("must not be executed")\n'
        self.source.write_bytes(data)
        self.license.write_bytes(verifier.LOCAL_NOTICE.read_bytes())
        self.notice.write_bytes(self.license.read_bytes())
        for name, value in (
            ("SOURCE_SHA256", sha256(data).hexdigest()),
            ("LOCAL_NOTICE", self.notice),
        ):
            override = patch.object(verifier, name, value)
            override.start()
            self.addCleanup(override.stop)

    def run_verifier(self):
        stdout, stderr = StringIO(), StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            result = verifier.main(["--source", str(self.source), "--license", str(self.license)])
        return result, stdout.getvalue(), stderr.getvalue()

    def test_exact_source_and_license_are_accepted_without_execution(self):
        code, stdout, stderr = self.run_verifier()
        self.assertEqual(code, 0)
        self.assertIn("exact source and byte-identical MIT notice", stdout)
        self.assertIn("does not execute upstream code or test the adapter", stdout)
        self.assertEqual(stderr, "")

    def test_different_source_revision_is_rejected(self):
        self.source.write_bytes(b'raise RuntimeError("different release")\n')
        code, _, stderr = self.run_verifier()
        self.assertEqual(code, 1)
        self.assertIn("Upstream source: SHA-256 mismatch", stderr)

    def test_license_newline_conversion_is_rejected(self):
        self.license.write_bytes(self.license.read_bytes().replace(b"\n", b"\r\n"))
        code, _, stderr = self.run_verifier()
        self.assertEqual(code, 1)
        self.assertIn("Upstream MIT license: SHA-256 mismatch", stderr)

    def test_changed_preserved_notice_is_rejected(self):
        self.notice.write_bytes(self.notice.read_bytes() + b"tampered\n")
        code, _, stderr = self.run_verifier()
        self.assertEqual(code, 1)
        self.assertIn("MIRA's preserved MIT notice: SHA-256 mismatch", stderr)

    def test_missing_local_file_is_rejected(self):
        self.source.unlink()
        code, _, stderr = self.run_verifier()
        self.assertEqual(code, 1)
        self.assertIn("Upstream source: expected a local file", stderr)


class VerifyShadowUpstream(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.source = root / "shadowcasting.py"
        self.license = root / "LICENSE.txt"
        self.notice = root / "kept-cc0.txt"
        source_bytes = b'raise RuntimeError("must not be executed")\n'
        self.source.write_bytes(source_bytes)
        self.license.write_bytes(verifier.SHADOW_NOTICE.read_bytes())
        self.notice.write_bytes(self.license.read_bytes())
        for name, value in (("SHADOW_SOURCE_SHA256", sha256(source_bytes).hexdigest()),
                            ("SHADOW_NOTICE", self.notice)):
            override = patch.object(verifier, name, value)
            override.start()
            self.addCleanup(override.stop)

    def run_verifier(self, provider="shadow_fog"):
        stdout, stderr = StringIO(), StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = verifier.main(["--provider", provider, "--source", str(self.source),
                                  "--license", str(self.license)])
        return code, stdout.getvalue(), stderr.getvalue()

    def test_pinned_shadow_inputs_succeed_without_execution(self):
        code, stdout, stderr = self.run_verifier()
        self.assertEqual((code, stderr), (0, ""))
        self.assertIn(verifier.SHADOW_COMMIT, stdout)
        self.assertIn("byte-identical CC0 notice", stdout)

    def test_shadow_inputs_cannot_be_accepted_under_gridsearch_pin(self):
        code, _, stderr = self.run_verifier("external")
        self.assertEqual(code, 1)
        self.assertIn("GridSearch verification failed: Upstream source: SHA-256 mismatch", stderr)

    def test_shadow_source_edit_is_rejected(self):
        self.source.write_bytes(self.source.read_bytes() + b"# changed")
        code, _, stderr = self.run_verifier()
        self.assertEqual(code, 1)
        self.assertIn("Upstream source: SHA-256 mismatch", stderr)

    def test_shadow_notice_edit_is_rejected(self):
        self.notice.write_bytes(self.notice.read_bytes() + b"changed")
        code, _, stderr = self.run_verifier()
        self.assertEqual(code, 1)
        self.assertIn("MIRA's preserved CC0 notice: SHA-256 mismatch", stderr)


if __name__ == "__main__":
    unittest.main()
