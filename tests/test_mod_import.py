import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from mods.import_package import MAX_ZIP, import_package
from mods.profile import Invalid


class ModImportTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.library = self.root / "library"
        self.library.mkdir(mode=0o700)
        self.package = self.root / "creator.zip"
        manifest = self.root / "manifest.json"
        manifest.write_bytes(self.cli("tools.mod_creator", "template", "maker.test"))
        self.cli("tools.mod_creator", "pack", manifest, self.package)

    def cli(self, module, *args):
        return subprocess.check_output([sys.executable, "-m", module, *map(str, args)])

    def test_creator_to_library_and_idempotency(self):
        first = json.loads(self.cli("mods.import_package", self.package, self.library))
        content = self.library / (first["sha256"] + ".json")
        inode = content.stat().st_ino
        self.assertEqual(json.loads(content.read_bytes())["id"], "maker.test")
        self.assertEqual(first, import_package(self.package, self.library))
        self.assertEqual(inode, content.stat().st_ino)

    def test_existing_content_is_never_replaced(self):
        spec = import_package(self.package, self.library)
        file = self.library / (spec["sha256"] + ".json")
        file.write_bytes(b"{}")
        with self.assertRaises(Invalid):
            import_package(self.package, self.library)
        self.assertEqual(file.read_bytes(), b"{}")

    def test_zip_with_extra_member_not_imported(self):
        with ZipFile(self.package, "a") as archive:
            archive.writestr("notes.txt", "not part of the package")
        with self.assertRaises(Invalid):
            import_package(self.package, self.library)
        self.assertEqual(list(self.library.iterdir()), [])

    def test_archive_size_is_bounded(self):
        self.package.write_bytes(b" " * (MAX_ZIP + 1))
        with self.assertRaises(Invalid):
            import_package(self.package, self.library)
        self.assertEqual(list(self.library.iterdir()), [])
