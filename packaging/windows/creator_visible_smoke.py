"""Send Windows desktop input to the optional installed launcher/creator/player.

The source Tk layout only supplies button coordinates. The actual windows and
file dialog belong to the installed binaries. No Tk .invoke() or headless game.
"""
import ctypes
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from ctypes import wintypes as W

if os.name != "nt":
    raise SystemExit("Desktop input proof requires Windows")

user = ctypes.WinDLL("user32", use_last_error=True)
kernel = ctypes.WinDLL("kernel32", use_last_error=True)
user.FindWindowW.argtypes = (W.LPCWSTR, W.LPCWSTR)
user.FindWindowW.restype = W.HWND
user.GetForegroundWindow.restype = W.HWND
user.SetForegroundWindow.argtypes = (W.HWND,)
user.GetWindowThreadProcessId.argtypes = (W.HWND, ctypes.POINTER(W.DWORD))
user.ClientToScreen.argtypes = (W.HWND, ctypes.POINTER(W.POINT))
user.IsWindowVisible.argtypes = (W.HWND,)
user.PostMessageW.argtypes = (W.HWND, W.UINT, W.WPARAM, W.LPARAM)
kernel.OpenProcess.argtypes = (W.DWORD, W.BOOL, W.DWORD)
kernel.OpenProcess.restype = W.HANDLE
kernel.CloseHandle.argtypes = (W.HANDLE,)
kernel.QueryFullProcessImageNameW.argtypes = (
    W.HANDLE, W.DWORD, W.LPWSTR, ctypes.POINTER(W.DWORD)
)


def wait_for(check, stage, timeout=15):
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        item = check()
        if item:
            return item
        time.sleep(0.1)
    raise RuntimeError("Windows GUI proof stopped at " + stage)


def window(title):
    handle = user.FindWindowW(None, title)
    return handle if handle and user.IsWindowVisible(handle) else None


def process_path(handle):
    pid = W.DWORD()
    user.GetWindowThreadProcessId(handle, ctypes.byref(pid))
    process = kernel.OpenProcess(0x1000, False, pid)
    if not process:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        length = W.DWORD(32768)
        buffer = ctypes.create_unicode_buffer(length.value)
        if not kernel.QueryFullProcessImageNameW(process, 0, buffer, ctypes.byref(length)):
            raise ctypes.WinError(ctypes.get_last_error())
        return Path(buffer.value).resolve()
    finally:
        kernel.CloseHandle(process)


