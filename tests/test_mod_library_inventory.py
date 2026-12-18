from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from desktop.mod_import_ui import LIBRARY_NAME, read_library
from mods.import_package import import_package
from tools.mod_creator import archive, validate


class ModLibraryInventoryTests(unittest.TestCase):
    def test_reopen_sees_one_import_even_if_imported_twice(self):
        with TemporaryDirectory() as folder:
            parent = Path(folder)
            self.assertEqual(read_library(parent), ([], 0, False))
            library = parent / LIBRARY_NAME
            self.assertFalse(library.exists())
            library.mkdir(mode=0o700)
            source = parent / "source.json"
            source.write_text('{"schema":1,"id":"maker.test","version":1,'
                              '"default_enabled":false,"provider":"content"}', encoding="utf-8")
            payload, descriptor = validate(source)
            package = parent / "sample.zip"
            package.write_bytes(archive(payload, descriptor))
            self.assertEqual(import_package(package, library), descriptor)
            self.assertEqual(import_package(package, library), descriptor)
            saved = library / (descriptor["sha256"] + ".json")
            before = saved.read_bytes()
            self.assertEqual(read_library(parent), ([("maker.test", 1, descriptor["sha256"])], 0, False))
            # A new inventory request reads the same persisted data from disk.
            self.assertEqual(read_library(Path(str(parent))), ([("maker.test", 1, descriptor["sha256"])], 0, False))
            self.assertEqual(list(library.iterdir()), [saved])
            self.assertEqual(saved.read_bytes(), before)

    def test_bad_address_and_damaged_record_are_not_listed(self):
        with TemporaryDirectory() as folder:
            parent = Path(folder)
            library = parent / LIBRARY_NAME
            library.mkdir(mode=0o700)
            files = {library / "unverified.json": b"{}", library / (("0" * 64) + ".json"): b"{not-json"}
            for path, content in files.items():
                path.write_bytes(content)
            self.assertEqual(read_library(parent), ([], 2, False))
            self.assertEqual({path: path.read_bytes() for path in library.iterdir()}, files)
