"""Witness explicit local map selection and the actual source Creator -> Windows Player."""
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time
import tkinter as tk
import unittest
from unittest.mock import patch

from run_authored_field import ASSEMBLY, FIXTURE
from test_field_editor_actual_player import is_child, player_windows

sys.path.insert(0, str(FIXTURE.parents[1] / "assembly-reviewed-route"))
import test_reviewed_route_creator as native
sys.path.pop(0)
import composer_ui


@unittest.skipUnless(os.name == "nt" and os.environ.get("MIRA_REAL_GODOT"), "requires exact Windows Godot")
class AuthoredMapCreatorWindowsTest(unittest.TestCase):
    def test_click_cancel_and_invalid_refuse_then_play_the_exact_valid_local_map(self):
        work = Path(self.enterContext(TemporaryDirectory()))
        scratch = work / "scratch"
        scratch.mkdir()
        profile = work / "prior-profile"
        save_root = profile / "Godot" / "app_userdata" / "MIRA Assembly Field" / "mira-assembly"
        save_root.mkdir(parents=True)
        checkpoint = save_root / "selection-v1-12345.json"
        save_bytes = b'{"schema":1,"positions":[[3,4],[5,6]]}'
        checkpoint.write_bytes(save_bytes)
        invalid = work / "invalid.txt"
        invalid.write_text("This is not the map format.", encoding="ascii")
        parent = work / "previous-composition.json"
        parent_bytes = (ASSEMBLY / "composition.json").read_bytes()
        parent.write_bytes(parent_bytes)

        rows = [list(row) for row in FIXTURE.read_text(encoding="ascii").splitlines()]
        rows[8][12], rows[6][12] = "#", "."
        rows[10][7], rows[10][21] = ".", "B"
        board = ("\n".join("".join(row) for row in rows) + "\n").encode("ascii")
        self.assertNotEqual(board, FIXTURE.read_bytes())
        requested = work / "my-private-map.txt"
        requested.write_bytes(board.replace(b"\n", b"\r\n"))

        root = tk.Tk()
        self.addCleanup(root.destroy)
        engine = Path(os.environ["MIRA_REAL_GODOT"])
        creator = composer_ui.Composer(root, parent=parent, godot=engine)
        root.geometry("+110+110")
        root.attributes("-topmost", True)
        root.update()
        self.assertTrue(creator.authored_map_button.winfo_viewable())
        self.assertIsNone(composer_ui._authored_source_runner(None, None))
        self.assertIsNone(composer_ui._authored_source_runner(engine, work))
        with patch.object(composer_ui.sys, "frozen", True, create=True):
            self.assertIsNone(composer_ui._authored_source_runner(engine, None))
        creator.routes.set("external")
        creator.fog.set(composer_ui.NO_FOG)
        draft = creator._draft_state()
        self.assertNotEqual(draft, creator._clean_draft)
        self.assertIsNone(creator.saved_preview)

        with patch.dict(os.environ, {"TMPDIR": str(scratch), "TMP": str(scratch), "TEMP": str(scratch),
                                     "APPDATA": str(profile)}):
            self._pick(creator, root, "")
            self.assertIsNone(creator.preview_process)
            self._pick(creator, root, str(invalid))
            self.assertIn("未试玩", creator.status.get())
            self.assertIsNone(creator.preview_process)
            self.assertEqual(list(scratch.iterdir()), [])
            self.assertEqual(creator._draft_state(), draft)
            before = player_windows()
            self._pick(creator, root, str(requested))

        proc = creator.preview_process
        self.assertIsNotNone(proc)
        from hashlib import sha256
        from authored_play_args import read_play_args
        creator.copy_authored_args_button.invoke()
        self.assertEqual(read_play_args(root.clipboard_get()), (sha256(board).hexdigest(), "external", "none"))
        self.assertNotIn(str(requested), root.clipboard_get())
        self.addCleanup(native.SourceCreatorReviewedRouteTest._stop_own_tree, proc)
        deadline = time.monotonic() + 35
        hwnd = None
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                self.fail(f"Authored map preview returned {proc.returncode} before its native window")
            for candidate, pid in player_windows().items():
                if candidate not in before and is_child(pid, proc.pid):
                    hwnd = candidate
                    break
            if hwnd is not None:
                break
            root.update()
            time.sleep(0.15)
        self.assertIsNotNone(hwnd, "No owned native Player window for the selected authored map")
        staging = list(scratch.glob("mira-authored-field-*"))
        self.assertEqual(len(staging), 1)
        staged = staging[0]
        self.assertEqual((staged / "project" / "authored-field.txt").read_bytes(), board)
        composition = json.loads((staged / "authored-selection.json").read_bytes())
        self.assertEqual((composition["terrain"], composition["routes"], composition["fog"]),
                         ("authored_field", "external", None))
        user = ctypes.WinDLL("user32", use_last_error=True)
        user.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        self.assertTrue(user.PostMessageW(hwnd, 0x0010, 0, 0))
        self.assertEqual(proc.wait(timeout=10), 0)
        self.assertEqual(list(scratch.iterdir()), [])
        self.assertEqual(creator._draft_state(), draft)
        self.assertIsNone(creator.saved_preview)
        self.assertEqual(requested.read_bytes(), board.replace(b"\n", b"\r\n"))
        self.assertEqual(parent.read_bytes(), parent_bytes)
        self.assertEqual(list(save_root.rglob("*")), [checkpoint])
        self.assertEqual(checkpoint.read_bytes(), save_bytes)
        print("MIRA_CREATOR_AUTHORED_MAP cancel=1 invalid=1 real_click=1 window=1 exact_map=1 components=1 isolated=1",
              flush=True)

    def _pick(self, creator, root, answer):
        with patch.object(composer_ui.filedialog, "askopenfilename", return_value=answer) as picker:
            native.SourceCreatorReviewedRouteTest._native_click(creator.authored_map_button)
            deadline = time.monotonic() + 5
            while not picker.called and time.monotonic() < deadline:
                root.update()
                time.sleep(0.03)
            picker.assert_called_once()
