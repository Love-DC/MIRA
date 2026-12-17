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
from mods.import_package import import_package
from tools import mod_creator


def press(vk):
    key(vk)
    key(vk, True)


def send_to(handle, vk):
    user.SetForegroundWindow(handle)
    wait_for(lambda: user.GetForegroundWindow() == handle, "local library dialog foreground", timeout=4)
    press(vk)


def choose_current_folder(handle):
    # Tk uses the native folder picker. Activate its actual OK button; the
    # initial directory was set from the isolated process's working directory.
    user.GetDlgItem.argtypes = (W.HWND, ctypes.c_int)
    user.GetDlgItem.restype = W.HWND
    user.SendMessageW.argtypes = (W.HWND, W.UINT, W.WPARAM, W.LPARAM)
    user.SendMessageW.restype = W.LPARAM
    ok = user.GetDlgItem(handle, 1)
    if ok:
        user.SendMessageW(ok, 0x00F5, 0, 0)  # BM_CLICK
    else:
        send_to(handle, 0x0D)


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
    imported = import_package(archive, library)
    pinned = library / (imported["sha256"] + ".json")
    original = pinned.read_bytes()
    archive.unlink()  # Owned test input; the installed app only gets the private library.

    creator = install / "_internal/creator/MIRA-Composer.exe"
    player = creator.parent / "_internal/assembly-player/MIRA-Assembly.exe"
    creator_title, choose_title, mod_title = "MIRA · 组装实验", "选择本地 MOD 库", "从本地 MOD 应用到草稿"
    game_title = "MIRA Assembly Field"
    root = tk.Tk()
    layout = Composer(root, paired_root=creator.parent / "_internal", allow_library_choice=True)
    choose_offset = button_offset(root, layout.nametowidget("local_mod_actions.choose_local_library"))
    apply_offset = button_offset(root, layout.apply_mod_button)
    save_offset = button_offset(root, layout.save_button)
    play_offset = button_offset(root, layout.play_button)
    root.destroy()
    process = subprocess.Popen([str(creator)], cwd=library, env={
        **os.environ, "APPDATA": str(profile), "LOCALAPPDATA": str(profile),
    })
    try:
        app = wait_for(lambda: window(creator_title), "installed Creator with private fixture")
        if process_path(app) != creator or window(mod_title) or window(game_title):
            raise RuntimeError("Unexpected installed Creator process or implicit action")

        def open_library():
            click(app, choose_offset, "choose a local MOD library")
            return wait_for(lambda: window(choose_title), "native library picker")

        send_to(open_library(), 0x1B)
        wait_for(lambda: not window(choose_title), "cancel native library picker")
        click(app, apply_offset, "apply after cancel")
        time.sleep(0.4)
        if window(mod_title):
            raise RuntimeError("Cancel unexpectedly selected a library")
        print("MIRA_GUI installed_mod_library=cancel_kept_unbound", flush=True)

        choose_current_folder(open_library())
        wait_for(lambda: not window(choose_title), "choose the fixture directory")

        def pick_mod():
            click(app, apply_offset, "select imported MOD")
            return wait_for(lambda: window(mod_title), "imported MOD selection")

        def expect_saved(name, expected):
            path = fixture / name
            if path.exists() or window(game_title):
                raise RuntimeError("Unexpected automatic save or play")
            click(app, save_offset, "manual Save As")
            dialog = wait_for(lambda: window("另存新组合"), "native composition Save As")
            fill_path = getattr(input_proof, "fill_path_dialog", None) or input_proof.fill_save_dialog
            fill_path(dialog, path)
            wait_for(path.is_file, "manual composition write")
            if json.loads(path.read_bytes()) != expected or window(game_title):
                raise RuntimeError("Incorrect draft output or unexpected game launch")
            return path

        choice = pick_mod()
        pinned.write_bytes(original + b" ")  # Change only our disposable record after listing.
        send_to(choice, 0x0D)
        wait_for(lambda: not window(mod_title), "rejected bad pin dialog closed")
        default = compose.new_selection()
        expect_saved("unchanged.json", default)
        print("MIRA_GUI installed_mod_library=bad_pin_unchanged", flush=True)

        pinned.write_bytes(original)
        send_to(pick_mod(), 0x0D)
        wait_for(lambda: not window(mod_title), "apply the verified local data MOD")
        expect_saved("my-edit.json", {**default, "fog": None})
        if pinned.read_bytes() != original or sorted(p.name for p in library.iterdir()) != [pinned.name]:
            raise RuntimeError("Composer modified or activated the private library")
        click(app, play_offset, "explicitly play saved local edit")
        game = wait_for(lambda: window(game_title), "manual installed player")
        if process_path(game) != player:
            raise RuntimeError("Wrong game opened")
        print("MIRA_GUI installed_mod_library=verified_draft_manual_save_and_play", flush=True)
    finally:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)


if __name__ == "__main__":
    main()
