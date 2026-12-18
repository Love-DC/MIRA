"""Native Windows Creator button -> editable sample -> real isolated Player."""
import ctypes
from ctypes import wintypes
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time
import tkinter as tk
import unittest
from unittest.mock import patch

import composer_ui

EXAMPLES = Path(__file__).resolve().parents[3] / "examples"
sys.path.insert(0, str(EXAMPLES / "assembly-reviewed-route"))
import test_reviewed_route_creator as native
sys.path.pop(0)


@unittest.skipUnless(os.name == "nt" and os.environ.get("MIRA_REAL_GODOT"), "requires exact Windows Godot")
class CreatorSampleDraftWindowsTest(unittest.TestCase):
    def test_open_editable_sample_change_fog_and_open_owned_native_player(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        parent = folder / "original-combination.json"
        bundled = composer_ui.DEFAULT_PARENT
        saved = bundled.read_bytes()
        parent.write_bytes(saved)
        profile = folder / "old-profile"
        profile.mkdir()
        # Match the actual Player key for this future Canal draft with fog disabled.
        components = {**json.loads(saved), "terrain": "canal_crossings", "fog": None}
        choices = [components[key] for key in ("schema", "terrain", "orders", "routes", "fog", "snapshot")]
        slot_id = sha256(json.dumps(choices, separators=(",", ":")).encode("utf-8")).hexdigest()[:32]
        snapshot_root = profile / "Godot" / "app_userdata" / "MIRA Assembly Field" / "mira-assembly"
        snapshot_root.mkdir(parents=True)
        checkpoint = snapshot_root / f"selection-v1-{slot_id}.json"
        checkpoint.write_bytes(b'{"schema":1,"positions":[[3,4],[5,6]]}')
        backup = checkpoint.with_name(checkpoint.name + ".previous")
        backup.write_bytes(b'{"schema":1,"positions":[[4,4],[5,6]]}')
        original_snapshots = self._file_tree(snapshot_root)
        creator_window = tk.Tk()
        self.addCleanup(creator_window.destroy)
        creator = composer_ui.Composer(creator_window, parent=parent, godot=Path(os.environ["MIRA_REAL_GODOT"]))
        creator_window.geometry("+120+100")
        creator_window.attributes("-topmost", True)
        creator_window.update()
        self.assertTrue(creator.sample_draft_button.winfo_viewable())
        creator.scout_names = ("Unsaved change", "")
        dirty = creator._draft_state()

        with patch.object(composer_ui.messagebox, "askokcancel", return_value=False) as rejected:
            native.SourceCreatorReviewedRouteTest._native_click(creator.sample_draft_button)
            self._pump(creator_window, lambda: rejected.called)
            rejected.assert_called_once()
        self.assertEqual(creator._draft_state(), dirty)
        self.assertEqual(creator.parent_path, parent)
        self.assertIsNone(creator.preview_process)

        with patch.object(composer_ui.messagebox, "askokcancel", return_value=True) as agreed:
            native.SourceCreatorReviewedRouteTest._native_click(creator.sample_draft_button)
            self._pump(creator_window, lambda: creator.parent_path is None)
            agreed.assert_called_once()
        sample = {**json.loads(saved), "terrain": "canal_crossings"}
        self.assertEqual(creator._draft_selection(), sample)
        self.assertIsNone(creator.import_origin)
        self.assertIsNone(creator.saved_preview)
        self.assertIsNone(creator.preview_process)

        creator.fog.set(composer_ui.NO_FOG)
        creator.fog.event_generate("<<ComboboxSelected>>")
        creator_window.update()
        self.assertEqual(creator._draft_selection(), {**sample, "fog": None})
        original_windows = native.player_windows()
        with patch.dict(os.environ, {"APPDATA": str(profile)}):
            native.SourceCreatorReviewedRouteTest._native_click(creator.draft_play_button)
            self._pump(creator_window, lambda: creator.preview_process is not None)
        proc, staged = creator._draft_session
        self.addCleanup(native.SourceCreatorReviewedRouteTest._stop_own_tree, proc)
        self.assertEqual(json.loads(staged.read_bytes()), {**sample, "fog": None})
        window = None
        deadline = time.monotonic() + 35
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                self.fail(f"Draft Player exited before its native window: {proc.returncode}")
            for hwnd, pid in native.player_windows().items():
                if hwnd not in original_windows and native.is_child(pid, proc.pid):
                    window = hwnd
                    break
            if window is not None:
                break
            creator_window.update()
            time.sleep(0.15)
        self.assertIsNotNone(window, "No visible native owned Assembly window for edited sample")
        user = ctypes.WinDLL("user32", use_last_error=True)
        user.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        self.assertTrue(user.PostMessageW(window, 0x0010, 0, 0))
        self.assertEqual(proc.wait(timeout=10), 0)
        self._pump(creator_window, lambda: creator._draft_session is None)
        self.assertFalse(staged.exists())
        self.assertEqual(creator._draft_selection(), {**sample, "fog": None})
        self.assertIsNone(creator.saved_preview)
        self.assertEqual(parent.read_bytes(), saved)
        self.assertEqual(bundled.read_bytes(), saved)
        self.assertEqual(self._file_tree(snapshot_root), original_snapshots)
        self.assertEqual(set(profile.rglob("selection-v1-*")), {checkpoint, backup})
        print("MIRA_SAMPLE_DRAFT source_click=1 cancel_kept=1 editable=1 changed_fog=1 window=1 isolated=1", flush=True)

    @staticmethod
    def _file_tree(root):
        return {path.relative_to(root): None if path.is_dir() else path.read_bytes() for path in root.rglob("*")}

    def _pump(self, root, condition):
        deadline = time.monotonic() + 5
        while not condition() and time.monotonic() < deadline:
            root.update()
            time.sleep(0.03)
        self.assertTrue(condition(), "Native Creator action did not finish")
