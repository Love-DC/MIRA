from hashlib import sha256
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import tkinter as tk
import time
import sys
import unittest
from unittest.mock import patch

import edit_authored_field as editor
from hosted_field_editor import open_hosted_field_editor
from run_authored_field import FIXTURE, read_board
from authored_play_args import read_play_args
from authored_board import read_board as read_local_board


class FieldEditorTest(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "requires Windows native Tk canvas")
    def test_hosted_canvas_uses_fixed_frozen_resource_and_owns_only_child_window(self):
        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.protocol("WM_DELETE_WINDOW", lambda: None)
        parent_close = root.protocol("WM_DELETE_WINDOW")
        work = Path(self.enterContext(TemporaryDirectory())).resolve()
        asset = work / "authored-field" / "field.txt"
        asset.parent.mkdir()
        initial = read_board(FIXTURE)
        asset.write_bytes(initial)
        with (patch.object(sys, "frozen", True, create=True),
              patch.object(sys, "_MEIPASS", str(work), create=True),
              patch.object(editor, "import_module", side_effect=AssertionError("no source runner")),
              patch.object(editor.subprocess, "Popen") as launch):
            tool = open_hosted_field_editor(root, admit_local_path=lambda path: self.fail("no user map"),
                                            play_verified_board=lambda *args: self.fail("no autoplay"))
            child = tool.winfo_toplevel()
            root.update()
            self.assertIsNot(child, root)
            self.assertEqual(tool.field.bytes(), initial)
            self.assertIsNone(tool.work_io)  # Standalone hosted callers are TXT-only by default.
            self.assertFalse(hasattr(tool, "save_work_button"))
            self.assertFalse(hasattr(tool, "play_work_button"))
            self.assertEqual(root.protocol("WM_DELETE_WINDOW"), parent_close)
            self.assertTrue(tool.field.paint(0, 0, "." if initial[0] == ord("#") else "#"))
            with patch.object(editor.messagebox, "askokcancel", side_effect=[False, True]) as ask:
                self.assertFalse(tool.confirm_close())
                self.assertTrue(root.winfo_exists())
                self.assertTrue(child.winfo_exists())
                self.assertTrue(tool.confirm_close())
                self.assertTrue(child.winfo_exists())
                self.assertEqual(ask.call_count, 2)
                self.assertEqual(ask.call_args.kwargs["default"], editor.messagebox.CANCEL)
            with patch.object(editor.messagebox, "askokcancel", return_value=True):
                tool._close_window()
            self.assertTrue(root.winfo_exists())
            self.assertFalse(child.winfo_exists())
            launch.assert_not_called()

    @unittest.skipUnless(os.name == "nt", "requires Windows native Tk canvas")
    def test_source_opens_one_field_work_and_saves_exact_derivative_without_touching_parent(self):
        import field_work

        root = tk.Tk()
        self.addCleanup(root.destroy)
        tool = editor.FieldEditor(root, work_io=field_work)
        root.update()
        folder = Path(self.enterContext(TemporaryDirectory()))
        a, b, c = (folder / (name + field_work.SUFFIX) for name in ("a", "b", "c"))
        out_txt = folder / "plain-copy.txt"
        created = field_work.create_work(FIXTURE, a, routes="external", fog="none")
        before = a.read_bytes()

        def open_into(shell, source):
            with patch.object(editor.filedialog, "askopenfilename", return_value=str(source)):
                shell.open_button.invoke()

        def save_as(button, target):
            with patch.object(editor.filedialog, "asksaveasfilename", return_value=str(target)):
                button.invoke()

        open_into(tool, a)
        self.assertEqual((tool.field.bytes(), tool.routes.get(), tool.fog.get()),
                         (created.board, "external", "none"))
        self.assertTrue(tool.save_work_button.winfo_viewable())
        self.assertFalse(tool._has_unsaved_work())
        tool.fog.set("shadow_fog")
        with patch.object(editor.messagebox, "askokcancel", return_value=False) as discard:
            self.assertFalse(tool.confirm_close())
            discard.assert_called_once()
        self.assertEqual(tool.field.bytes(), created.board)
        save_as(tool.save_button, out_txt)  # TXT remains geometry only and does not clean the project.
        self.assertEqual(out_txt.read_bytes(), created.board)
        self.assertTrue(tool._has_unsaved_work())

        first = next((x, y) for y, row in enumerate(tool.field.rows) for x, value in enumerate(row) if value == ".")
        for event in ("<ButtonPress-1>", "<ButtonRelease-1>"):
            tool.canvas.event_generate(event, x=first[0] * editor.CELL + 3, y=first[1] * editor.CELL + 3)
        root.update()
        altered = tool.field.bytes()
        self.assertNotEqual(altered, created.board)
        save_as(tool.save_work_button, a)
        self.assertIn("未覆盖", tool.status.get())
        self.assertEqual(a.read_bytes(), before)
        self.assertTrue(tool._has_unsaved_work())
        save_as(tool.save_work_button, b)
        self.assertTrue(b.exists())
        self.assertFalse(tool._has_unsaved_work())
        saved_b = b.read_bytes()
        second_root = tk.Toplevel(root)
        second = editor.FieldEditor(second_root, work_io=field_work)
        open_into(second, b)
        self.assertEqual((second.field.bytes(), second.routes.get(), second.fog.get()),
                         (altered, "external", "shadow_fog"))
        self.assertEqual(field_work.read_work(b).direct_parent_sha256, created.fingerprint)
        second.routes.set("grid_astar")
        b.write_bytes(before)
        save_as(second.save_work_button, c)
        self.assertFalse(c.exists())
        self.assertTrue(second._has_unsaved_work())
        self.assertEqual(second.field.bytes(), altered)
        self.assertEqual(a.read_bytes(), before)
        self.assertNotEqual(saved_b, b.read_bytes())  # only the explicit external replacement wrote B.

    @unittest.skipUnless(os.name == "nt", "requires Windows native Tk canvas")
    def test_source_plays_only_the_exact_saved_field_work_with_a_visible_parent(self):
        import field_work

        root = tk.Tk()
        self.addCleanup(root.destroy)
        tool = editor.FieldEditor(root, work_io=field_work)
        folder = Path(self.enterContext(TemporaryDirectory()))
        a, b = (folder / (name + field_work.SUFFIX) for name in ("a", "b"))
        original = field_work.create_work(FIXTURE, a, routes="external", fog="none")
        a_bytes = a.read_bytes()
        child = field_work.derive_work(a, b, routes="grid_astar", expected=original.fingerprint)
        b_bytes = b.read_bytes()
        self.assertTrue(tool.play_work_button.instate(["disabled"]))
        with patch.object(editor.filedialog, "askopenfilename", return_value=str(a)):
            tool.open_button.invoke()
        self.assertEqual(tool.work_parent_text.get(), "无直接父件（原始作品）")
        with patch.object(editor.filedialog, "askopenfilename", return_value=str(b)):
            tool.open_button.invoke()
        root.update()
        self.assertTrue(tool.play_work_button.winfo_viewable())
        copy = tool.copy_work_button
        self.assertTrue(copy.winfo_viewable())
        self.assertIs(root.winfo_containing(copy.winfo_rootx() + copy.winfo_width() // 2,
                                            copy.winfo_rooty() + copy.winfo_height() // 2), copy)
        copy.invoke()
        self.assertEqual(tool.clipboard_get(), child.fingerprint)
        self.assertNotEqual(tool.clipboard_get(), original.fingerprint)
        self.assertEqual(tool.work_parent_text.get(), f"直接父件 SHA-256：{original.fingerprint}")
        self.assertTrue(tool.play_work_button.instate(["!disabled"]))
        tool.fog.set("shadow_fog")
        self.assertTrue(tool.play_work_button.instate(["disabled"]))
        self.assertTrue(copy.instate(["disabled"]))
        with patch.object(tool, "clipboard_clear") as clear_clipboard:
            copy.invoke()
            clear_clipboard.assert_not_called()
        with patch.object(editor.filedialog, "askopenfilename") as prompt:
            tool.play_work_button.invoke()
            prompt.assert_not_called()
        tool.fog.set("none")
        self.assertTrue(tool.play_work_button.instate(["!disabled"]))
        with (patch.object(editor.filedialog, "askopenfilename", return_value="C:/Godot/Godot.exe") as choose,
              patch.object(editor.subprocess, "Popen") as process):
            process.return_value.poll.return_value = 0
            tool.play_work_button.invoke()
            self.assertEqual(process.call_args.args[0],
                             [sys.executable, str(editor.EXAMPLE / "field_work.py"), "play",
                              str(b), "--expect-sha256", child.fingerprint, "--godot", choose.return_value])
            self.assertFalse(process.call_args.kwargs["shell"])
            self.assertEqual(a.read_bytes(), a_bytes)
            self.assertEqual(b.read_bytes(), b_bytes)
            process.reset_mock()
            b.write_bytes(a_bytes)
            with patch.object(tool, "clipboard_clear") as clear_clipboard:
                copy.invoke()
                clear_clipboard.assert_not_called()
            self.assertIn("未复制摘要", tool.player_status.get())
            tool.play_work_button.invoke()
            process.assert_not_called()
            self.assertIn("未启动试玩", tool.player_status.get())
            self.assertEqual(a.read_bytes(), a_bytes)

    @unittest.skipUnless(os.name == "nt", "requires Windows native Tk canvas")
    def test_restore_baseline_discards_only_current_canvas_after_confirmation(self):
        root = tk.Tk()
        self.addCleanup(root.destroy)
        played = []
        tool = editor.FieldEditor(root, play_verified_board=lambda *args: played.append(args))
        root.update()
        tool.new_blank_button.invoke()
        original = tool.field.bytes()
        work = Path(self.enterContext(TemporaryDirectory()))
        saved = work / "map.txt"
        with patch.object(editor.filedialog, "asksaveasfilename", return_value=str(saved)):
            tool.save_button.invoke()
        # Edit through the actual canvas, then replace the file outside the editor.
        tool.canvas.event_generate("<ButtonPress-1>", x=5 * editor.CELL + 4, y=7 * editor.CELL + 4)
        tool.canvas.event_generate("<ButtonRelease-1>", x=5 * editor.CELL + 4, y=7 * editor.CELL + 4)
        root.update()
        draft = tool.field.bytes()
        self.assertNotEqual(draft, original)
        external = b"#" + original[1:]
        saved.write_bytes(external)
        with patch.object(editor.messagebox, "askokcancel", side_effect=[False, True]):
            tool.restore_button.invoke()
            self.assertEqual(tool.field.bytes(), draft)
            self.assertEqual(str(tool.undo_button.cget("state")), "normal")
            tool.restore_button.invoke()
        self.assertEqual(tool.field.bytes(), original)
        self.assertEqual(str(tool.undo_button.cget("state")), "disabled")
        self.assertEqual(str(tool.restore_button.cget("state")), "disabled")
        self.assertEqual(saved.read_bytes(), external)
        tool.play_button.invoke()
        self.assertEqual(played, [])
        self.assertIn("同一份已保存地图", tool.player_status.get())

    @unittest.skipUnless(os.name == "nt", "requires Windows native Tk canvas")
    def test_hosted_editor_plays_current_draft_without_writing_or_reopening_map(self):
        root = tk.Tk()
        self.addCleanup(root.destroy)
        received = []
        reads = []
        initial = read_board(FIXTURE)

        def read_saved(path):
            reads.append(path)
            return Path(path).read_bytes()

        tool = editor.FieldEditor(root, play_verified_board=lambda *args: received.append(args),
                                   board_reader=read_saved, initial_board=initial)
        root.update()
        target = Path(self.enterContext(TemporaryDirectory())) / "my-map.txt"
        tool.new_blank_button.invoke()
        tool.canvas.event_generate("<ButtonPress-1>", x=5 * editor.CELL + 4, y=7 * editor.CELL + 4)
        tool.canvas.event_generate("<ButtonRelease-1>", x=5 * editor.CELL + 4, y=7 * editor.CELL + 4)
        root.update()
        draft = tool.field.bytes()
        self.assertEqual(tool.field.rows[7][5], "#")
        self.assertEqual(str(tool.play_button.cget("state")), "normal")
        self.assertEqual(tool.play_button.cget("text"), "试玩草稿（不保存）")
        self.assertEqual(str(tool.copy_play_button.cget("state")), "disabled")
        tool.routes.set("external")
        tool.fog.set("none")
        self.assertEqual(received, [])
        tool.play_button.invoke()
        self.assertEqual(received, [(draft, "external", "none")])
        self.assertEqual(reads, [])
        self.assertIsNone(tool.saved)
        self.assertFalse(target.exists())

        with patch.object(editor.filedialog, "asksaveasfilename", return_value=str(target)):
            tool.save_button.invoke()
        self.assertEqual(tool.play_button.cget("text"), "试玩已保存地图…")
        self.assertEqual(target.read_bytes(), draft)
        tool.play_button.invoke()
        self.assertEqual(reads, [target])
        self.assertEqual(received[-1], (draft, "external", "none"))

        # An externally replaced saved document is never treated as a draft.
        target.write_bytes(b"#" + draft[1:])
        tool.play_button.invoke()
        self.assertEqual(len(received), 2)
        self.assertEqual(reads, [target, target])
        self.assertIn("同一份已保存地图", tool.player_status.get())

    def test_moves_a_spawn_and_prevents_two_scouts_on_one_tile(self):
        field = editor.FieldGrid(read_board(FIXTURE))
        self.assertTrue(field.paint(5, 4, "A"))
        rows = field.bytes().decode("ascii").splitlines()
        self.assertEqual(rows[4][4:6], ".A")
        with self.assertRaises(ValueError):
            field.paint(7, 10, "A")
        self.assertEqual(field.bytes().decode("ascii").splitlines(), rows)
        wall_x, wall_y = next((x, y) for y, row in enumerate(rows) for x, mark in enumerate(row) if mark == "#")
        with self.assertRaisesRegex(ValueError, "出生点不能放在墙上"):
            field.paint(wall_x, wall_y, "B")
        self.assertEqual(field.bytes().decode("ascii").splitlines(), rows)

    def test_four_way_connectivity_rejects_diagonal_and_recognizes_new_opening(self):
        rows = [list("A#."), list("#B."), list("...")]
        reachable, destination = editor.connected_field(rows)
        self.assertEqual(reachable, {(0, 0)})
        self.assertEqual(destination, (1, 1))
        rows[0][1] = "."
        reachable, destination = editor.connected_field(rows)
        self.assertIn(destination, reachable)
        self.assertNotIn((0, 1), reachable)

    def test_play_args_accept_only_three_fixed_fields_and_bundled_providers(self):
        digest = "0" * 64
        good = f"--expect-sha256 {digest} --routes external --fog none"
        self.assertEqual(read_play_args(good), (digest, "external", "none"))
        for supplied in (good + ' --path "C:/private/file"', "```" + good + "```",
                         "python run.py " + good, good.replace("external", "anything.py"),
                         good.replace("none", "https://example.test"), good.replace(digest, "A" * 64),
                         "x" * 161):
            with self.subTest(supplied=supplied), self.assertRaises(ValueError):
                read_play_args(supplied)

    @unittest.skipUnless(os.name == "nt", "requires Windows native Tk canvas")
    @patch.object(editor, "import_module", side_effect=AssertionError("host must not load the source runner"))
    def test_native_embedded_play_passes_only_verified_normalized_board_and_options(self, _load_runner):
        root = tk.Tk()
        self.addCleanup(root.destroy)
        calls = []
        folder = Path(self.enterContext(TemporaryDirectory()))
        received = folder / "map.txt"
        normalized = read_board(FIXTURE)

        def admit(path):
            self.assertEqual(path, received)
            return path

        tool = editor.FieldEditor(root, play_verified_board=lambda *values: calls.append(values),
                                  board_reader=lambda path: read_local_board(path, local_path=admit),
                                  initial_board=normalized)
        root.update()
        original = normalized.replace(b"\n", b"\r\n")
        received.write_bytes(original)
        with patch.object(editor.filedialog, "askopenfilename", return_value=str(received)):
            tool.open_board()
        tool.routes.set("external")
        tool.fog.set("none")
        with patch.object(editor.filedialog, "askopenfilename", side_effect=AssertionError("no exe picker")), \
             patch.object(editor.subprocess, "Popen") as launch:
            self.assertTrue(tool.play_button.winfo_viewable())
            tool.play_button.invoke()
            self.assertEqual(calls, [(normalized, "external", "none")])
            self.assertEqual(received.read_bytes(), original)
            self.assertEqual(tool.field.bytes(), normalized)
            changed = bytearray(original)
            changed[0] = ord("#") if changed[0] == ord(".") else ord(".")
            received.write_bytes(changed)
            tool.play_button.invoke()
            self.assertEqual(calls, [(normalized, "external", "none")])
            self.assertIn("同一份已保存地图", tool.player_status.get())
            launch.assert_not_called()

    @unittest.skipUnless(os.name == "nt", "requires Windows native Tk canvas")
    def test_native_history_shortcuts_stay_inside_the_map_editor(self):
        root = tk.Tk()
        self.addCleanup(root.destroy)
        child = tk.Toplevel(root)
        tool = editor.FieldEditor(child)
        tool.new_blank_button.invoke()
        original = tool.field.bytes()
        target = Path(self.enterContext(TemporaryDirectory())) / "saved-map.txt"
        with patch.object(editor.filedialog, "asksaveasfilename", return_value=str(target)):
            tool.save_button.invoke()
        root.update()
        tool.canvas.focus_force()
        root.update()
        for event, x in (("<ButtonPress-1>", 2), ("<B1-Motion>", 6), ("<ButtonRelease-1>", 6)):
            tool.canvas.event_generate(event, x=x * editor.CELL + 3, y=7 * editor.CELL + 3)
        painted = tool.field.bytes()
        self.assertNotEqual(painted, original)

        def shortcut(widget, keys):
            widget.focus_force()
            root.update()
            self.assertIs(widget.focus_get(), widget)
            widget.event_generate(keys)
            root.update()

        shortcut(tool.canvas, "<Control-KeyPress-z>")
        self.assertEqual(tool.field.bytes(), original)
        shortcut(tool.canvas, "<Control-KeyPress-y>")
        self.assertEqual(tool.field.bytes(), painted)
        shortcut(tool.canvas, "<Control-KeyPress-z>")
        shortcut(tool.canvas, "<Control-Shift-KeyPress-Z>")
        self.assertEqual(tool.field.bytes(), painted)

        field = tk.Entry(child)
        field.pack()
        seen = []
        field.bind("<Control-KeyPress-z>", lambda _event: seen.append(True))
        shortcut(field, "<Control-KeyPress-z>")
        self.assertEqual(seen, [True])
        outside = tk.Button(root)
        outside.pack()
        shortcut(outside, "<Control-KeyPress-z>")
        self.assertEqual(tool.field.bytes(), painted)
        self.assertEqual(target.read_bytes(), original)

    @unittest.skipUnless(os.name == "nt", "requires Windows native Tk canvas")
    def test_native_undo_groups_strokes_and_never_touches_saved_map(self):
        root = tk.Tk()
        self.addCleanup(root.destroy)
        tool = editor.FieldEditor(root)
        root.update()
        tool.new_blank_button.invoke()
        initial = tool.field.bytes()
        folder = Path(self.enterContext(TemporaryDirectory()))
        target = folder / "saved.txt"
        with patch.object(editor.filedialog, "asksaveasfilename", return_value=str(target)):
            tool.save_button.invoke()
        self.assertEqual(str(tool.undo_button.cget("state")), "disabled")

        def pointer(event, x, y):
            tool.canvas.event_generate(event, x=x * editor.CELL + 4, y=y * editor.CELL + 4)
            root.update()

        with patch.object(editor.subprocess, "Popen") as launcher:
            pointer("<ButtonPress-1>", 2, 7)
            pointer("<B1-Motion>", 6, 7)
            pointer("<B1-Motion>", 9, 7)
            pointer("<ButtonRelease-1>", 9, 7)
            painted = tool.field.bytes()
            self.assertEqual("".join(tool.field.rows[7][2:10]), "#" * 8)

            tool.tool.set(".")
            pointer("<ButtonPress-1>", 9, 7)
            pointer("<B1-Motion>", 5, 7)
            pointer("<B1-Motion>", 2, 7)
            pointer("<ButtonRelease-1>", 2, 7)
            self.assertEqual(tool.field.bytes(), initial)
            tool.tool.set("A")
            pointer("<ButtonPress-1>", 2, 8)
            pointer("<ButtonRelease-1>", 2, 8)
            self.assertEqual(tool.field.rows[8][2], "A")
            tool.undo_button.invoke()
            self.assertEqual(tool.field.bytes(), initial)
            tool.undo_button.invoke()
            self.assertEqual(tool.field.bytes(), painted)
            self.assertEqual(str(tool.play_button.cget("state")), "disabled")
            tool.undo_button.invoke()
            self.assertEqual(tool.field.bytes(), initial)
            self.assertEqual(str(tool.play_button.cget("state")), "normal")
            self.assertEqual(str(tool.undo_button.cget("state")), "disabled")
            self.assertEqual(target.read_bytes(), initial)
            self.assertEqual(str(tool.redo_button.cget("state")), "normal")
            tool.redo_button.invoke()
            self.assertEqual(tool.field.bytes(), painted)
            self.assertEqual(str(tool.play_button.cget("state")), "disabled")
            tool.redo_button.invoke()
            self.assertEqual(tool.field.bytes(), initial)
            self.assertEqual(str(tool.play_button.cget("state")), "normal")
            tool.redo_button.invoke()
            self.assertEqual(tool.field.rows[8][2], "A")
            self.assertEqual(str(tool.redo_button.cget("state")), "disabled")
            tool.undo_button.invoke()
            self.assertEqual(tool.field.bytes(), initial)
            self.assertEqual(str(tool.redo_button.cget("state")), "normal")
            # A genuine new stroke abandons the redo branch.
            pointer("<ButtonPress-1>", 3, 8)
            pointer("<ButtonRelease-1>", 3, 8)
            self.assertEqual(str(tool.redo_button.cget("state")), "disabled")
            tool.undo_button.invoke()
            self.assertEqual(tool.field.bytes(), initial)

            pointer("<ButtonPress-1>", 2, 8)
            pointer("<ButtonRelease-1>", 2, 8)
            with patch.object(editor.messagebox, "askokcancel", return_value=True), \
                 patch.object(editor.filedialog, "askopenfilename", return_value=str(target)):
                tool.open_board()
            self.assertEqual(str(tool.undo_button.cget("state")), "disabled")
            pointer("<ButtonPress-1>", 2, 8)
            pointer("<ButtonRelease-1>", 2, 8)
            with patch.object(editor.messagebox, "askokcancel", return_value=True):
                tool.new_blank_button.invoke()
            self.assertEqual(str(tool.undo_button.cget("state")), "disabled")
            self.assertEqual(list(folder.iterdir()), [target])
            self.assertEqual(target.read_bytes(), initial)
            launcher.assert_not_called()

    @unittest.skipUnless(os.name == "nt", "requires Windows native Tk canvas")
    def test_native_fast_stroke_bridges_skipped_samples_without_crossing_outside_canvas(self):
        root = tk.Tk()
        self.addCleanup(root.destroy)
        tool = editor.FieldEditor(root)
        root.update()

        def pointer(event, x, y):
            tool.canvas.event_generate(event, x=x * editor.CELL + 4, y=y * editor.CELL + 4)
            root.update()

        def row(y):
            return "".join(tool.field.rows[y])

        # Reproduce the previous one-sample callback in the actual Tk canvas.
        tool.new_blank_button.invoke()
        tool.canvas.bind("<B1-Motion>", lambda event: tool._paint(event) if tool.tool.get() in ("#", ".") else None)
        pointer("<ButtonPress-1>", 2, 7)
        pointer("<B1-Motion>", 9, 7)
        pointer("<ButtonRelease-1>", 9, 7)
        self.assertEqual(row(7)[2:10], "#......#")
        print("MIRA_FIELD_FAST_STROKE previous_sample_only=gap_confirmed", flush=True)

        with patch.object(editor.messagebox, "askokcancel", return_value=True):
            tool.new_blank_button.invoke()
        tool.canvas.bind("<B1-Motion>", tool._drag)
        pointer("<ButtonPress-1>", 2, 7)
        pointer("<B1-Motion>", 9, 7)
        pointer("<ButtonRelease-1>", 9, 7)
        self.assertEqual(row(7)[2:10], "#" * 8)
        tool.tool.set(".")
        pointer("<ButtonPress-1>", 9, 7)
        pointer("<B1-Motion>", 2, 7)
        pointer("<ButtonRelease-1>", 2, 7)
        self.assertEqual(row(7)[2:10], "." * 8)

        tool.tool.set("#")
        pointer("<ButtonPress-1>", 2, 4)
        pointer("<B1-Motion>", 9, 4)
        self.assertEqual(row(4)[2:10], "##A#####")
        pointer("<B1-Motion>", -2, 4)
        pointer("<B1-Motion>", 20, 4)
        self.assertEqual(row(4)[10:21], "." * 10 + "#")
        pointer("<Leave>", 32, 4)
        pointer("<B1-Motion>", 29, 4)
        pointer("<ButtonRelease-1>", 29, 4)
        self.assertEqual(row(4)[21:30], "...B....#")

        tool.tool.set("A")
        pointer("<ButtonPress-1>", 2, 8)
        pointer("<B1-Motion>", 9, 8)
        pointer("<ButtonRelease-1>", 9, 8)
        self.assertEqual(row(8)[2:10], "A.......")
        self.assertEqual(row(4)[24], "B")
        print("MIRA_FIELD_FAST_STROKE continuous=1 erase=1 scouts_safe=1 reentry_clear=1", flush=True)

    @unittest.skipUnless(os.name == "nt", "requires Windows native Tk canvas")
    def test_native_spawn_click_rejects_wall_until_author_clears_the_cell(self):
        root = tk.Tk()
        self.addCleanup(root.destroy)
        tool = editor.FieldEditor(root)
        root.update()
        tool.new_blank_button.invoke()

        def click(x, y):
            for event in ("<ButtonPress-1>", "<ButtonRelease-1>"):
                tool.canvas.event_generate(event, x=x * editor.CELL + 4, y=y * editor.CELL + 4)
            root.update()

        click(5, 7)
        self.assertEqual(tool.field.rows[7][5], "#")
        before = tool.field.bytes()
        undo = tuple(tool._undo)
        tool.tool.set("A")
        click(5, 7)
        self.assertEqual(tool.field.bytes(), before)
        self.assertEqual(tuple(tool._undo), undo)
        self.assertIn("请先用空地工具擦掉墙", tool.status.get())
        tool.tool.set(".")
        click(5, 7)
        tool.tool.set("A")
        click(5, 7)
        self.assertEqual(tool.field.rows[7][5], "A")
        self.assertEqual(tool.field.rows[4][4], ".")
        self.assertEqual(tool.field.bytes().count(b"B"), 1)
        tool.undo_button.invoke()
        self.assertEqual(tool.field.rows[7][5], ".")
        tool.undo_button.invoke()
        self.assertEqual(tool.field.bytes(), before)

    @unittest.skipUnless(os.name == "nt", "requires Windows native Tk canvas")
    def test_native_new_blank_board_cancels_then_preserves_original_and_moves_a_spawn(self):
        root = tk.Tk()
        self.addCleanup(root.destroy)
        tool = editor.FieldEditor(root)
        root.update()
        folder = Path(self.enterContext(TemporaryDirectory()))
        original = folder / "original.txt"
        old = read_board(FIXTURE)
        original.write_bytes(old)
        destination = folder / "new-blank.txt"
        with patch.object(editor.filedialog, "askopenfilename", return_value=str(original)):
            tool.open_board()
        self.assertIn(b"#", tool.field.bytes())
        tool.field.paint(5, 4, "A")
        edited = tool.field.bytes()
        self.assertNotEqual(edited, old)
        tool.routes.set("external")
        tool.fog.set("none")

        with patch.object(editor.messagebox, "askokcancel", side_effect=[False, True]) as confirm, \
             patch.object(editor.subprocess, "Popen") as launcher:
            self.assertTrue(tool.new_blank_button.winfo_viewable())
            tool.new_blank_button.invoke()
            self.assertEqual(tool.field.bytes(), edited)
            self.assertEqual(tool.saved, original)
            tool.new_blank_button.invoke()
            self.assertEqual(confirm.call_count, 2)
            blank = tool.field.bytes()
            self.assertNotIn(b"#", blank)
            self.assertEqual((blank.count(b"A"), blank.count(b"B")), (1, 1))
            self.assertIsNone(tool.saved)
            self.assertEqual((tool.routes.get(), tool.fog.get()), ("external", "none"))
            self.assertEqual(str(tool.play_button.cget("state")), "disabled")
            self.assertEqual(list(folder.iterdir()), [original])
            tool.tool.set("A")
            tool.canvas.event_generate("<ButtonPress-1>", x=5 * editor.CELL + 4, y=4 * editor.CELL + 4)
            root.update()
            rows = tool.field.bytes().decode("ascii").splitlines()
            self.assertEqual(rows[4][4:6], ".A")
            with patch.object(editor.filedialog, "asksaveasfilename", return_value=str(destination)):
                tool.save_button.invoke()
            self.assertEqual(read_board(destination), tool.field.bytes())
            self.assertEqual(original.read_bytes(), old)
            self.assertEqual(str(tool.play_button.cget("state")), "normal")
            launcher.assert_not_called()

    @unittest.skipUnless(os.name == "nt", "requires Windows native Tk canvas")
    def test_native_paste_sets_options_only_for_the_current_loaded_map(self):
        root = tk.Tk()
        self.addCleanup(root.destroy)
        tool = editor.FieldEditor(root)
        root.update()
        self.assertEqual(str(tool.paste_play_button.cget("state")), "disabled")
        folder = Path(self.enterContext(TemporaryDirectory()))
        received = folder / "received.txt"
        received.write_bytes(read_board(FIXTURE))
        with patch.object(editor.filedialog, "askopenfilename", return_value=str(received)):
            tool.open_board()
        original = received.read_bytes()
        digest = sha256(read_board(received)).hexdigest()
        self.assertTrue(tool.paste_play_button.winfo_viewable())

        def clipboard(digest, routes, fog):
            root.clipboard_clear()
            root.clipboard_append(f"--expect-sha256 {digest} --routes {routes} --fog {fog}")
            tool.paste_play_button.invoke()

        with patch.object(editor, "read_board", side_effect=AssertionError("paste should not open a file")), \
             patch.object(editor.subprocess, "Popen") as launch:
            clipboard("0" * 64, "external", "none")
            self.assertIn("不匹配", tool.player_status.get())
            self.assertEqual((tool.routes.get(), tool.fog.get()), ("grid_astar", "simple_fog"))
            clipboard(digest, "arbitrary.gd", "none")
            self.assertIn("不是受支持", tool.player_status.get())
            self.assertEqual((tool.routes.get(), tool.fog.get()), ("grid_astar", "simple_fog"))
            clipboard(digest, "external", "none")
            self.assertIn("已采用匹配", tool.player_status.get())
            self.assertEqual((tool.routes.get(), tool.fog.get()), ("external", "none"))
            launch.assert_not_called()
        self.assertEqual(received.read_bytes(), original)
        self.assertEqual(tool.field.bytes(), original)
        self.assertEqual(list(folder.iterdir()), [received])
        print("MIRA_AUTHORED_PASTE_PLAY matched=1 mismatch_unchanged=1 unsafe_refused=1 no_play=1", flush=True)

    @unittest.skipUnless(os.name == "nt", "requires Windows native Tk canvas")
    def test_native_connectivity_overlay_updates_and_does_not_edit_the_board(self):
        root = tk.Tk()
        self.addCleanup(root.destroy)
        tool = editor.FieldEditor(root)
        root.update()
        rows = [list("." * 15 + "#" + "." * 16) for _ in range(24)]
        rows[4][4], rows[4][24] = "A", "B"
        raw = ("\n".join("".join(row) for row in rows) + "\n").encode("ascii")
        tool.field = editor.FieldGrid(raw)
        tool._draw()
        self.assertTrue(tool.connectivity_button.winfo_viewable())
        tool.connectivity_button.invoke()
        self.assertIn("不连通", tool.connectivity_status.get())
        _, target, _ = tool._tiles[24, 4]
        self.assertEqual(tool.canvas.itemcget(target, "outline"), editor.ISOLATED_SPAWN_BORDER)
        self.assertEqual(tool.field.bytes(), raw)
        tool.tool.set(".")
        tool.canvas.event_generate("<ButtonPress-1>", x=15 * editor.CELL + 4, y=4 * editor.CELL + 4)
        root.update()
        self.assertIn("与 B 连通", tool.connectivity_status.get())
        self.assertEqual(tool.canvas.itemcget(target, "outline"), editor.REACHABLE_BORDER)
        repaired = tool.field.bytes()
        tool.connectivity_button.invoke()
        self.assertEqual(tool.connectivity_status.get(), "")
        self.assertEqual(tool.canvas.itemcget(target, "outline"), editor.CELL_BORDER)
        self.assertEqual(tool.field.bytes(), repaired)
        self.assertIsNone(tool.saved)
        print("MIRA_AUTHORED_CONNECTIVITY sealed=1 opened=1 overlay_only=1", flush=True)

    @unittest.skipUnless(os.name == "nt", "requires Windows native Tk canvas")
    def test_native_copy_shares_only_the_saved_map_digest_and_fixed_component_choices(self):
        root = tk.Tk()
        self.addCleanup(root.destroy)
        tool = editor.FieldEditor(root)
        root.update()
        self.assertTrue(tool.copy_play_button.winfo_viewable())
        self.assertEqual(str(tool.copy_play_button.cget("state")), "disabled")
        folder = Path(self.enterContext(TemporaryDirectory()))
        saved = folder / "private-name.txt"
        with patch.object(editor.filedialog, "asksaveasfilename", return_value=str(saved)):
            tool.save_button.invoke()
        digest = sha256(read_board(saved)).hexdigest()
        tool.copy_play_button.invoke()
        self.assertEqual(root.clipboard_get(),
                         f"--expect-sha256 {digest} --routes grid_astar --fog simple_fog")
        tool.routes.set("external")
        tool.fog.set("none")
        tool.copy_play_button.invoke()
        copied = root.clipboard_get()
        self.assertEqual(copied, f"--expect-sha256 {digest} --routes external --fog none")
        self.assertNotIn(saved.name, copied)
        changed = saved.read_bytes().replace(b".", b"#", 1)
        saved.write_bytes(changed)
        tool.copy_play_button.invoke()
        self.assertEqual(root.clipboard_get(), copied)
        self.assertIn("无法读取同一份", tool.player_status.get())
        with patch.object(editor.filedialog, "askopenfilename", return_value=str(folder / "Godot.exe")), \
             patch.object(editor.subprocess, "Popen") as launch:
            tool.play_button.invoke()
            launch.assert_not_called()
        self.assertEqual(saved.read_bytes(), changed)
        print("MIRA_AUTHORED_COPY_PLAY digest=1 choices=1 no_path=1 stale_refused=1", flush=True)

    @unittest.skipUnless(os.name == "nt", "requires Windows native Tk canvas")
    def test_actual_failed_player_exit_exposes_a_safe_retry(self):
        root = tk.Tk()
        self.addCleanup(root.destroy)
        tool = editor.FieldEditor(root)
        root.update()
        folder = Path(self.enterContext(TemporaryDirectory(prefix="mira-private-test-")))
        saved = folder / "private-map.txt"
        bad_executable = folder / "not-godot.exe"
        bad_executable.write_bytes(b"This is not an executable.")
        with patch.object(editor.filedialog, "asksaveasfilename", return_value=str(saved)):
            tool.save_button.invoke()
        original = saved.read_bytes()
        with patch.object(editor.filedialog, "askopenfilename", return_value=str(bad_executable)):
            tool.play_button.invoke()
        running = tool.player
        self.assertIsNotNone(running)
        self.addCleanup(self._stop_if_running, running)
        self.assertIn("正在等进程结果", tool.player_status.get())
        deadline = time.monotonic() + 10
        while tool._player_watch is not None and time.monotonic() < deadline:
            root.update()
            time.sleep(0.025)
        detail = tool.player_status.get()
        self.assertIn("退出码 1", detail)
        self.assertIn("重新选择", detail)
        self.assertNotIn(str(folder), detail)
        self.assertNotIn(saved.name, detail)
        self.assertNotIn(bad_executable.name, detail)
        self.assertEqual(running.returncode, 1)
        self.assertEqual(saved.read_bytes(), original)
        with patch.object(editor.filedialog, "askopenfilename", return_value="") as retry:
            tool.play_button.invoke()
            retry.assert_called_once()
        self.assertIs(tool.player, running)
        self.assertEqual(saved.read_bytes(), original)
        print("MIRA_AUTHORED_PLAYER_EXIT failed=1 retry_choice=1 path_hidden=1 unchanged=1", flush=True)

    @staticmethod
    def _stop_if_running(proc):
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5)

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
            self.assertEqual(argv[-7:], [str(saved), "--expect-sha256", sha256(exported).hexdigest(),
                                         "--routes", "external", "--fog", "none"])
            self.assertFalse(launch.call_args.kwargs["shell"])
        print("MIRA_AUTHORED_EDITOR painted=1 saved=1 no_overwrite=1 play_explicit=1")
