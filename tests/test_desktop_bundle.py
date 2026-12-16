import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZIP_DEFLATED, ZipFile

from platform_core.desktop_bundle import prepare_desktop_candidate
from platform_core.version_store import CachedRelease


class DesktopBundleTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / "test.zip"
        self.scratch = self.root / "scratch"
        self.scratch.mkdir()

    def bundle(self, entries, *, launcher="Tools/Notes.exe"):
        with ZipFile(self.source, "w", ZIP_DEFLATED) as package:
            for name, contents in entries:
                package.writestr(name, contents)
        payload = self.source.read_bytes()
        record = CachedRelease("0.1", 1, "zip", hashlib.sha256(payload).hexdigest(), len(payload))
        return prepare_desktop_candidate(self.source, record, scratch=self.scratch, entrypoint=launcher)

    def test_real_zip_candidate_and_disposal(self):
        with self.bundle([
            ("Tools/Notes.exe", b"not executable on purpose"),
            ("Tools/", b""),
            ("Assets/hint.txt", b"hello"),
            ("Assets/empty/", b""),
        ]) as candidate:
            self.assertEqual(candidate.executable.read_bytes(), b"not executable on purpose")
            self.assertEqual((candidate.directory / "Assets/hint.txt").read_bytes(), b"hello")
            self.assertTrue((candidate.directory / "Assets/empty").is_dir())
            self.assertFalse((candidate.directory.parent / "unpacking").exists())
        self.assertFalse(candidate.directory.exists())
        self.assertEqual(list(self.scratch.iterdir()), [])

    def test_exact_launch_file_spelling(self):
        with self.assertRaisesRegex(ValueError, "缺少指定"):
            with self.bundle([("Tools/notes.exe", b"test")]):
                self.fail("unexpected candidate")
        self.assertEqual(list(self.scratch.iterdir()), [])

    def test_case_conflicts_and_windows_device_names(self):
        for extras in (
            [("tools/Readme.txt", b"collision")],
            [("Tools/Notes.exe/readme.txt", b"file-directory collision")],
            [("Assets/reserved/NUL.txt", b"reserved name")],
        ):
            with self.subTest(extras=extras), self.assertRaises(ValueError):
                with self.bundle([("Tools/Notes.exe", b"test"), *extras]):
                    self.fail("unexpected candidate")
        self.assertEqual(list(self.scratch.iterdir()), [])

    def test_declared_totals_checked_before_scratch_creation(self):
        with patch("platform_core.desktop_bundle._MAX_EXPANDED", 8), self.assertRaises(ValueError):
            with self.bundle([("Tools/Notes.exe", b"12345"), ("readme.txt", b"6789")]):
                self.fail("unexpected candidate")
        self.assertEqual(list(self.scratch.iterdir()), [])

    def test_tamper_rejected_before_extraction(self):
        staged = self.bundle([("Tools/Notes.exe", b"test")])
        binary = bytearray(self.source.read_bytes())
        binary[-1] ^= 1
        self.source.write_bytes(binary)
        with self.assertRaises(ValueError), staged:
            self.fail("unexpected candidate")
        self.assertEqual(list(self.scratch.iterdir()), [])

    def test_cleanup_if_validator_raises(self):
        with self.assertRaisesRegex(RuntimeError, "signer check failed"):
            with self.bundle([("Tools/Notes.exe", b"test")]):
                raise RuntimeError("signer check failed")
        self.assertEqual(list(self.scratch.iterdir()), [])
