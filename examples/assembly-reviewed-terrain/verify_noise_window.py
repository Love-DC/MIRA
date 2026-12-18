# SPDX-License-Identifier: MIT
"""Windows CI only: witness the visible scratch Player and normal close."""
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time


HERE = Path(__file__).resolve().parent
TITLE = "MIRA Noise Ridge Preview"
USER32 = ctypes.WinDLL("user32", use_last_error=True)
CALLBACK = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
USER32.EnumWindows.argtypes = (CALLBACK, wintypes.LPARAM)
USER32.IsWindowVisible.argtypes = (wintypes.HWND,)
USER32.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
USER32.PostMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)


def windows():
    result = set()

    @CALLBACK
    def visit(handle, _):
        title = ctypes.create_unicode_buffer(256)
        USER32.GetWindowTextW(handle, title, len(title))
        if USER32.IsWindowVisible(handle) and title.value.startswith(TITLE):
            result.add(handle)
        return True

    USER32.EnumWindows(visit, 0)
    return result


def main(godot):
    initial = windows()
    with TemporaryDirectory(prefix="mira-noise-window-test-") as folder:
        profile = Path(folder)
        env = dict(os.environ, TEMP=folder, TMP=folder)
        proc = subprocess.Popen([sys.executable, str(HERE / "run_noise_ridge.py"), "--play",
                                 "--godot", godot], env=env)
        handle = None
        try:
            deadline = time.monotonic() + 35
            while time.monotonic() < deadline and proc.poll() is None:
                opened = windows() - initial
                if opened:
                    handle, = opened
                    break
                time.sleep(0.15)
            if handle is None:
                raise RuntimeError("No visible Noise Ridge draft window appeared.")
            staged, = profile.glob("mira-reviewed-terrain-*/noise-composition.json")
            composition = json.loads(staged.read_text(encoding="utf-8"))
            if composition.get("terrain") != "reviewed_noise_ridge":
                raise RuntimeError("The window did not launch the reviewed composition.")
            if not (staged.parent / "profile").is_dir() or list(profile.rglob("selection-v1-*.json")):
                raise RuntimeError("The interactive draft did not use the isolated, unsaved setup.")
            if not USER32.PostMessageW(handle, 0x0010, 0, 0):  # WM_CLOSE
                raise ctypes.WinError(ctypes.get_last_error())
            if proc.wait(timeout=12) != 0 or staged.parent.exists():
                raise RuntimeError("Closing the draft did not remove the scratch directory.")
        finally:
            if proc.poll() is None:
                if handle is not None:
                    USER32.PostMessageW(handle, 0x0010, 0, 0)
                try:
                    proc.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=4)
    print("MIRA_NOISE_WINDOW visible=1 isolated=1 cleaned=1")


if __name__ == "__main__":
    main(sys.argv[1])
