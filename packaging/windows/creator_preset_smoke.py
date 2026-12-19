"""One installed Windows Creator → local preset → explicit paired Player proof."""
from base64 import b64encode
import ctypes
from ctypes import wintypes as W
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from unittest.mock import patch

from creator_mod_library_smoke import enter_exact_folder
from creator_visible_smoke import (
    button_offset, click, fill_save_dialog, foreground, keypress, process_path, rendered_board,
    space, tab_hops, tab_through, user, wait_for, window,
)


def inspect_native_creator(handle, expected_status):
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
                                    "MIRA_PROBE_BUTTON": "试用本地 MOD 预设…",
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


def standard_library_preset(root, fixture):
    """Drive the actual standard MOD library with deterministic picker answers."""
    import tkinter as tk
    from desktop.mod_import_ui import LIBRARY_NAME, show_library
    from assembly_mod_profile import export_assembly_mod

    packets = []
    for version, values in ((1, {"routes": "grid_astar", "fog": "simple_fog"}),
                            (2, {"routes": "external", "fog": None})):
        package = fixture / f"version-{version}.zip"
        descriptor = export_assembly_mod(package, "studio.installed_route", version, values)
        packets.append((package, descriptor))
    show_library(root, fixture)
    root.update()
    window = next(child for child in root.winfo_children() if isinstance(child, tk.Toplevel))
    body = window.nametowidget("library")
    listing = body.nametowidget("records")

    def click_source(widget, point=None):
        x, y = point or (widget.winfo_width() // 2, widget.winfo_height() // 2)
        for event in ("<Enter>", "<ButtonPress-1>", "<ButtonRelease-1>"):
            widget.event_generate(event, x=x, y=y)
            root.update()

    for package, _ in packets:
        with (patch("tkinter.filedialog.askopenfilename", return_value=str(package)),
              patch("tkinter.messagebox.showinfo") as receipt,
              patch("tkinter.messagebox.showerror", side_effect=RuntimeError("valid local MOD was rejected"))):
            click_source(body.nametowidget("import_single_zip"))
            receipt.assert_called_once()
    expected = packets[-1][1]
    row = next(i for i, text in enumerate(listing.get(0, "end"))
               if text.startswith(expected["sha256"][:12]))
    listing.see(row)
    root.update()
    _, y, _, height = listing.bbox(row)
    click_source(listing, (8, y + height // 2))
    if listing.curselection() != (row,):
        raise RuntimeError("Standard library did not select the exact version-2 row")
    preset = fixture / "standard-export.json"
    with (patch("tkinter.filedialog.asksaveasfilename", return_value=str(preset)),
          patch("tkinter.messagebox.showerror", side_effect=RuntimeError("exact preset was not saved"))):
        click_source(body.nametowidget("actions.export_preset"))
    exact = {"version": 2, "sha256": expected["sha256"], "enabled": True}
    if json.loads(preset.read_bytes()) != {"schema": 1, "pins": {expected["id"]: exact}}:
        raise RuntimeError("Standard library did not export just the explicit exact pin")
    vault = fixture / LIBRARY_NAME
    if {item.stem for item in vault.iterdir()} != {record["sha256"] for _, record in packets}:
        raise RuntimeError("Standard MOD vault missing a distinct version")
    window.destroy()
    print("MIRA_GUI preset_standard=two_versions exact_v2_clicked=1 explicit_export=1", flush=True)
    return vault, preset, packets


def capture_preset_player(handle, destination):
    """Save only the verified foreground Player client, never the whole runner screen."""
    rect, point = W.RECT(), W.POINT()
    if (user.GetForegroundWindow() != handle or not user.GetClientRect(handle, ctypes.byref(rect))
            or not user.ClientToScreen(handle, ctypes.byref(point))
            or min(rect.right, rect.bottom) < 100):
        raise RuntimeError("Foreground paired Player client unavailable for evidence")
    command = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
$size = [Drawing.Size]::new([int]$env:MIRA_PROOF_WIDTH, [int]$env:MIRA_PROOF_HEIGHT)
$image = [Drawing.Bitmap]::new($size.Width, $size.Height)
$graphics = [Drawing.Graphics]::FromImage($image)
try {
    $graphics.CopyFromScreen([int]$env:MIRA_PROOF_X, [int]$env:MIRA_PROOF_Y, 0, 0, $size)
    $image.Save($env:MIRA_PROOF_FILE, [Drawing.Imaging.ImageFormat]::Png)
} finally { $graphics.Dispose(); $image.Dispose() }
"""
    subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                   check=True, timeout=10, creationflags=subprocess.CREATE_NO_WINDOW, env={
                       **os.environ, "MIRA_PROOF_WIDTH": str(rect.right), "MIRA_PROOF_HEIGHT": str(rect.bottom),
                       "MIRA_PROOF_X": str(point.x), "MIRA_PROOF_Y": str(point.y),
                       "MIRA_PROOF_FILE": str(destination),
                   })
    with destination.open("rb") as evidence:
        if evidence.read(8) != b"\x89PNG\r\n\x1a\n":
            raise RuntimeError("Paired Player evidence was not saved as PNG")


def direct_preset_checkpoint(player, expected, profile, temporary, fixture):
    """Create one real normal checkpoint with a moved scout, in the isolated profile."""
    from composer_ui import preview_args, save_new_selection

    slot_root = profile / "Godot/app_userdata/MIRA Assembly Field/mira-assembly"

    def snapshots():
        return {path: (path.stat().st_mtime_ns, path.read_bytes())
                for path in slot_root.glob("selection-v1-*.json*") if path.is_file()}

    def tile_pointer(handle, position, down, up):
        rect = W.RECT()
        if not user.GetClientRect(handle, ctypes.byref(rect)):
            raise ctypes.WinError(ctypes.get_last_error())
        scale = min(rect.right / 960, rect.bottom / 660)
        x, y = position
        point = W.POINT(round((rect.right - 960 * scale) / 2 + (24 + 24 * x + 12) * scale),
                        round((rect.bottom - 660 * scale) / 2 + (64 + 24 * y + 12) * scale))
        if not user.ClientToScreen(handle, ctypes.byref(point)) or not user.SetCursorPos(point.x, point.y):
            raise RuntimeError("normal Player pointer could not reach the neutral tile")
        user.mouse_event(down, 0, 0, 0, 0)
        user.mouse_event(up, 0, 0, 0, 0)

    recipe = fixture / "same-normal-composition.json"
    if error := save_new_selection(recipe, expected):
        raise RuntimeError(error)
    title = "MIRA Assembly Field"
    if snapshots() or window(title):
        raise RuntimeError("Expected an empty direct-preset fixture profile")
    proc = subprocess.Popen(preview_args(None, recipe, expected, paired_root=player.parent.parent), cwd=player.parent,
                            env={**os.environ, "APPDATA": str(profile), "LOCALAPPDATA": str(profile),
                                 "TMP": str(temporary), "TEMP": str(temporary)})
    try:
        handle = wait_for(lambda: window(title), "dedicated normal Player checkpoint")
        if process_path(handle) != player:
            raise RuntimeError("Expected the exact paired Player")
        foreground(handle, "normal Player for pre-flight checkpoint")
        wait_for(rendered_board(handle, [(15, 5)], (16, 4), (3, 4), (5, 6)), "fog-off map and original scout pixels")
        keypress(0x74)
        first_checkpoint = wait_for(snapshots, "initial regular checkpoint at spawn")
        tile_pointer(handle, (3, 4), 0x0002, 0x0004)
        tile_pointer(handle, (7, 4), 0x0008, 0x0010)
        wait_for(rendered_board(handle, [(15, 5)], (16, 4), (7, 4), (5, 6)), "moved normal scout pixels")
        keypress(0x74)
        wait_for(lambda: bool(tuple(slot_root.glob("selection-v1-*.json.previous"))),
                 "moved normal checkpoint and real rollback copy")
        if not user.PostMessageW(handle, 0x0010, 0, 0):
            raise ctypes.WinError(ctypes.get_last_error())
        wait_for(lambda: not window(title), "normal checkpoint process window closes")
        proc.wait(timeout=10)
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=5)
    before = snapshots()
    if len(first_checkpoint) != 1:
        raise RuntimeError("Expected only the first real normal composition's checkpoint")
    initial_path, (_, initial_bytes) = next(iter(first_checkpoint.items()))
    previous_path = initial_path.with_name(initial_path.name + ".previous")
    if (set(before) != {initial_path, previous_path} or before[initial_path][1] == initial_bytes
            or before[previous_path][1] != initial_bytes):
        raise RuntimeError("Expected distinct current and previous normal checkpoints without temporary files")
    return snapshots, before


def main(*, direct=False):
    import tkinter as tk

    install, work = (Path(argument).resolve() for argument in sys.argv[1:3])
    repo = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(repo / "experiments/assembly/tools"))
    from assembly_mod_profile import export_assembly_mod, import_assembly_mod
    from composer_ui import Composer, compose

    fixture = work / "creator-preset-proof"
    fixture.mkdir()
    profile = fixture / "profile"
    temporary = fixture / "temporary"
    for folder in (profile, temporary):
        folder.mkdir(mode=0o700)
    expected_bits = {"routes": "external", "fog": None}
    if direct:
        source_root = tk.Tk()
        try:
            library, preset, archives = standard_library_preset(source_root, fixture)
        finally:
            source_root.destroy()
        archive_paths = tuple(archive for archive, _ in archives)
    else:
        library = fixture / "library"
        library.mkdir(mode=0o700)
        archive = fixture / "route-and-fog.zip"
        export_assembly_mod(archive, "studio.installed_preset", 1, expected_bits)
        pin = import_assembly_mod(archive, library)
        preset = fixture / "pinned-preset.json"
        preset.write_text(json.dumps({"schema": 1, "pins": {pin.mod_id: {
            "version": pin.version, "sha256": pin.sha256, "enabled": True,
        }}}), encoding="utf-8")
        archive_paths = (archive,)
    unchanged = {file: file.read_bytes() for file in (*archive_paths, preset, *library.iterdir())}

    creator = install / "_internal/creator/MIRA-Composer.exe"
    player = creator.parent / "_internal/assembly-player/MIRA-Assembly.exe"
    if not creator.is_file() or not player.is_file():
        raise RuntimeError("Installed Creator or paired Player missing")
    title = "MIRA · 组装实验"
    game_title = "MIRA Assembly Field"
    folder_title = "选择本地 MOD 库"
    preset_title = "试用本地 MOD 预设"
    confirm_title = "选择如何使用此预设"
    if direct:
        snapshots, prior_checkpoint = direct_preset_checkpoint(
            player, {**compose.new_selection(), **expected_bits}, profile, temporary, fixture)
    root = tk.Tk()
    try:
        sys.path.insert(0, str(repo / "examples/assembly-authored-field"))
        from hosted_field_editor import open_hosted_field_editor
        layout = Composer(root, paired_root=creator.parent / "_internal", allow_library_choice=True,
                          field_editor_factory=open_hosted_field_editor)
        chooser = layout.nametowidget("local_mod_actions.choose_local_library")
        choose_offset = button_offset(root, chooser)
        # Only derive the same-build Tk tab order in this source calibration.
        # The actual installed process still chooses the folder with a native dialog.
        with patch("composer_ui.filedialog.askdirectory", return_value=str(library)):
            layout._choose_mod_library()
        root.update()
        if layout.mod_library != library or layout.preset_trial_button.instate(["disabled"]):
            raise RuntimeError("Source layout could not bind the fixture library")
        preset_hops = tab_hops(chooser, layout.preset_trial_button)
        layout.status.set("已应用到草稿，尚未保存或启用 MOD。" + layout._mod_draft_preview_hint())
        draft_offset = button_offset(root, layout.draft_play_button)
        preset_offset = button_offset(root, layout.preset_trial_button)
        layout.status.set("已启动预设的临时试玩。不读写原进度，不会保存或修改草稿。")
        untouched_save_offset = button_offset(root, layout.save_button)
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
        expected_status = f"已选本地 MOD 库：{library.name}。仅本次会话使用，不会启用 MOD。"
        diagnostic("before_click", inspect_native_creator(app, expected_status))
        # Native folder selection restores focus to the chooser. Traverse the
        # actual window with desktop keys, as in the installed local ZIP proof.
        tab_through(app, preset_hops)
        diagnostic("keyboard_target", inspect_native_creator(app, expected_status))
        foreground(app, "Creator remains foreground before opening preset")
        space()
        try:
            dialog = wait_for(lambda: owned(preset_title), "native preset file picker")
        except RuntimeError:
            diagnostic("picker_failed_uia", inspect_native_creator(app, expected_status))
            diagnostic("picker_failed_native", creator_dialog_flags(app, preset_title))
            raise
        diagnostic("picker_ready_native", creator_dialog_flags(app, preset_title))
        fill_save_dialog(dialog, preset)
        confirm = wait_for(lambda: owned(confirm_title), "explicit preset action confirmation")
        if direct:
            foreground(confirm, "Cancel the first reviewed preset")
            keypress(0x1B)
            wait_for(lambda: not owned(confirm_title), "close receipt without choosing Play")
            if window(game_title) or list(temporary.glob("mira-assembly-draft-*")) or snapshots() != prior_checkpoint:
                raise RuntimeError("Cancelling launched a Player or changed the checkpoint")
            click(app, preset_offset, "review the same exact preset again")
            fill_save_dialog(wait_for(lambda: owned(preset_title), "second preset picker"), preset)
            confirm = wait_for(lambda: owned(confirm_title), "second explicit preset action")
            foreground(confirm, "Choose temporary preview")
            tab_through(confirm, 2)  # Cancel -> Apply -> Play; no action is preselected.
            space()
            wait_for(lambda: not owned(confirm_title), "close receipt after explicit Play")
        else:
            foreground(confirm, "Creator preset action dialog")
            tab_through(confirm, 1)  # Cancel -> Apply, not Play.
            space()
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
        if direct:
            foreground(handle, "fixed paired Player reveals real fog-off board")
            wait_for(rendered_board(handle, [(15, 5)], (16, 4), (3, 4), (5, 6)), "fog-off map and original scout pixels")
            keypress(0x78)  # F9 must not restore the moved normal scout.
            time.sleep(0.3)
            splash_free = rendered_board(handle, [(15, 5)], (16, 4), (3, 4), (5, 6))
            wait_for(splash_free, "fog-off map and original scout pixels after F9")
            capture_preset_player(handle, work / "preset-player-after-f9.png")
            if not splash_free():
                raise RuntimeError("Player was not showing the verified preset after evidence capture")
            keypress(0x74)
            time.sleep(0.3)
            if snapshots() != prior_checkpoint:
                raise RuntimeError("Temporary preset Play changed the existing normal checkpoint")
        if not user.PostMessageW(handle, 0x0010, 0, 0):
            raise RuntimeError("Could not close paired Player")
        wait_for(lambda: not window(game_title) and not recipe.parent.parent.exists(),
                 "paired Player exit and disposable draft cleanup")
        if (any(file.read_bytes() != expected for file, expected in unchanged.items())
                or set(library.iterdir()) != set(unchanged) - {preset, *archive_paths}
                or (snapshots() != prior_checkpoint if direct else list(profile.rglob("selection-v1-*.json")))):
            raise RuntimeError("Installed preset proof mutated fixture inputs or a checkpoint")
        if direct:
            proposed = fixture / "verify-unchanged-creator-draft.json"
            click(app, untouched_save_offset, "show original Creator draft in a fresh fixture output")
            output = wait_for(lambda: owned("另存新组合"), "installed preview's unchanged draft Save As")
            fill_save_dialog(output, proposed)
            wait_for(lambda: proposed.is_file() and proposed.stat().st_size > 0, "test-only draft comparison file")
            if (json.loads(proposed.read_bytes()) != compose.new_selection()
                    or snapshots() != prior_checkpoint
                    or any(file.read_bytes() != expected for file, expected in unchanged.items())):
                raise RuntimeError("Temporary preset Play changed original draft, vault, source or checkpoint")
            print("MIRA_GUI installed_direct_preset=cancel_no_launch exact_v2_recipe fog_off_pixels "
                  "normal_checkpoint_unchanged draft_unchanged cleanup=passed", flush=True)
        else:
            print("MIRA_GUI installed_preset=exact_routes_and_fog paired_player=explicit cleanup=passed", flush=True)
    finally:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)


if __name__ == "__main__":
    main()