def button_offset(root, widget):
    def mapped():
        # Geometry changes are delivered by the Windows message queue, not
        # necessarily through Tk's idle-only geometry pass.
        root.update()
        return widget.winfo_ismapped() and widget.winfo_width() > 1

    wait_for(mapped, "source layout button " + widget.winfo_name(), timeout=4)
    return (widget.winfo_rootx() - root.winfo_rootx() + widget.winfo_width() // 2,
            widget.winfo_rooty() - root.winfo_rooty() + widget.winfo_height() // 2)


def click(handle, offset, stage):
    user.SetForegroundWindow(handle)
    wait_for(lambda: user.GetForegroundWindow() == handle, stage + " foreground", timeout=4)
    point = W.POINT(*offset)
    if not user.ClientToScreen(handle, ctypes.byref(point)) or not user.SetCursorPos(point.x, point.y):
        raise RuntimeError("Windows desktop pointer unavailable at " + stage)
    user.mouse_event(0x0002, 0, 0, 0, 0)
    user.mouse_event(0x0004, 0, 0, 0, 0)


def key(value, up=False):
    user.keybd_event(value, 0, 2 if up else 0, 0)


def fill_save_dialog(dialog, path):
    user.SetForegroundWindow(dialog)
    wait_for(lambda: user.GetForegroundWindow() == dialog, "save dialog foreground", timeout=4)
    # In the native save dialog the initial filename is selected. Use HOME,
    # SHIFT+END first so the full path replaces any selection variation.
    key(0x24)
    key(0x24, True)
    key(0x10)
    key(0x23)
    key(0x23, True)
    key(0x10, True)
    for char in str(path):
        user.VkKeyScanW.argtypes = (W.WCHAR,)
        user.VkKeyScanW.restype = ctypes.c_short
        pair = user.VkKeyScanW(char)
        if pair < 0:
            raise RuntimeError("Save path not typeable on the runner")
        mods = (0x10, 0x11, 0x12)
        for index, mod in enumerate(mods):
            if (pair >> 8) & (1 << index):
                key(mod)
        key(pair & 255)
        key(pair & 255, True)
        for index, mod in reversed(list(enumerate(mods))):
            if (pair >> 8) & (1 << index):
                key(mod, True)
    key(0x0D)
    key(0x0D, True)


def main():
    from desktop.app import load_catalog, make_window
    repo = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(repo / "experiments/assembly/tools"))
    from composer_ui import Composer
    import tkinter as tk

    install, work = map(lambda name: Path(name).resolve(), sys.argv[1:3])
    launcher = install / "FrontierHub.exe"
    creator = install / "_internal/creator/MIRA-Composer.exe"
    player = creator.parent / "_internal/assembly-player/MIRA-Assembly.exe"
    launcher_title = "MIRA · 应用库"
    creator_title = "MIRA · 组装实验"
    player_title = "MIRA Assembly Field"
    rows = load_catalog(repo / "fixtures/preview")
    standard, *_ = make_window(rows)
    if standard.winfo_children()[0].winfo_name() == "preview_destination":
        raise RuntimeError("Standard launcher should not have the creator destination")
    standard.destroy()
    hits = []
    root, *_ = make_window(rows, open_creator=lambda: hits.append(True))
    preview = root.nametowidget(".preview_destination")
    control = preview.nametowidget("open_creator")
    if preview["text"] != "先试玩" or control["text"] != "打开创作器":
        raise RuntimeError("First-run destination not shown separately from library actions")
    if hits:
        raise RuntimeError("First-run destination opened without user action")
    open_offset = button_offset(root, control)
    min_width, min_height = root.minsize()
    root.geometry(f"{min_width}x{min_height}")

    def narrow_layout_ready():
        root.update()
        return (root.winfo_width() == min_width and root.winfo_height() == min_height
                and control.winfo_rootx() + control.winfo_width() <= root.winfo_rootx() + min_width
                and control.winfo_rooty() + control.winfo_height() <= root.winfo_rooty() + min_height)

    try:
        wait_for(narrow_layout_ready, "first-run card inside the narrow launcher", timeout=4)
    finally:
        print(f"MIRA_GUI source_landing window={root.winfo_width()}x{root.winfo_height()} "
              f"button={control.winfo_width()}x{control.winfo_height()} "
              f"at={control.winfo_rootx() - root.winfo_rootx()},"
              f"{control.winfo_rooty() - root.winfo_rooty()}", flush=True)
    root.destroy()

    root = tk.Tk()
    layout = Composer(root, paired_root=creator.parent / "_internal")
    sample_offset = button_offset(root, layout.sample_button)
    save_offset = button_offset(root, layout.save_button)
    play_offset = button_offset(root, layout.play_button)
    root.destroy()

    destination = work / "launcher-gui-choice.json"
    profile = work / "creator-profile"
    profile.mkdir()
    process = subprocess.Popen([str(launcher)], cwd=install,
                               env={**os.environ, "APPDATA": str(profile), "LOCALAPPDATA": str(profile)})
    try:
        main_window = wait_for(lambda: window(launcher_title), "installed launcher window")
        if process_path(main_window) != launcher or window(creator_title) or window(player_title):
            raise RuntimeError("Unexpected launcher identity or implicit launch")
        click(main_window, open_offset, "launcher first-run destination button")
        composer_window = wait_for(lambda: window(creator_title), "installed Composer after launcher click")
        if process_path(composer_window) != creator or window(player_title):
            raise RuntimeError("Unexpected Composer identity or implicit game launch")
        print("MIRA_GUI creator=installed visible_pointer_click=passed", flush=True)
        def sample_window():
            if window("另存新组合"):
                raise RuntimeError("Try sample opened the native Save As dialog")
            return window(player_title)

        sample_start_files = set(profile.rglob("*.json"))
        click(composer_window, sample_offset, "Composer try-sample button")
        sample = wait_for(sample_window, "installed sample window without a save dialog")
        if process_path(sample) != player or destination.exists():
            raise RuntimeError("Unexpected sample identity or composition save")
        if not user.PostMessageW(sample, 0x0010, 0, 0):  # WM_CLOSE
            raise ctypes.WinError(ctypes.get_last_error())
        wait_for(lambda: not sample_window(), "sample window closes", timeout=8)
        if destination.exists() or set(profile.rglob("*.json")) != sample_start_files:
            raise RuntimeError("Try sample created a composition or profile JSON")
        print("MIRA_GUI sample=installed visible_pointer_click=passed save_dialog=not_seen new_json=none", flush=True)

        click(composer_window, save_offset, "Composer save button")
        dialog = wait_for(lambda: window("另存新组合"), "native save dialog")
        fill_save_dialog(dialog, destination)
        wait_for(destination.is_file, "visible native save")
        if json.loads(destination.read_text(encoding="utf-8")).get("schema") not in (1, 2):
            raise RuntimeError("Invalid saved local composition")
        click(composer_window, play_offset, "Composer play button")
        game_window = wait_for(lambda: window(player_title), "installed game after Composer click")
        if process_path(game_window) != player:
            raise RuntimeError("Unexpected runtime executable identity")
        print("MIRA_GUI player=installed visible_pointer_click=passed", flush=True)
    finally:
        # This is an isolated disposable runner and the PID is only ours.
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)


if __name__ == "__main__":
    main()
