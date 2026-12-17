"""Exercise the installed Composer's explicit local library action in one test profile."""
import ctypes
from ctypes import wintypes as W
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import creator_visible_smoke as input_proof
from creator_visible_smoke import button_offset, click, key, process_path, user, wait_for, window
from tools import mod_creator


def press(vk):
    key(vk)
    key(vk, True)


def send_to(handle, vk):
    user.SetForegroundWindow(handle)
    wait_for(lambda: user.GetForegroundWindow() == handle, "local library dialog foreground", timeout=4)
    press(vk)


def enter_exact_folder(handle, path):
    user.SetForegroundWindow(handle)
    wait_for(lambda: user.GetForegroundWindow() == handle, "native folder picker foreground", timeout=4)
    # Explorer's address control takes a literal path, rather than treating the
    # initial directory as a selection. It is ASCII on the disposable runner.
    key(0x12)
    press(0x44)  # Alt+D
    key(0x12, True)
    key(0x11)
    press(0x41)  # Ctrl+A
    key(0x11, True)
    for character in str(path):
        user.VkKeyScanW.argtypes = (W.WCHAR,)
        user.VkKeyScanW.restype = ctypes.c_short
        code = user.VkKeyScanW(character)
        if code < 0:
            raise RuntimeError("Fixture folder path is not typeable")
        modifiers = [vk for i, vk in enumerate((0x10, 0x11, 0x12)) if (code >> 8) & (1 << i)]
        for vk in modifiers:
            key(vk)
        press(code & 255)
        for vk in reversed(modifiers):
            key(vk, True)
    press(0x0D)
    time.sleep(0.35)  # Give the native Explorer view time to navigate.
    if not user.IsWindowVisible(handle):
        return
    user.GetDlgItem.argtypes = (W.HWND, ctypes.c_int)
    user.GetDlgItem.restype = W.HWND
    user.SendMessageW.argtypes = (W.HWND, W.UINT, W.WPARAM, W.LPARAM)
    user.SendMessageW.restype = W.LPARAM
    ok = user.GetDlgItem(handle, 1)
    if ok:
        user.SendMessageW(ok, 0x00F5, 0, 0)  # BM_CLICK on Select Folder.
    else:
        send_to(handle, 0x0D)


def capture_failure(handle, fixture):
    """Capture only the disposable fixture's Creator window, not the desktop."""
    try:
        user.GetWindowRect.argtypes = (W.HWND, ctypes.POINTER(W.RECT))
        rect = W.RECT()
        if not user.GetWindowRect(handle, ctypes.byref(rect)):
            return
        width, height = rect.right - rect.left, rect.bottom - rect.top
        print(f"MIRA_GUI local_library_diagnostic creator={width}x{height} "
              f"foreground={'creator' if user.GetForegroundWindow() == handle else 'other'} "
              f"picker={bool(window('选择本地 MOD 库'))} mod_dialog={bool(window('从本地 MOD 应用到草稿'))}", flush=True)
        shell = """Add-Type -AssemblyName System.Drawing
$width = [int]$env:MIRA_DIAG_W
$height = [int]$env:MIRA_DIAG_H
$image = New-Object Drawing.Bitmap $width, $height
$graphics = [Drawing.Graphics]::FromImage($image)
try {
    $graphics.CopyFromScreen([int]$env:MIRA_DIAG_X, [int]$env:MIRA_DIAG_Y, 0, 0, $image.Size)
    $image.Save($env:MIRA_DIAG_FILE, [Drawing.Imaging.ImageFormat]::Png)
} finally { $graphics.Dispose(); $image.Dispose() }
"""
        subprocess.run(["powershell.exe", "-NoProfile", "-Command", shell], check=False, timeout=10, env={
            **os.environ, "MIRA_DIAG_X": str(rect.left), "MIRA_DIAG_Y": str(rect.top),
            "MIRA_DIAG_W": str(width), "MIRA_DIAG_H": str(height),
            "MIRA_DIAG_FILE": str(fixture / "creator-mod-library-failure.png"),
        })
    except (OSError, ValueError, subprocess.SubprocessError) as failure:
        print(f"Creator diagnostic screenshot unavailable: {failure}", flush=True)


