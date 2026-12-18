"""Test the real Composer export callback with simulated file picker and clipboard."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from experiments.assembly.tools import assembly_mod_profile as mods, composer_ui as composer


class ExportCallbacks:
    _export_mod = composer.Composer._export_mod
    _forget_mod_export = composer.Composer._forget_mod_export
    _copy_mod_export_path = composer.Composer._copy_mod_export_path
    _copy_mod_export_reference = composer.Composer._copy_mod_export_reference
    _mod_export_stamp = staticmethod(composer.Composer._mod_export_stamp)
    _mod_export_reference = staticmethod(composer.Composer._mod_export_reference)
    _mod_adapter = staticmethod(lambda: mods)

    def __init__(self):
        self.last_mod_export = None
        self.parent_value = composer.compose.new_selection()
        self.status = Mock()
        self.copy_mod_path_button = Mock()
        self.copy_mod_reference_button = Mock()
        self.clipboard_clear = Mock()
        self.clipboard_append = Mock()

    def _draft_selection(self):
        return {**self.parent_value, "fog": None}


class CreatorExportHandoffTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        nested = self.root / "share files" / "测试"
        nested.mkdir(parents=True)
        self.archive = nested / "fogless.zip"
        self.ui = ExportCallbacks()

    def export(self, chosen):
        with patch.object(composer, "ModExportIDDialog") as id_dialog, \
                patch.object(composer.simpledialog, "askinteger", return_value=1), \
                patch.object(composer.filedialog, "asksaveasfilename", return_value=chosen):
            id_dialog.return_value.result = "studio.fogless"
            self.ui._export_mod()

    def test_success_shows_copy_and_copies_only_on_request(self):
        self.ui._copy_mod_export_path()
        self.ui.clipboard_clear.assert_not_called()
        self.export(str(self.archive))
        self.assertTrue(self.archive.is_file())
        library = self.root / "recipient"
        library.mkdir(mode=0o700)
        self.assertEqual(mods.import_assembly_mod(self.archive, library).mod_id, "studio.fogless")
        self.ui.copy_mod_path_button.pack.assert_called_once()
        self.ui.clipboard_clear.assert_not_called()
        self.ui._copy_mod_export_path()
        self.ui.clipboard_clear.assert_called_once()
        self.ui.clipboard_append.assert_called_once_with(str(self.archive.absolute()))
        self.assertIn("请发送 ZIP 文件本身", self.ui.status.set.call_args.args[0])

    def test_success_copies_only_the_exact_exported_manifest_reference(self):
        self.ui._copy_mod_export_reference()
        self.ui.clipboard_clear.assert_not_called()
        self.export(str(self.archive))
        record = mods.verify_package(self.archive)
        self.ui.copy_mod_reference_button.pack.assert_called_once()
        self.ui.clipboard_clear.assert_not_called()
        self.ui._copy_mod_export_reference()
        self.ui.clipboard_clear.assert_called_once()
        self.ui.clipboard_append.assert_called_once_with(
            f"id=studio.fogless\nversion=1\nsha256={record['sha256']}")

    def test_cancelled_or_refused_next_export_cannot_copy_old_path(self):
        for refuse in ("", str(self.archive)):
            with self.subTest(refuse=bool(refuse)):
                self.archive.unlink(missing_ok=True)
                self.export(str(self.archive))
                before = self.archive.read_bytes()
                self.export(refuse)
                self.assertIsNone(self.ui.last_mod_export)
                self.assertEqual(self.archive.read_bytes(), before)
                self.ui._copy_mod_export_path()
                self.ui.clipboard_clear.assert_not_called()

    def test_moved_or_replaced_export_never_copies_stale_path(self):
        for replace in (False, True):
            with self.subTest(replace=replace):
                self.archive.unlink(missing_ok=True)
                self.export(str(self.archive))
                self.archive.rename(self.archive.with_name("moved.zip").with_suffix(f".{replace}.zip"))
                if replace:
                    self.archive.write_bytes(b"not the ZIP that was exported")
                self.ui._copy_mod_export_path()
                self.assertIsNone(self.ui.last_mod_export)
                self.ui.clipboard_clear.assert_not_called()
                self.assertIn("未复制", self.ui.status.set.call_args.args[0])
