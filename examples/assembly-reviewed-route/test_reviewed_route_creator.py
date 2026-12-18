"""Click the source Creator sample action on Windows and witness its actual owned Player."""
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import tkinter as tk
import unittest
from unittest.mock import patch

from run_reviewed_route import ASSEMBLY, EXAMPLE_ID, HERE

sys.path.insert(0, str(HERE.parent / "assembly-authored-field"))
from test_field_editor_actual_player import is_child, player_windows
sys.path.pop(0)
sys.path.insert(0, str(ASSEMBLY / "tools"))
import composer_ui
sys.path.pop(0)


@unittest.skipUnless(os.name == "nt" and os.environ.get("MIRA_REAL_GODOT"), "requires exact Windows Godot")
class SourceCreatorReviewedRouteTest(unittest.TestCase):
    def test_source_button_click_opens_fixed_owned_sample_without_changing_draft(self):
        work = Path(self.enterContext(TemporaryDirectory()))
        scratch, profile = work / "scratch", work / "profile"
        scratch.mkdir()
        profile.mkdir()
        sentinel = profile / "checkpoint.keep"
        sentinel.write_bytes(b"existing checkpoint stand-in")
        parent_path = work / "parent.json"
        parent_bytes = (ASSEMBLY / "composition.json").read_bytes()
        parent_path.write_bytes(parent_bytes)
        root = tk.Tk()
        self.addCleanup(root.destroy)
        godot = Path(os.environ["MIRA_REAL_GODOT"])
        creator = composer_ui.Composer(root, parent=parent_path, godot=godot)
        root.geometry("+120+100")
        root.attributes("-topmost", True)
        root.update()

        self.assertTrue(creator.reviewed_sample_button.winfo_viewable())
        self.assertIsNone(composer_ui._reviewed_source_runner(None, None))
        self.assertIsNone(composer_ui._reviewed_source_runner(godot, scratch))
        with patch.object(composer_ui.sys, "frozen", True, create=True):
            self.assertIsNone(composer_ui._reviewed_source_runner(godot, None))
        creator.scout_names = ("Unsaved draft scout", "")
        draft = creator._draft_state()
        self.assertNotEqual(draft, creator._clean_draft)
        with patch.object(composer_ui.messagebox, "askokcancel", return_value=False) as cancel:
            creator._request_close()
            cancel.assert_called_once()
        self.assertEqual(creator._draft_state(), draft)
        self.assertIsNone(creator.preview_process)
        self.assertEqual(list(scratch.iterdir()), [])

        before_windows = player_windows()
        with patch.dict(os.environ, {"TMPDIR": str(scratch), "TEMP": str(scratch),
                                     "TMP": str(scratch), "APPDATA": str(profile)}):
            self._native_click(creator.reviewed_sample_button)
            deadline = time.monotonic() + 5
            while creator.preview_process is None and time.monotonic() < deadline:
                root.update()
                time.sleep(0.025)
        proc = creator.preview_process
        self.assertIsNotNone(proc, "Native mouse click did not invoke reviewed sample button")
        self.addCleanup(self._stop_own_tree, proc)
        deadline = time.monotonic() + 35
        window = None
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                self.fail(f"Sample exited before its native window: {proc.returncode}")
            for hwnd, pid in player_windows().items():
                if hwnd not in before_windows and is_child(pid, proc.pid):
                    window = hwnd
                    break
            if window is not None:
                break
            root.update()
            time.sleep(0.15)
        self.assertIsNotNone(window, "No visible native Player owned by the source Creator launch")
        staged = list(scratch.glob("mira-reviewed-route-*"))
        self.assertEqual(len(staged), 1)
        selection = json.loads((staged[0] / "reviewed-composition.json").read_bytes())
        self.assertEqual(selection, {**json.loads(parent_bytes), "routes": EXAMPLE_ID})

        user = ctypes.WinDLL("user32", use_last_error=True)
        user.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        self.assertTrue(user.PostMessageW(window, 0x0010, 0, 0))
        self.assertEqual(proc.wait(timeout=10), 0)
        self.assertEqual(creator._draft_state(), draft)
        self.assertEqual(parent_path.read_bytes(), parent_bytes)
        self.assertEqual(sentinel.read_bytes(), b"existing checkpoint stand-in")
        self.assertEqual(list(profile.iterdir()), [sentinel])
        self.assertEqual(list(scratch.iterdir()), [])
        print("MIRA_REVIEWED_CREATOR source_click=1 window=1 cancel_kept=1 closed=1 isolated=1", flush=True)

    @staticmethod
    def _native_click(button):
        user = ctypes.WinDLL("user32", use_last_error=True)
        user.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
        self_x = button.winfo_rootx() + button.winfo_width() // 2
        self_y = button.winfo_rooty() + button.winfo_height() // 2
        if not user.SetCursorPos(self_x, self_y):
            raise OSError("Could not point to the visible source Creator button.")
        user.mouse_event(0x0002, 0, 0, 0, 0)
        user.mouse_event(0x0004, 0, 0, 0, 0)

    @staticmethod
    def _stop_own_tree(proc):
        if proc.poll() is None:
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                           capture_output=True, check=False, timeout=8)