def main():
    import tkinter as tk

    install, work = map(lambda value: Path(value).resolve(), sys.argv[1:3])
    repo = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(repo / "experiments/assembly/tools"))
    from composer_ui import Composer, compose

    fixture = work / "creator-mod-library"
    fixture.mkdir()
    (library := fixture / "library").mkdir(mode=0o700)
    (profile := fixture / "profile").mkdir()
    manifest = fixture / "mod.json"
    manifest.write_text(json.dumps({
        "schema": 1, "id": "studio.fog", "version": 1, "provider": "content",
        "default_enabled": False, "requires": {}, "assembly_selection": {"fog": None},
    }), encoding="utf-8")
    payload, descriptor = mod_creator.validate(manifest)
    archive = fixture / "import.zip"
    archive.write_bytes(mod_creator.archive(payload, descriptor))
    pinned = library / (descriptor["sha256"] + ".json")
    original = payload

    creator = install / "_internal/creator/MIRA-Composer.exe"
    player = creator.parent / "_internal/assembly-player/MIRA-Assembly.exe"
    creator_title, choose_title, mod_title = "MIRA · 组装实验", "选择本地 MOD 库", "从本地 MOD 应用到草稿"
    game_title = "MIRA Assembly Field"
    root = tk.Tk()
    layout = Composer(root, paired_root=creator.parent / "_internal", allow_library_choice=True)
    choose_offset = button_offset(root, layout.nametowidget("local_mod_actions.choose_local_library"))
    canceled_apply_offset = button_offset(root, layout.apply_mod_button)
    layout.status.set(f"已选本地 MOD 库：{library.name}。仅本次会话使用，不会启用 MOD。")
    root.update()
    chosen_apply_offset = button_offset(root, layout.apply_mod_button)
    button_offset(root, layout.import_mod_button)
    layout.status.set(f"已导入 studio.fog · 版本 1 · {descriptor['sha256'][:12]}。未启用，未修改草稿。")
    root.update()
    imported_save_offset = button_offset(root, layout.save_button)
    layout.status.set("新组合已保存：before-apply.json。可试玩；要分享请点「分享作品…」。")
    root.update()
    import_saved_choose_offset = button_offset(root, layout.nametowidget("local_mod_actions.choose_local_library"))
    layout.status.set("未应用本地 MOD：library pin SHA or identity mismatch")
    root.update()
    rejected_save_offset = button_offset(root, layout.save_button)
    layout.status.set("新组合已保存：unchanged.json。可试玩；要分享请点「分享作品…」。")
    root.update()
    saved_choose_offset = button_offset(root, layout.nametowidget("local_mod_actions.choose_local_library"))
    layout.status.set("已应用到草稿。要试玩请先另存；尚未保存或启用 MOD。")
    root.update()
    applied_save_offset = button_offset(root, layout.save_button)
    layout.status.set("新组合已保存：my-edit.json。可试玩；要分享请点「分享作品…」。")
    root.update()
    play_offset = button_offset(root, layout.play_button)
    print(f"MIRA_GUI source_mod_layout choice={choose_offset} initial={canceled_apply_offset} "
          f"selected={chosen_apply_offset} rejected={rejected_save_offset} saved_chooser={saved_choose_offset} "
          f"applied={applied_save_offset} play={play_offset}", flush=True)
    root.destroy()
    process = subprocess.Popen([str(creator)], cwd=fixture, env={
        **os.environ, "APPDATA": str(profile), "LOCALAPPDATA": str(profile),
    })
    app = None
    try:
        app = wait_for(lambda: window(creator_title), "installed Creator with private fixture")
        if process_path(app) != creator or window(mod_title) or window(game_title):
            raise RuntimeError("Unexpected installed Creator process or implicit action")

        def open_library(offset=choose_offset):
            click(app, offset, "choose a local MOD library")
            return wait_for(lambda: window(choose_title), "native library picker")

        send_to(open_library(), 0x1B)
        wait_for(lambda: not window(choose_title), "cancel native library picker")
        click(app, canceled_apply_offset, "apply after cancel")
        time.sleep(0.4)
        if window(mod_title):
            raise RuntimeError("Cancel unexpectedly selected a library")
        print("MIRA_GUI installed_mod_library=cancel_kept_unbound", flush=True)

        enter_exact_folder(open_library(), library)
        wait_for(lambda: not window(choose_title), "choose the fixture directory")

        def pick_mod():
            # After the native picker returns, Tk restores focus to the chooser.
            # Use its next keyboard target (Apply) instead of sampling a mouse
            # click as the modal transfers focus back to the Creator.
            user.SetForegroundWindow(app)
            wait_for(lambda: not window(choose_title) and user.GetForegroundWindow() == app,
                     "Creator foreground after native picker", timeout=5)
            time.sleep(0.25)
            press(0x09)  # Tab, chooser → Apply
            time.sleep(0.15)
            if user.GetForegroundWindow() != app:
                raise RuntimeError("Creator lost foreground after Tab to Apply")
            key(0x20)  # Space
            time.sleep(0.08)
            key(0x20, True)
            result = wait_for(lambda: window(mod_title), "imported MOD selection via Tab/Space")
            if process_path(result) != creator:
                raise RuntimeError("Wrong process opened the MOD selection")
            print("MIRA_GUI installed_mod_library=keyboard_mod_dialog_opened", flush=True)
            return result

        def expect_saved(name, expected, offset):
            path = fixture / name
            if path.exists() or window(game_title):
                raise RuntimeError("Unexpected automatic save or play")
            click(app, offset, "manual Save As")
            dialog = wait_for(lambda: window("另存新组合"), "native composition Save As")
            fill_path = getattr(input_proof, "fill_path_dialog", None) or input_proof.fill_save_dialog
            fill_path(dialog, path)
            wait_for(path.is_file, "manual composition write")
            if json.loads(path.read_bytes()) != expected or window(game_title):
                raise RuntimeError("Incorrect draft output or unexpected game launch")
            return path

        # The folder dialog restores focus to its chooser. Traverse the two
        # enabled actions, rather than clicking during the focus restoration.
        user.SetForegroundWindow(app)
        wait_for(lambda: not window(choose_title) and user.GetForegroundWindow() == app,
                 "Creator foreground before ZIP keyboard traversal", timeout=5)
        time.sleep(0.25)
        for stage in ("apply", "import"):
            press(0x09)  # Folder chooser -> Apply -> Import.
            time.sleep(0.15)
            if user.GetForegroundWindow() != app:
                raise RuntimeError(f"Creator lost foreground after Tab to {stage}")
        key(0x20)
        time.sleep(0.08)
        key(0x20, True)
        import_title = "导入本地 Assembly MOD ZIP"
        dialog = wait_for(lambda: window(import_title), "native local MOD archive picker via Tab/Tab/Space")
        if process_path(dialog) != creator:
            raise RuntimeError("Wrong process opened the local MOD archive picker")
        print("MIRA_GUI installed_mod_zip=keyboard_picker_owned_by_creator", flush=True)
        fill_path = getattr(input_proof, "fill_path_dialog", None) or input_proof.fill_save_dialog
        fill_path(dialog, archive)
        wait_for(lambda: not window(import_title) and pinned.is_file(), "installed import publishes the verified pin")
        if pinned.read_bytes() != original or window(game_title) or window(mod_title):
            raise RuntimeError("Import wrote wrong bytes or automatically applied/launched")
        default = compose.new_selection()
        expect_saved("before-apply.json", default, imported_save_offset)
        print("MIRA_GUI installed_mod_zip=imported_draft_untouched", flush=True)
        # The archive is now unnecessary; subsequent Apply uses only the verified library file.
        archive.unlink()
        send_to(open_library(import_saved_choose_offset), 0x1B)
        wait_for(lambda: not window(choose_title), "cancel picker while retaining imported library")
        choice = pick_mod()
        pinned.write_bytes(original + b" ")  # Change only our disposable record after listing.
        send_to(choice, 0x0D)
        wait_for(lambda: not window(mod_title), "rejected bad pin dialog closed")
        expect_saved("unchanged.json", default, rejected_save_offset)
        print("MIRA_GUI installed_mod_library=bad_pin_unchanged", flush=True)

        pinned.write_bytes(original)
        send_to(open_library(saved_choose_offset), 0x1B)
        wait_for(lambda: not window(choose_title), "cancel picker while retaining selected library")
        send_to(pick_mod(), 0x0D)
        wait_for(lambda: not window(mod_title), "apply the verified local data MOD")
        expect_saved("my-edit.json", {**default, "fog": None}, applied_save_offset)
        if pinned.read_bytes() != original or sorted(p.name for p in library.iterdir()) != [pinned.name]:
            raise RuntimeError("Composer modified or activated the private library")
        click(app, play_offset, "explicitly play saved local edit")
        game = wait_for(lambda: window(game_title), "manual installed player")
        if process_path(game) != player:
            raise RuntimeError("Wrong game opened")
        print("MIRA_GUI installed_mod_library=verified_draft_manual_save_and_play", flush=True)
    except Exception:
        if app:
            capture_failure(app, fixture)
        raise
    finally:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)


if __name__ == "__main__":
    main()
