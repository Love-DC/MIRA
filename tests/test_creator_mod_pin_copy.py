"""Read-only handoff of the selected local MOD identity."""
from types import SimpleNamespace
import tkinter as tk
import unittest
from unittest.mock import Mock

from experiments.assembly.tools.composer_ui import LocalModDialog


class CreatorModPinCopyTests(unittest.TestCase):
    def make_dialog(self, index):
        # Exercise the real callback without requiring a graphical display or
        # writing the runner's clipboard.
        choices = [SimpleNamespace(mod_id="studio.fog", version=1, sha256=digest)
                   for digest in ("a" * 64, "b" * 64)]
        return SimpleNamespace(
            choices=choices,
            _visible_choices=choices,
            selector=SimpleNamespace(current=lambda: index),
            copy_status=Mock(),
            clipboard_clear=Mock(),
            clipboard_append=Mock(),
            result=None,
        )

    def test_copy_distinguishes_two_pins_at_the_same_version_without_applying(self):
        dialog = self.make_dialog(1)
        # A focused button's Return must not bubble to the dialog's Apply.
        self.assertEqual(LocalModDialog.copy_version_reference(dialog, object()), "break")
        dialog.clipboard_clear.assert_called_once_with()
        dialog.clipboard_append.assert_called_once_with(
            "id=studio.fog\nversion=1\nsha256=" + "b" * 64)
        self.assertIsNone(dialog.result)
        self.assertIn("完整 SHA-256", dialog.copy_status.set.call_args.args[0])

    def test_copy_uses_filtered_row_not_the_original_list_index(self):
        dialog = self.make_dialog(0)
        dialog._visible_choices = [dialog.choices[1]]
        self.assertEqual(LocalModDialog.copy_version_reference(dialog, object()), "break")
        dialog.clipboard_clear.assert_called_once_with()
        dialog.clipboard_append.assert_called_once_with(
            "id=studio.fog\nversion=1\nsha256=" + "b" * 64)
        self.assertIsNone(dialog.result)

    def test_missing_selection_leaves_the_clipboard_untouched(self):
        dialog = self.make_dialog(-1)
        LocalModDialog.copy_version_reference(dialog)
        dialog.clipboard_clear.assert_not_called()
        dialog.clipboard_append.assert_not_called()
        self.assertIsNone(dialog.result)

    def test_clipboard_error_does_not_claim_success_or_apply(self):
        dialog = self.make_dialog(0)
        dialog.clipboard_clear.side_effect = tk.TclError("clipboard unavailable")
        LocalModDialog.copy_version_reference(dialog)
        dialog.clipboard_append.assert_not_called()
        self.assertIn("找不到可用", dialog.copy_status.set.call_args.args[0])
        self.assertIsNone(dialog.result)
