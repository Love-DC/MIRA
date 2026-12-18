"""One installed Windows Creator → local preset → explicit paired Player proof."""
import ctypes
from ctypes import wintypes as W
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from creator_mod_library_smoke import enter_exact_folder
from creator_visible_smoke import (
    button_offset, click, fill_save_dialog, foreground, process_path, space, user, wait_for, window,
)


def main():
    import tkinter as tk

    install, work = (Path(argument).resolve() for argument in sys.argv[1:3])
    repo = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(repo / "experiments/assembly/tools"))
    from assembly_mod_profile import export_assembly_mod, import_assembly_mod
    from composer_ui import Composer, compose

    fixture = work / "creator-preset-proof"
    fixture.mkdir()
    library = fixture / "library"
    profile = fixture / "profile"
    temporary = fixture / "temporary"
    for folder in (library, profile, temporary):
        folder.mkdir(mode=0o700)
    archive = fixture / "route-and-fog.zip"
    expected_bits = {"routes": "external", "fog": None}
    export_assembly_mod(archive, "studio.installed_preset", 1, expected_bits)
    pin = import_assembly_mod(archive, library)
    preset = fixture / "pinned-preset.json"
    preset.write_text(json.dumps({"schema": 1, "pins": {pin.mod_id: {
        "version": pin.version, "sha256": pin.sha256, "enabled": True,
    }}}), encoding="utf-8")
    unchanged = {file: file.read_bytes() for file in (archive, preset, *library.iterdir())}

    creator = install / "_internal/creator/MIRA-Composer.exe"
    player = creator.parent / "_internal/assembly-player/MIRA-Assembly.exe"
    if not creator.is_file() or not player.is_file():
        raise RuntimeError("Installed Creator or paired Player missing")
    title = "MIRA · 组装实验"
    game_title = "MIRA Assembly Field"
    folder_title = "选择本地 MOD 库"
    preset_title = "试用本地 MOD 预设"
    confirm_title = "只改当前草稿？"
    root = tk.Tk()
    try:
        layout = Composer(root, paired_root=creator.parent / "_internal", allow_library_choice=True)
        chooser = layout.nametowidget("local_mod_actions.choose_local_library")
        choose_offset = button_offset(root, chooser)
        layout.status.set("已选本地 MOD 库：library。仅本次会话使用，不会启用 MOD。")
        preset_offset = button_offset(root, layout.preset_trial_button)
        layout.status.set("已应用到草稿，尚未保存或启用 MOD。" + layout._mod_draft_preview_hint())
        draft_offset = button_offset(root, layout.draft_play_button)
    finally:
        root.destroy()

    process = subprocess.Popen([str(creator)], cwd=fixture, env={
        **os.environ, "APPDATA": str(profile), "LOCALAPPDATA": str(profile),
        "TMP": str(temporary), "TEMP": str(temporary),
    })
    try:
        app = wait_for(lambda: window(title), "exact installed Creator window")
        if process_path(app) != creator or window(game_title):
            raise RuntimeError("Wrong Creator process or implicit launch")

        def owned(caption):
            handle = window(caption)
            if handle and process_path(handle) != creator:
                raise RuntimeError("Unexpected native dialog owner: " + caption)
            return handle

        click(app, choose_offset, "choose the pre-seeded private library")
        folder = wait_for(lambda: owned(folder_title), "native vault chooser")
        enter_exact_folder(folder, library)
        wait_for(lambda: not owned(folder_title), "visit vault and close picker")
        foreground(app, "Creator after choosing vault")
        click(app, preset_offset, "open the local MOD preset")
        # A pointer first click can transfer focus without activation in Tk.
        # Only press Space while Creator remains foreground and no dialog exists.
        time.sleep(0.3)
        if not owned(preset_title) and user.GetForegroundWindow() == app:
            space()
        dialog = wait_for(lambda: owned(preset_title), "native preset file picker")
        fill_save_dialog(dialog, preset)
        confirm = wait_for(lambda: owned(confirm_title), "explicit draft-only confirmation")
        user.GetDlgItem.argtypes = (W.HWND, ctypes.c_int)
        user.GetDlgItem.restype = W.HWND
        ok = user.GetDlgItem(confirm, 1)  # IDOK of the owned native dialog.
        if not ok or not user.PostMessageW(ok, 0x00F5, 0, 0):  # BM_CLICK
            raise RuntimeError("Could not explicitly accept the Creator preset trial")
        wait_for(lambda: not owned(confirm_title), "confirm draft-only application")
        if window(game_title) or list(temporary.glob("mira-assembly-draft-*")):
            raise RuntimeError("Preset application implicitly launched Player")
        print("MIRA_GUI installed_preset=confirmed_without_launch", flush=True)

        foreground(app, "Creator after preset confirmation")
        click(app, draft_offset, "explicitly play the unsaved preset draft")
        handle = wait_for(lambda: window(game_title), "same-install paired Player window")
        if process_path(handle) != player:
            raise RuntimeError("Unexpected Player executable")
        recipe = wait_for(lambda: next(temporary.glob("mira-assembly-draft-*/work/draft.json"), None),
                          "live temporary preset recipe")
        if json.loads(recipe.read_bytes()) != {**compose.new_selection(), **expected_bits}:
            raise RuntimeError("Paired Player did not receive the exact preset selections")
        if not user.PostMessageW(handle, 0x0010, 0, 0):
            raise RuntimeError("Could not close paired Player")
        wait_for(lambda: not window(game_title) and not recipe.parent.parent.exists(),
                 "paired Player exit and disposable draft cleanup")
        if (any(file.read_bytes() != expected for file, expected in unchanged.items())
                or set(library.iterdir()) != set(unchanged) - {archive, preset}
                or list(profile.rglob("selection-v1-*.json"))):
            raise RuntimeError("Installed preset proof mutated fixture inputs or a checkpoint")
        print("MIRA_GUI installed_preset=exact_routes_and_fog paired_player=explicit cleanup=passed", flush=True)
    finally:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)


if __name__ == "__main__":
    main()
