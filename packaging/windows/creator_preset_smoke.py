"""One installed Windows Creator → local preset → explicit paired Player proof."""
from base64 import b64encode
import ctypes
from ctypes import wintypes as W
import json
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

from creator_mod_library_smoke import enter_exact_folder
from creator_visible_smoke import (
    button_offset, click, fill_save_dialog, foreground, process_path, space, tab_hops, tab_through,
    user, wait_for, window,
)


def inspect_native_creator(handle, expected_status, button_caption="试用本地 MOD 预设…"):
    """Consult HWND-rooted UI Automation; do not print names, paths, or rectangles."""
    command = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$scope = [System.Windows.Automation.TreeScope]::Descendants
$parent = [System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]([long]$env:MIRA_PROBE_HWND))
$name = [System.Windows.Automation.AutomationElement]::NameProperty
$heading = $parent.FindFirst($scope, [System.Windows.Automation.PropertyCondition]::new($name, $env:MIRA_PROBE_STATUS))
$button = $parent.FindFirst($scope, [System.Windows.Automation.PropertyCondition]::new($name, $env:MIRA_PROBE_BUTTON))
$focused = [System.Windows.Automation.AutomationElement]::FocusedElement
$rect = $false
$enabled = $false
if ($null -ne $button) {
    $box = $button.Current.BoundingRectangle
    $rect = (-not $button.Current.IsOffscreen -and -not $box.IsEmpty -and $box.Width -gt 1 -and $box.Height -gt 1)
    $enabled = $button.Current.IsEnabled
}
@{
    available = $true
    vault_status = ($null -ne $heading)
    preset_named = ($null -ne $button)
    preset_enabled = $enabled
    preset_live_rect = $rect
    preset_focused = ($null -ne $button -and $null -ne $focused -and $button.Equals($focused))
} | ConvertTo-Json -Compress
"""
    encoded = b64encode(command.encode("utf-16-le")).decode("ascii")
    try:
        result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
                                capture_output=True, timeout=8, check=True, env={
                                    **os.environ, "MIRA_PROBE_HWND": str(handle),
                                    "MIRA_PROBE_STATUS": expected_status,
                                    "MIRA_PROBE_BUTTON": button_caption,
                                })
        state = json.loads(result.stdout)
        return {key: bool(state.get(key)) for key in
                ("available", "vault_status", "preset_named", "preset_enabled", "preset_live_rect", "preset_focused")}
    except (OSError, ValueError, subprocess.SubprocessError):
        return {"available": False}


def creator_dialog_flags(handle, exact_caption):
    """Independently inspect only a live Creator-owned native dialog."""
    result = {"owned_native_dialog": False, "exact_owned_dialog_caption": False}
    hwnd_process = W.DWORD()
    user.GetWindowThreadProcessId(handle, ctypes.byref(hwnd_process))
    if not hwnd_process.value:
        return result
    user.GetClassNameW.argtypes = (W.HWND, W.LPWSTR, ctypes.c_int)
    user.GetWindowTextW.argtypes = (W.HWND, W.LPWSTR, ctypes.c_int)
    user.GetWindow.argtypes = (W.HWND, W.UINT)
    user.GetWindow.restype = W.HWND
    callback = ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)

    @callback
    def inspect(candidate, _):
        if not user.IsWindowVisible(candidate) or user.GetWindow(candidate, 4) != handle:  # GW_OWNER
            return True
        pid = W.DWORD()
        user.GetWindowThreadProcessId(candidate, ctypes.byref(pid))
        if pid.value != hwnd_process.value:
            return True
        name = ctypes.create_unicode_buffer(64)
        user.GetClassNameW(candidate, name, len(name))
        if name.value != "#32770":
            return True
        result["owned_native_dialog"] = True
        caption = ctypes.create_unicode_buffer(128)
        user.GetWindowTextW(candidate, caption, len(caption))
        result["exact_owned_dialog_caption"] |= caption.value == exact_caption
        return True

    user.EnumWindows.argtypes = (callback, W.LPARAM)
    user.EnumWindows(inspect, 0)
    return result


def diagnostic(stage, state):
    print("MIRA_GUI preset_diag=" + stage + " " + " ".join(f"{key}={int(value)}" for key, value in state.items()),
          flush=True)


def dialog_has_expected_text(handle, fragments):
    labels = []
    callback = ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)

    @callback
    def collect(child, _data):
        value = ctypes.create_unicode_buffer(2048)
        user.GetWindowTextW(child, value, len(value))
        labels.append(value.value)
        return True

    user.EnumChildWindows.argtypes = (W.HWND, callback, W.LPARAM)
    user.GetWindowTextW.argtypes = (W.HWND, W.LPWSTR, ctypes.c_int)
    user.EnumChildWindows(handle, collect, 0)
    return all(fragment in "\n".join(labels) for fragment in fragments)


def main():
    import tkinter as tk

    direct = sys.argv[3:] == ["--direct"]
    if len(sys.argv) > 3 and not direct:
        raise ValueError("Unsupported installed Creator smoke option")
    install, work = (Path(argument).resolve() for argument in sys.argv[1:3])
    repo = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(repo / "experiments/assembly/tools"))
    from assembly_mod_profile import export_assembly_mod, import_assembly_mod
    from composer_ui import Composer, compose

    fixture = work / ("creator-direct-preset-proof" if direct else "creator-preset-proof")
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
    button_caption = "直接试玩预设…" if direct else "试用本地 MOD 预设…"
    preset_title = "选择要直接试玩的 MOD 预设" if direct else "试用本地 MOD 预设"
    confirm_title = "只临时试玩这份预设？" if direct else "只改当前草稿？"
    root = tk.Tk()
    try:
        layout = Composer(root, paired_root=creator.parent / "_internal", allow_library_choice=True)
        chooser = layout.nametowidget("local_mod_actions.choose_local_library")
        choose_offset = button_offset(root, chooser)
        # Only derive the same-build Tk tab order in this source calibration.
        # The actual installed process still chooses the folder with a native dialog.
        with patch("composer_ui.filedialog.askdirectory", return_value=str(library)):
            layout._choose_mod_library()
        root.update()
        preset_button = layout.direct_preset_button if direct else layout.preset_trial_button
        if layout.mod_library != library or preset_button.instate(["disabled"]):
            raise RuntimeError("Source layout could not bind the fixture library")
        preset_hops = tab_hops(chooser, preset_button)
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
        expected_status = "已选本地 MOD 库：library。仅本次会话使用，不会启用 MOD。"
        diagnostic("before_click", inspect_native_creator(app, expected_status, button_caption))

        def open_confirmation():
            # Traverse the installed dialog from the known chooser, as in the standalone proof.
            tab_through(app, preset_hops)
            diagnostic("keyboard_target", inspect_native_creator(app, expected_status, button_caption))
            foreground(app, "Creator remains foreground before opening preset")
            space()
            try:
                dialog = wait_for(lambda: owned(preset_title), "native preset file picker")
            except RuntimeError:
                diagnostic("picker_failed_uia", inspect_native_creator(app, expected_status, button_caption))
                diagnostic("picker_failed_native", creator_dialog_flags(app, preset_title))
                raise
            diagnostic("picker_ready_native", creator_dialog_flags(app, preset_title))
            fill_save_dialog(dialog, preset)
            return wait_for(lambda: owned(confirm_title), "explicit preset confirmation")

        def choose_confirmation(confirm, button_id):
            user.GetDlgItem.argtypes = (W.HWND, ctypes.c_int)
            user.GetDlgItem.restype = W.HWND
            button = user.GetDlgItem(confirm, button_id)
            if not button or not user.PostMessageW(button, 0x00F5, 0, 0):  # BM_CLICK
                raise RuntimeError("Could not choose the explicit native preset confirmation")
            wait_for(lambda: not owned(confirm_title), "close native preset confirmation")

        confirm = open_confirmation()
        if direct:
            matches = ("studio.installed_preset · 版本 1", pin.sha256, "GridSearch", "本次战争迷雾：关闭")
            if not dialog_has_expected_text(confirm, matches):
                raise RuntimeError("Installed confirmation did not show the exact pins and effects")
            choose_confirmation(confirm, 2)  # IDCANCEL.
            if window(game_title) or list(temporary.glob("mira-assembly-draft-*")):
                raise RuntimeError("Cancelling the direct preset launched Player or created a recipe")
            print("MIRA_GUI installed_direct_preset=cancelled_without_launch", flush=True)
            # Re-establish the exact original keyboard focus by explicitly reopening the same folder.
            foreground(app, "Creator after cancelling direct preset")
            click(app, choose_offset, "return to the same pre-seeded private library")
            folder = wait_for(lambda: owned(folder_title), "native vault chooser after cancel")
            enter_exact_folder(folder, library)
            wait_for(lambda: not owned(folder_title), "restore vault-chooser keyboard focus")
            foreground(app, "Creator after reselecting the vault")
            confirm = open_confirmation()
            if not dialog_has_expected_text(confirm, matches):
                raise RuntimeError("Repeated direct confirmation did not show the same validated input")
        choose_confirmation(confirm, 1)  # IDOK.
        if not direct:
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
        marker = "installed_direct_preset" if direct else "installed_preset"
        print(f"MIRA_GUI {marker}=exact_routes_and_fog paired_player=explicit cleanup=passed", flush=True)
    finally:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)


if __name__ == "__main__":
    main()
