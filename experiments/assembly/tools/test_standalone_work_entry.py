"""Verify the actual local Windows Tk startup path, without opening Player."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import tkinter as tk
import unittest
from unittest.mock import patch

import compose_demo
import composer_ui
import share_assembly
import standalone_composer


@unittest.skipUnless(os.name == "nt", "requires Windows native Tk startup")
class StandaloneWorkEntryTest(unittest.TestCase):
    def test_startup_opens_exact_work_without_a_picker_or_player(self):
        root = tk.Tk()
        self.addCleanup(root.destroy)
        folder = Path(self.enterContext(TemporaryDirectory()))
        source = folder / "received selection.json"
        selection = {**compose_demo.new_selection(), "routes": "external", "fog": None}
        source.write_text(json.dumps(selection), encoding="utf-8")
        work = share_assembly.pack(source, folder / ("朋友的作品 & remix" + share_assembly.SUFFIX))
        before = work.read_bytes()
        player_bundle = folder / "pair"
        player_bundle.mkdir()

        def check():
            root.update()
            self.assertTrue(root.winfo_viewable())
            ui = next(widget for widget in root.winfo_children() if isinstance(widget, composer_ui.Composer))
            self.assertEqual(ui.active_package, work)
            self.assertEqual(ui.saved_preview[1], selection)
            self.assertTrue(ui.play_button.instate(["!disabled"]))
            self.assertIsNone(ui.preview_process)
            self.assertIn("共享作品已打开", ui.status.get())

        with patch.object(standalone_composer, "PAIRED_ROOT", player_bundle), \
             patch.object(tk, "Tk", return_value=root), patch.object(root, "mainloop", side_effect=check), \
             patch.object(composer_ui.filedialog, "askopenfilename") as picker, \
             patch.object(composer_ui.subprocess, "Popen") as launch:
            standalone_composer.main([str(work)])
        picker.assert_not_called()
        launch.assert_not_called()
        self.assertEqual(work.read_bytes(), before)
        print("MIRA_DIRECT_WORK_INTAKE opened=1 paired_player_launched=0 source_unchanged=1")

    def test_startup_rejects_ordinary_zip_without_reading_it(self):
        root = tk.Tk()
        self.addCleanup(root.destroy)
        folder = Path(self.enterContext(TemporaryDirectory()))
        not_a_work = folder / "ordinary.zip"
        not_a_work.write_bytes(b"not an Assembly work")
        def check():
            root.update()
            ui = next(widget for widget in root.winfo_children() if isinstance(widget, composer_ui.Composer))
            self.assertIsNone(ui.import_origin)
            self.assertIn("不是普通 MOD ZIP", ui.status.get())

        with patch.object(tk, "Tk", return_value=root), patch.object(root, "mainloop", side_effect=check), \
             patch.object(share_assembly, "open_work") as parse, \
             patch.object(composer_ui.subprocess, "Popen") as launch:
            standalone_composer.main([str(not_a_work)])
        parse.assert_not_called()
        launch.assert_not_called()


    def test_corrupt_work_does_not_open_or_replace_the_clean_startup_draft(self):
        root = tk.Tk()
        self.addCleanup(root.destroy)
        folder = Path(self.enterContext(TemporaryDirectory()))
        corrupt = folder / ("damaged" + share_assembly.SUFFIX)
        damaged = b"invalid canonical work archive"
        corrupt.write_bytes(damaged)

        def check():
            root.update()
            ui = next(widget for widget in root.winfo_children() if isinstance(widget, composer_ui.Composer))
            self.assertIsNone(ui.import_origin)
            self.assertIsNone(ui.active_package)
            self.assertIsNone(ui.saved_preview)
            self.assertEqual(ui._imports, {})
            self.assertEqual(ui.parent_value, compose_demo.new_selection())
            self.assertIn("未打开作品包", ui.status.get())

        with patch.object(tk, "Tk", return_value=root), patch.object(root, "mainloop", side_effect=check), \
             patch.object(composer_ui.subprocess, "Popen") as launch:
            standalone_composer.main([str(corrupt)])
        launch.assert_not_called()
        self.assertEqual(corrupt.read_bytes(), damaged)

    def test_extra_paths_or_unknown_flags_are_rejected_before_creating_a_window(self):
        for argv in (["first.mira-assembly.zip", "second.mira-assembly.zip"], ["--run-command", "anything"]):
            with self.subTest(argv=argv), patch.object(tk, "Tk") as window:
                with self.assertRaises(SystemExit) as caught:
                    standalone_composer.main(argv)
                self.assertEqual(caught.exception.code, 2)
                window.assert_not_called()
