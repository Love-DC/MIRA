"""Assembly Field exercises the generic offline catalog without gaining trust."""

import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

from experiments.assembly.tools.build_catalog_sample import APP_ID, EXE, FILES, build_catalog
from platform_core.catalog import verify_local


REPO = Path(__file__).resolve().parents[1]


class AssemblyCatalogSampleTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.source, self.output = root / "public export", root / "offline catalog"
        self.source.mkdir()
        # Header-shaped fixture only; never executed. Real Godot export is verified separately.
        self.pe = bytearray(90)
        self.pe[:2] = b"MZ"
        struct.pack_into("<I", self.pe, 60, 64)
        struct.pack_into("<4sH", self.pe, 64, b"PE\0\0", 0x8664)
        struct.pack_into("<H", self.pe, 88, 0x20B)
        for name in FILES:
            path = self.source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"public notice fixture")
        (self.source / EXE).write_bytes(self.pe)
        (self.source / "SOURCE-COMMIT.txt").write_text("a" * 40 + "\n", encoding="ascii")
        self.declare_digest()

    def declare_digest(self):
        sha = hashlib.sha256((self.source / EXE).read_bytes()).hexdigest()
        (self.source / "SHA256SUMS.txt").write_text(f"{sha}  {EXE}\n", encoding="ascii")

    def test_discovery_does_not_authorize_installation_or_require_uf(self):
        app = build_catalog(self.source, self.output)
        self.assertEqual(verify_local(self.output), (1, 1))
        manifest = json.loads((self.output / app["manifest"]).read_bytes())
        zip_path = self.output / manifest["artifacts"][0]["target"]
        with ZipFile(zip_path) as archive:
            self.assertEqual(set(archive.namelist()), set(FILES))
            self.assertEqual(archive.read(EXE), self.pe)
        view = subprocess.run(
            [sys.executable, "-X", "utf8", "-m", "desktop.app", "--headless",
             "--catalog", str(self.output)], cwd=REPO, capture_output=True,
            text=True, encoding="utf-8", timeout=15, check=True,
        )
        self.assertEqual(json.loads(view.stdout), [{
            "app_id": APP_ID, "channel": "preview", "title": APP_ID,
            "installable": False, "launchable": False,
        }])

    def test_bad_export_checksum_does_not_publish_catalog(self):
        (self.source / EXE).write_bytes(self.pe + b"changed after export")
        with self.assertRaises(ValueError):
            build_catalog(self.source, self.output)
        self.assertFalse(self.output.exists())

    def test_non_windows_or_wrong_architecture_is_not_labeled_windows_x64(self):
        struct.pack_into("<H", self.pe, 68, 0xAA64)
        (self.source / EXE).write_bytes(self.pe)
        self.declare_digest()
        with self.assertRaisesRegex(ValueError, "x86-64"):
            build_catalog(self.source, self.output)
        self.assertFalse(self.output.exists())

    def test_existing_output_is_not_replaced(self):
        self.output.mkdir()
        sentinel = self.output / "notes.txt"
        sentinel.write_bytes(b"keep")
        with self.assertRaisesRegex(ValueError, "new catalog"):
            build_catalog(self.source, self.output)
        self.assertEqual(list(self.output.iterdir()), [sentinel])
        self.assertEqual(sentinel.read_bytes(), b"keep")


if __name__ == "__main__":
    unittest.main()
