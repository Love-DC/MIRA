"""Opt-in test: real Go builds, AMD64 PE validation and Linux lifecycle."""
from hashlib import sha256
import os
from pathlib import Path
import platform
import struct
import subprocess
import sys
import tempfile
import unittest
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
