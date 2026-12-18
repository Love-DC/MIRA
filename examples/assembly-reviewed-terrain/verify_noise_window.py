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
        command = [sys.executable, str(HERE / "run_noise_ridge.py"), "--play", "--godot", godot]
        shared = profile / "received.json"
        shared.write_bytes((HERE / "noise-ridge-composition.json").read_bytes())
        before = shared.read_bytes()
        invalid = profile / "invalid.json"
        wrong = json.loads(before)
        wrong["routes"] = "res://unknown_route.gd"
        invalid.write_text(json.dumps(wrong), encoding="utf-8")
        refused = subprocess.run(command + ["--selection", str(invalid)], env=env, timeout=8,
                                 capture_output=True)
        if (refused.returncode == 0 or b"Choose the bundled A*" not in refused.stderr
                or list(profile.glob("mira-reviewed-terrain-*")) or windows() != initial):
            raise RuntimeError("An unregistered component choice was not refused before launch.")
        proc = subprocess.Popen(command + ["--selection", str(shared)], env=env)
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
            if (composition != json.loads(before) or composition.get("terrain") != "reviewed_noise_ridge"
                    or composition.get("routes") != "external" or composition.get("fog") is not None):
                raise RuntimeError("The window did not open the shared starter composition.")
            if not (staged.parent / "profile").is_dir() or list(profile.rglob("selection-v1-*.json")):
                raise RuntimeError("The interactive draft did not use the isolated, unsaved setup.")
            if not USER32.PostMessageW(handle, 0x0010, 0, 0):  # WM_CLOSE
                raise ctypes.WinError(ctypes.get_last_error())
            if proc.wait(timeout=12) != 0 or staged.parent.exists() or shared.read_bytes() != before:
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
    print("MIRA_NOISE_STARTER shared=1 routes=external fog=none refused=1 unchanged=1")
    print("MIRA_NOISE_WINDOW visible=1 isolated=1 cleaned=1")


if __name__ == "__main__":
    main(sys.argv[1])
