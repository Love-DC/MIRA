"""Test the real bundled composition logic and Tk widgets (with a display)."""

import json
import os
from pathlib import Path
import shutil
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch

from composer_ui import Composer, DEFAULT_PARENT, NO_FOG, inspect, save_selection


class ComposerTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name)
        self.parent = folder / "parent.json"
        shutil.copyfile(DEFAULT_PARENT, self.parent)
        self.original = self.parent.read_bytes()
        self.child = folder / "my version.json"

    def test_backend_shares_cli_validation_and_refuses_overwriting(self):
        value, routes, fog = inspect(self.parent)
        self.assertEqual(value, json.loads(self.original))
        self.assertEqual(routes, ("external", "grid_astar"))
        self.assertEqual(fog, ("shadow_fog", "simple_fog", NO_FOG))
        error = save_selection(self.parent, self.child, "simple_fog", NO_FOG)
        self.assertIn("expected routes.cardinal contract 1", error)
        self.assertFalse(self.child.exists())
        self.assertIsNone(save_selection(self.parent, self.child, "external", NO_FOG))
        after = self.child.read_bytes()
        self.assertEqual(json.loads(after), {**value, "routes": "external", "fog": None})
        self.assertIn("output already exists", save_selection(self.parent, self.child, "grid_astar", "simple_fog"))
        self.assertEqual(self.child.read_bytes(), after)
        self.assertEqual(self.parent.read_bytes(), self.original)

    def make_window(self):
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            if os.environ.get("MIRA_REQUIRE_COMPOSER_DISPLAY") == "1":
                raise
            self.skipTest(f"Tk display unavailable: {exc}")
        self.addCleanup(root.destroy)
        ui = Composer(root, self.parent)
        root.update()
        self.assertTrue(ui.winfo_viewable())
        return root, ui

    def test_real_window_changes_two_choices_and_writes_separate_child(self):
        root, ui = self.make_window()
        self.assertIn("地图 chunk_map", ui.preview.get())
        self.assertIn("grid_astar", ui.preview.get())
        for control, selection in ((ui.routes, "external"), (ui.fog, NO_FOG)):
            control.current(list(control["values"]).index(selection))
            control.event_generate("<<ComboboxSelected>>")
            root.update()
        self.assertIn("寻路 external、迷雾 关闭迷雾", ui.preview.get())
        with patch("tkinter.filedialog.asksaveasfilename", return_value=str(self.child)):
            ui.save_button.invoke()
        self.assertEqual(json.loads(self.child.read_bytes()),
                         {**json.loads(self.original), "routes": "external", "fog": None})
        self.assertIn("新组合已保存", ui.status.get())
        original_child = self.child.read_bytes()
        for conflict, contents in ((self.child, original_child), (self.parent, self.original)):
            with patch("tkinter.filedialog.asksaveasfilename", return_value=str(conflict)):
                ui.save_button.invoke()
            self.assertIn("未保存：output already exists", ui.status.get())
            self.assertEqual(conflict.read_bytes(), contents)

    def test_changed_parent_requires_new_preview(self):
        _root, ui = self.make_window()
        modified = {**json.loads(self.original), "fog": None}
        self.parent.write_text(json.dumps(modified), encoding="utf-8")
        with patch("tkinter.filedialog.asksaveasfilename", return_value=str(self.child)):
            ui.save_button.invoke()
        self.assertIn("父组合已变化", ui.status.get())
        self.assertFalse(self.child.exists())
