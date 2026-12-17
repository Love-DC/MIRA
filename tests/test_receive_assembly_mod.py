import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from zipfile import ZIP_STORED, ZipFile

from experiments.assembly.tools import assembly_mod_profile as adapter, composer_ui, compose_demo
from tools import mod_creator


class ReceiveAssemblyModTests(unittest.TestCase):
    def test_explicit_composer_import_returns_exact_pin_without_editing_draft(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            library = root / "private"
            library.mkdir(mode=0o700)
            package = self.make_zip(root, "routes", {"routes": "external", "fog": None})
            before = package.read_bytes()
            composer = SimpleNamespace(mod_library=library, _mod_adapter=lambda: adapter,
                                       status=Mock(), _draft_selection=Mock())
            with patch.object(composer_ui.filedialog, "askopenfilename",
                              side_effect=["", str(package)]) as pick:
                composer_ui.Composer._import_local_mod(composer)
                self.assertFalse(list(library.iterdir()))
                composer_ui.Composer._import_local_mod(composer)
            self.assertEqual(pick.call_count, 2)
            composer._draft_selection.assert_not_called()
            exact, = adapter.imported_choices(library)
            self.assertIn(exact.sha256[:12], composer.status.set.call_args.args[0])
            self.assertIn("未修改草稿", composer.status.set.call_args.args[0])
            draft = compose_demo.derive_child(compose_demo.new_selection(), terrain="canal_crossings",
                                               relay_site="split_relay")
            self.assertEqual(adapter.apply_imported_choice(library, mod_id=exact.mod_id, version=exact.version,
                sha256=exact.sha256, draft=draft), {**draft, "routes": "external", "fog": None})
            self.assertEqual(package.read_bytes(), before)
            self.assertEqual([p.name for p in library.iterdir()], [exact.sha256 + ".json"])

    def test_wrong_content_and_unselected_library_do_not_publish(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            library = root / "private"
            library.mkdir(mode=0o700)
            unknown = self.make_zip(root, "bad", {"routes": "../path_grid.gd"})
            unrelated = self.make_zip(root, "unrelated", None)
            script = root / "script.zip"
            with ZipFile(script, "w", ZIP_STORED) as archive:
                archive.writestr("arbitrary.gd", "invalid fixture")
            work = root / "friend.mira-assembly.zip"
            work.write_bytes(unknown.read_bytes())
            composer = SimpleNamespace(mod_library=None, _mod_adapter=lambda: adapter, status=Mock())
            with patch.object(composer_ui.filedialog, "askopenfilename") as picker:
                composer_ui.Composer._import_local_mod(composer)
                picker.assert_not_called()
            for package in (unknown, unrelated, script, work):
                with self.subTest(package=package.name), self.assertRaises(ValueError):
                    adapter.import_assembly_mod(package, library)
                self.assertEqual(list(library.iterdir()), [])

    @staticmethod
    def make_zip(root, filename, content):
        manifest = root / (filename + ".json")
        data = {"schema": 1, "id": "studio." + filename, "version": 1, "default_enabled": False,
                "provider": "content"}
        if content is not None:
            data["assembly_selection"] = content
        manifest.write_text(json.dumps(data), encoding="utf-8")
        payload, descriptor = mod_creator.validate(manifest)
        result = root / (filename + ".zip")
        result.write_bytes(mod_creator.archive(payload, descriptor))
        return result
