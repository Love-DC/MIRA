import json
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory
import unittest

TOOLS = Path(__file__).resolve().parents[1] / "tools"
receiver = runpy.run_path(str(TOOLS / "review_assembly_mod.pyw"))
exporter = runpy.run_path(str(TOOLS / "export_assembly_mod.pyw"))


class AssemblyModReceiverTests(unittest.TestCase):
    def test_explicit_save_from_real_exported_archive(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            archive, target = root / "route.zip", root / "my-choice.json"
            exported = exporter["export_mod"](archive, "studio.clear_route", 1, "external", None)
            original = archive.read_bytes()
            mod, choice = receiver["inspect_zip"](archive)
            self.assertEqual(mod, exported)
            self.assertEqual((choice["routes"], choice["fog"]), ("external", None))
            self.assertFalse(target.exists())
            receiver["save_choice"](target, choice)
            output = target.read_bytes()
            self.assertEqual(json.loads(output), choice)
            with self.assertRaises(FileExistsError):
                receiver["save_choice"](target, {**choice, "routes": "grid_astar"})
            self.assertEqual(target.read_bytes(), output)
            self.assertEqual(archive.read_bytes(), original)

    def test_share_bundle_and_unrelated_content_are_not_accepted(self):
        from tools import mod_creator
        with TemporaryDirectory() as folder:
            root = Path(folder)
            with self.assertRaises(ValueError):
                receiver["inspect_zip"](root / "work.mira-assembly.zip")
            manifest = root / "mod.json"
            manifest.write_text(json.dumps({"schema":1, "id":"studio.other", "version":1,
                                             "provider":"content","default_enabled":False}))
            payload, descriptor = mod_creator.validate(manifest)
            archive = root / "other.zip"
            archive.write_bytes(mod_creator.archive(payload, descriptor))
            with self.assertRaises(ValueError):
                receiver["inspect_zip"](archive)
