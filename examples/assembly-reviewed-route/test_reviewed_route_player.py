"""Test explicit reviewed-route play against a real owned Windows Godot window."""
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest

from run_reviewed_route import ASSEMBLY, EXAMPLE_ID, HERE, PROVIDER, VERIFIER

# Reuse the existing native Player probe rather than inventing a second Windows driver.
sys.path.insert(0, str(HERE.parent / "assembly-authored-field"))
from test_field_editor_actual_player import is_child, player_windows
sys.path.pop(0)


@unittest.skipUnless(os.name == "nt" and os.environ.get("MIRA_REAL_GODOT"), "requires exact Windows Godot")
class ReviewedRouteNativePlayerTest(unittest.TestCase):
    def test_explicit_play_uses_only_the_fixed_reviewed_provider_and_cleans_up(self):
        data = Path(self.enterContext(TemporaryDirectory()))
        scratch = data / "scratch"
        scratch.mkdir()
        profile = data / "original-profile"
        profile.mkdir()
        sentinel = profile / "keep"
        sentinel.write_bytes(b"private sentinel")
        source_catalog = (ASSEMBLY / "components.json").read_bytes()
        source_selection = (ASSEMBLY / "composition.json").read_bytes()
        existing_windows = player_windows()

        env = {**os.environ, "APPDATA": str(profile), "TMPDIR": str(scratch),
               "TEMP": str(scratch), "TMP": str(scratch)}
        proc = subprocess.Popen(
            [sys.executable, str(HERE / "run_reviewed_route.py"),
             "--godot", env["MIRA_REAL_GODOT"], "--play"],
            env=env, stdin=subprocess.DEVNULL, shell=False,
        )
        self.addCleanup(self._cleanup_own_processes, proc)
        deadline = time.monotonic() + 35
        window = None
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                self.fail(f"reviewed-route launcher returned {proc.returncode} before the actual Player opened")
            for hwnd, pid in player_windows().items():
                if hwnd not in existing_windows and is_child(pid, proc.pid):
                    window = hwnd
                    break
            if window is not None:
                break
            time.sleep(0.15)
        self.assertIsNotNone(window, "No owned native Assembly Player window for the reviewed route")
        workspaces = list(scratch.glob("mira-reviewed-route-*"))
        self.assertEqual(len(workspaces), 1)
        staged = workspaces[0]
        expected = json.loads(source_catalog)
        expected["providers"][EXAMPLE_ID] = {
            "capability": "routes.cardinal", "contract": 1, "script": PROVIDER,
        }
        self.assertEqual(json.loads((staged / "assembly" / "components.json").read_bytes()), expected)
        self.assertEqual(json.loads((staged / "reviewed-composition.json").read_bytes()),
                         {**json.loads(source_selection), "routes": EXAMPLE_ID})
        for file in (PROVIDER, VERIFIER):
            self.assertEqual((staged / "assembly" / file).read_bytes(), (HERE / file).read_bytes())
        user = ctypes.WinDLL("user32", use_last_error=True)
        user.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        self.assertTrue(user.PostMessageW(window, 0x0010, 0, 0))
        self.assertEqual(proc.wait(timeout=10), 0)

        self.assertEqual(list(scratch.iterdir()), [])
        self.assertEqual(list(profile.iterdir()), [sentinel])
        self.assertEqual(sentinel.read_bytes(), b"private sentinel")
        self.assertEqual((ASSEMBLY / "components.json").read_bytes(), source_catalog)
        self.assertEqual((ASSEMBLY / "composition.json").read_bytes(), source_selection)
        print("MIRA_REVIEWED_ROUTE_PLAY window=1 pinned=1 closed=1 isolated=1", flush=True)

    @staticmethod
    def _cleanup_own_processes(proc):
        if proc.poll() is None:
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                           capture_output=True, check=False, timeout=8)
