"""Native Windows witness: the source editor starts and closes real isolated Godot."""
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import time
import tkinter as tk
import unittest
from unittest.mock import patch

from edit_authored_field import CELL, FieldEditor
from run_authored_field import read_board


def player_windows():
    user = ctypes.WinDLL("user32", use_last_error=True)
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
    user.IsWindowVisible.argtypes = [wintypes.HWND]
    user.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    hits = {}

    @callback_type
    def visit(hwnd, _):
        title = ctypes.create_unicode_buffer(256)
        if user.IsWindowVisible(hwnd) and user.GetWindowTextW(hwnd, title, len(title)):
            if title.value.startswith("MIRA Assembly Field"):
                pid = wintypes.DWORD()
                user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                hits[hwnd] = pid.value
        return True

    user.EnumWindows(visit, 0)
    return hits


def is_child(window_pid, launcher_pid):
    result = subprocess.run(
        ["pwsh", "-NoProfile", "-NonInteractive", "-Command",
         "Get-CimInstance Win32_Process | Select-Object ProcessId,ParentProcessId | ConvertTo-Json -Compress"],
        check=True, capture_output=True, encoding="utf-8", timeout=10,
    )
    pids = {entry["ProcessId"]: entry["ParentProcessId"] for entry in json.loads(result.stdout)}
    seen = set()
    while window_pid and window_pid not in seen:
        if window_pid == launcher_pid:
            return True
        seen.add(window_pid)
        window_pid = pids.get(window_pid)
    return False


@unittest.skipUnless(os.name == "nt" and os.environ.get("MIRA_REAL_GODOT"), "requires exact Windows Godot")
class NativeEditorPlayerTest(unittest.TestCase):
    def test_paints_saves_and_explicitly_opens_real_isolated_player(self):
        sandbox = Path(self.enterContext(TemporaryDirectory()))
        scratch, profile = sandbox / "scratch", sandbox / "original-profile"
        scratch.mkdir()
        profile.mkdir()
        sentinel = profile / "checkpoint-keep"
        sentinel.write_bytes(b"unchanged")
        godot = Path(os.environ["MIRA_REAL_GODOT"])
        self.assertTrue(godot.is_file())
        root = tk.Tk()
        self.addCleanup(root.destroy)
        editor = FieldEditor(root)
        root.update()
        editor.canvas.event_generate("<ButtonPress-1>", x=CELL + 4, y=CELL + 4)
        root.update()
        saved = sandbox / "windows-paint.txt"
        with patch("edit_authored_field.filedialog.asksaveasfilename", return_value=str(saved)):
            editor.save_button.invoke()
        expected_board = read_board(saved)
        self.assertEqual(expected_board.splitlines()[1][1:2], b"#")
        self.assertIsNone(editor.player)
        self.assertEqual(list(scratch.iterdir()), [])
        old_windows = player_windows()
        editor.routes.set("external")
        editor.fog.set("none")
        with patch.dict(os.environ, {"TMPDIR": str(scratch), "TEMP": str(scratch), "TMP": str(scratch), "APPDATA": str(profile)}), \
             patch("edit_authored_field.filedialog.askopenfilename", return_value=str(godot)):
            editor.play_button.invoke()
        proc = editor.player
        self.assertIsNotNone(proc)
        self.addCleanup(self._stop_only_test_process, proc)

        deadline = time.monotonic() + 35
        hwnd = None
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                self.fail(f"Player launcher exited before its native window: {proc.returncode}")
            root.update()
            fresh = {window: pid for window, pid in player_windows().items() if window not in old_windows}
            for window, pid in fresh.items():
                if is_child(pid, proc.pid):
                    hwnd = window
                    break
            if hwnd is not None:
                break
            time.sleep(0.15)
        self.assertIsNotNone(hwnd, "No visible Assembly window belonging to this editor's Player process")
        sessions = list(scratch.glob("mira-authored-field-*"))
        self.assertEqual(len(sessions), 1)
        session = sessions[0]
        self.assertEqual((session / "project" / "authored-field.txt").read_bytes(), expected_board)
        selection = json.loads((session / "authored-selection.json").read_text(encoding="utf-8"))
        self.assertEqual((selection["terrain"], selection["routes"], selection["fog"]),
                         ("authored_field", "external", None))
        user = ctypes.WinDLL("user32", use_last_error=True)
        user.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        self.assertTrue(user.PostMessageW(hwnd, 0x0010, 0, 0))  # WM_CLOSE, only the owned Player
        self.assertEqual(proc.wait(timeout=10), 0)
        self.assertEqual(list(scratch.iterdir()), [])
        self.assertEqual(list(profile.iterdir()), [sentinel])
        self.assertEqual(sentinel.read_bytes(), b"unchanged")
        self.assertEqual(saved.read_bytes(), expected_board)
        print("MIRA_AUTHORED_EDITOR_NATIVE window=1 painted_input=1 providers=1 closed=1 isolated=1", flush=True)

    def test_authored_work_generations_play_exact_board_and_components_in_real_godot(self):
        from field_work import create_work, derive_work, play_work
        from run_authored_field import FIXTURE

        sandbox = Path(self.enterContext(TemporaryDirectory()))
        a, b, c = (sandbox / (name + ".mira-field.json") for name in ("a", "b", "c"))
        map_b = sandbox / "edited.txt"
        aw = create_work(FIXTURE, a, routes="external", fog="none")
        map_b.write_bytes(aw.board.replace(b".", b"#", 1))
        bw = derive_work(a, b, board=map_b, fog="shadow_fog", expected=aw.fingerprint)
        cw = derive_work(b, c, routes="grid_astar", expected=bw.fingerprint)
        self.assertEqual((bw.direct_parent_sha256, cw.direct_parent_sha256),
                         (aw.fingerprint, bw.fingerprint))
        engine = Path(os.environ["MIRA_REAL_GODOT"])
        for path, work in ((a, aw), (b, bw), (c, cw)):
            with self.subTest(work=path.name):
                self.assertEqual(play_work(path, engine, expected=work.fingerprint, verify_share=True), 0)
        self.assertEqual((a.read_bytes(), b.read_bytes(), c.read_bytes()),
                         (aw.payload(), bw.payload(), cw.payload()))
        print("MIRA_AUTHORED_FIELD_WORK generations=3 exact_play=3 direct_parents=2 unchanged=3", flush=True)

    @staticmethod
    def _stop_only_test_process(proc):
        if proc.poll() is None:
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                           capture_output=True, check=False, timeout=8)
