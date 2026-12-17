import importlib.util
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest

spec = importlib.util.spec_from_file_location(
    "verify_preview_subsystems",
    Path(__file__).resolve().parents[1] / "packaging/windows/verify_preview_subsystems.py",
)
verify = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verify)


class PreviewWindowsSubsystems(unittest.TestCase):
    def test_accepts_only_the_requested_pe_subsystem(self):
        with TemporaryDirectory() as directory:
            exe = Path(directory) / "launcher.exe"
            raw = bytearray(158)
            raw[:2] = b"MZ"
            struct.pack_into("<I", raw, 60, 64)
            raw[64:68] = b"PE\0\0"
            struct.pack_into("<H", raw, 84, 70)
            struct.pack_into("<H", raw, 88, 0x20B)
            struct.pack_into("<H", raw, 156, 2)
            exe.write_bytes(raw)
            verify.check_subsystem(exe, 2)
            with self.assertRaisesRegex(ValueError, "expected subsystem 3"):
                verify.check_subsystem(exe, 3)
            exe.write_bytes(raw[:-1])
            with self.assertRaisesRegex(ValueError, "invalid PE header"):
                verify.check_subsystem(exe, 2)
