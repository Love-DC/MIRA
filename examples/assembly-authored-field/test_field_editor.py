import os
from pathlib import Path
from tempfile import TemporaryDirectory
import tkinter as tk
import unittest
from unittest.mock import patch

import edit_authored_field as editor
from run_authored_field import FIXTURE, read_board


class FieldEditorTest(unittest.TestCase):
    def test_moves_a_spawn_and_prevents_two_scouts_on_one_tile(self):
        field = editor.FieldGrid(read_board(FIXTURE))
        self.assertTrue(field.paint(5, 4, "A"))
        rows = field.bytes().decode("ascii").splitlines()
        self.assertEqual(rows[4][4:6], ".A")
        with self.assertRaises(ValueError):
            field.paint(7, 10, "A")
        self.assertEqual(field.bytes().decode("ascii").splitlines(), rows)

    @unittest.skipUnless(os.name == "nt", "requires Windows native Tk canvas")
    def test_native_paint_and_save_real_map_before_explicit_play(self):
        root = tk.Tk()
        self.addCleanup(root.destroy)
        tool = editor.FieldEditor(root)
        root.update()
        self.assertTrue(tool.canvas.winfo_viewable())
        self.assertEqual(str(tool.play_button.cget("state")), "disabled")
        tool.canvas.event_generate("<ButtonPress-1>", x=editor.CELL + 4, y=editor.CELL + 4)
        root.update()
        self.assertEqual(tool.field.rows[1][1], "#")
        self.assertIsNone(tool.saved)
        folder = Path(self.enterContext(TemporaryDirectory()))
        saved = folder / "new-author-map.txt"
        with patch.object(editor.filedialog, "asksaveasfilename", return_value=str(saved)), \
             patch.object(editor.subprocess, "Popen") as launch:
            tool.save_button.invoke()
            launch.assert_not_called()
            exported = read_board(saved)
            self.assertEqual(exported.decode("ascii").splitlines()[1][1], "#")
            self.assertEqual(str(tool.play_button.cget("state")), "normal")
            tool.save_button.invoke()
            self.assertIn("未覆盖", tool.status.get())
            self.assertEqual(saved.read_bytes(), exported)
            tool.routes.set("external")
            tool.fog.set("none")
            with patch.object(editor.filedialog, "askopenfilename", return_value=str(folder / "Godot.exe")):
                tool.play_button.invoke()
            launch.assert_called_once()
            argv = launch.call_args.args[0]
            self.assertEqual(argv[-5:], [str(saved), "--routes", "external", "--fog", "none"])
            self.assertFalse(launch.call_args.kwargs["shell"])
        print("MIRA_AUTHORED_EDITOR painted=1 saved=1 no_overwrite=1 play_explicit=1")
