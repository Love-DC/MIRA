import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from desktop.mod_import_ui import LIBRARY_NAME, show_library
from mods.import_package import import_package
from mods.manifest_handoff import stage_local_manifest
from tools.mod_creator import archive, validate


class ModManifestHandoffTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.library = self.root / LIBRARY_NAME
        self.library.mkdir(mode=0o700)
        self.mod_id = "studio.dune_hopper"
        source = self.root / "input.json"
        source.write_text(json.dumps({
            "schema": 1, "id": self.mod_id, "version": 2, "default_enabled": False,
            "provider": "content", "plants": [{"name": "Dune Reed"}],
        }), encoding="utf-8")
        self.original, spec = validate(source)
        package = self.root / "source.zip"
        package.write_bytes(archive(self.original, spec))
        imported = import_package(package, self.library)
        self.record = (self.mod_id, imported["version"], imported["sha256"])
        self.source = self.library / (self.record[2] + ".json")

    def exports(self):
        return sorted(self.root.glob("mira-mod-export-*"))

    def test_copy_is_exact_and_keeps_prior_copy_and_library(self):
        first = stage_local_manifest(self.library, self.record)
        second = stage_local_manifest(self.library, self.record)
        self.assertNotEqual(first, second)
        self.assertEqual(first.name, self.mod_id + ".json")
        self.assertEqual(len(self.exports()), 2)
        with first.open("rb") as retained:
            self.assertEqual(retained.read(), self.original)
        self.assertEqual(second.read_bytes(), self.original)
        self.assertEqual(hashlib.sha256(second.read_bytes()).hexdigest(), self.record[2])
        self.assertEqual(list(self.library.iterdir()), [self.source])
        self.assertEqual(self.source.read_bytes(), self.original)
        self.assertFalse(json.loads(second.read_bytes())["default_enabled"])

    def test_wrong_version_or_replaced_digest_never_creates_export(self):
        with self.assertRaises(ValueError):
            stage_local_manifest(self.library, (self.mod_id, 1, self.record[2]))
        changed = self.original.replace(b'"version":2', b'"version":3')
        self.assertNotEqual(changed, self.original)
        self.source.write_bytes(changed)
        with self.assertRaises(ValueError):
            stage_local_manifest(self.library, self.record)
        self.assertEqual(self.exports(), [])
        self.assertEqual(self.source.read_bytes(), changed)

    @unittest.skipUnless(os.environ.get("MIRA_TEST_TK") == "1", "requires native Tk test display")
    def test_selected_library_button_stages_manifest_and_rechecks_record(self):
        import tkinter as tk

        root = tk.Tk()
        self.addCleanup(root.destroy)
        show_library(root, self.root)
        root.update()
        window = next(child for child in root.winfo_children() if isinstance(child, tk.Toplevel))
        body = window.nametowidget("library")
        listing = body.nametowidget("records")
        export = body.nametowidget("stage_manifest")
        self.assertTrue(export.instate(["disabled"]))
        with patch("tkinter.messagebox.showinfo") as info, patch("tkinter.messagebox.showerror") as error:
            listing.selection_set(0)
            listing.event_generate("<<ListboxSelect>>")
            root.update()
            self.assertTrue(export.winfo_viewable())
            self.assertFalse(export.instate(["disabled"]))
            export.invoke()
            info.assert_called_once()
            self.assertIn(self.mod_id + ".json", info.call_args.args[1])
            self.assertIn("未安装或启用", info.call_args.args[1])
            self.assertEqual(len(self.exports()), 1)
            placed = self.exports()[0] / (self.mod_id + ".json")
            self.assertEqual(placed.read_bytes(), self.original)
            self.source.write_bytes(self.original + b" ")
            export.invoke()
            error.assert_called_once()
            self.assertEqual(len(self.exports()), 1)
            self.assertEqual(placed.read_bytes(), self.original)
