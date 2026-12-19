"""Send Windows desktop input to the optional installed launcher/creator/player.

The source Tk layout only supplies button coordinates. The actual windows and
file dialog belong to the installed binaries. No Tk .invoke() or headless game.
"""
import ctypes
import json
import os
from hashlib import sha256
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


def keypress(code):
    key(code)
    key(code, True)


def foreground(handle, stage):
    user.SetForegroundWindow(handle)
    wait_for(lambda: user.GetForegroundWindow() == handle, stage, timeout=5)
    # Let Tk complete native dialog focus restoration before traversal (#90).
    time.sleep(0.25)


def tab_hops(first, target):
    child = first
    for hops in range(1, 10):
        child = child.tk_focusNext()
        if child is target:
            return hops
    raise RuntimeError("Expected Creator target not in the source Tab order")


def tab_through(handle, hops):
    for _ in range(hops):
        keypress(0x09)
        time.sleep(0.15)
        if user.GetForegroundWindow() != handle:
            raise RuntimeError("Creator lost foreground during Tab traversal")


def space():
    key(0x20)
    time.sleep(0.08)
    key(0x20, True)


def commit_no_fog(handle):
    time.sleep(0.15)
    # Bare End only scrolls horizontally in the ttk popdown listbox.
    key(0x11)
    try:
        keypress(0x23)
    finally:
        key(0x11, True)
    keypress(0x0D)
    foreground(handle, "Creator after fog choice")


def check_draft(player, title, creator_window, offsets, temporary, profile, env, work):
    from compose_demo import new_selection
    from composer_ui import preview_args, save_new_selection

    new, fog, draft = offsets
    expected = {**new_selection(), "fog": None}
    normal_recipe = work / "normal-draft-counterpart.json"
    if error := save_new_selection(normal_recipe, expected):
        raise RuntimeError(error)
    original_recipe = sha256(normal_recipe.read_bytes()).hexdigest()

    def snapshots():
        return {file.relative_to(profile): (file.stat().st_mtime_ns, sha256(file.read_bytes()).hexdigest())
                for file in profile.rglob("selection-v1-*.json") if file.is_file()}

    def close_player(handle, stage):
        if not user.PostMessageW(handle, 0x0010, 0, 0):
            raise ctypes.WinError(ctypes.get_last_error())
        wait_for(lambda: not window(title), stage)

    if snapshots() or window(title):
        raise RuntimeError("Expected a clean isolated profile before normal Player")
    args = preview_args(None, normal_recipe, expected, paired_root=player.parent.parent)
    normal = subprocess.Popen(args, cwd=player.parent, env=env)
    try:
        handle = wait_for(lambda: window(title), "normal installed Player window")
        if process_path(handle) != player:
            raise RuntimeError("Normal installed Player identity mismatch")
        foreground(handle, "normal installed Player for F5")
        keypress(0x74)
        wait_for(snapshots, "normal installed Player writes F5 checkpoint")
        close_player(handle, "normal installed Player window closes")
        normal.wait(timeout=10)
    finally:
        if normal.poll() is None:
            normal.terminate()
            normal.wait(timeout=5)

    before = snapshots()
    if len(before) != 1 or not all((profile / name).stat().st_size > 0 for name in before):
        raise RuntimeError("Expected one nonempty checkpoint for the same normal composition")
    click(creator_window, new, "start new draft")
    click(creator_window, fog, "focus and open draft fog options")
    # Clicking the right side posts the readonly combobox popdown directly.
    commit_no_fog(creator_window)
    if window(title):
        raise RuntimeError("New composer draft implicitly launched the game")
    click(creator_window, draft, "explicitly try the unsaved draft")

    def draft_window():
        if window("另存新组合") or window("另存作品包"):
            raise RuntimeError("Draft preview unexpectedly opened a save dialog")
        return window(title)

    handle = wait_for(draft_window, "installed Player opens from unsaved draft")
    if process_path(handle) != player:
        raise RuntimeError("Draft preview did not open the same installed Player")
    recipe = wait_for(lambda: next(temporary.glob("mira-assembly-draft-*/work/draft.json"), None),
                      "live temporary draft recipe")
    if json.loads(recipe.read_bytes()) != expected:
        raise RuntimeError("Draft did not launch with the identical normal composition and fog off")
    foreground(handle, "installed draft Player for F9/F5")
    keypress(0x78)
    time.sleep(0.3)
    keypress(0x74)
    time.sleep(0.3)
    if snapshots() != before:
        raise RuntimeError("Installed draft changed the prior checkpoint")
    close_player(handle, "installed draft Player window closes")
    wait_for(lambda: not recipe.parent.parent.exists(), "owned draft recipe and directory cleaned")
    if snapshots() != before or sha256(normal_recipe.read_bytes()).hexdigest() != original_recipe:
        raise RuntimeError("Closing the installed draft changed the checkpoint or normal recipe")
    print("MIRA_GUI draft=installed_fog_off foreground_F9_F5=sent checkpoint_sha_mtime=unchanged cleanup=passed",
          flush=True)


def rendered_board(handle, wall_cells, open_cell, first, second):
    user.GetClientRect.argtypes = (W.HWND, ctypes.POINTER(W.RECT))
    user.GetDC.argtypes = (W.HWND,)
    user.GetDC.restype = W.HDC
    user.ReleaseDC.argtypes = (W.HWND, W.HDC)
    gdi = ctypes.WinDLL("gdi32", use_last_error=True)
    gdi.GetPixel.argtypes = (W.HDC, ctypes.c_int, ctypes.c_int)
    gdi.GetPixel.restype = W.DWORD

    def visible_authored_tiles():
        if user.GetForegroundWindow() != handle:
            return False
        rect = W.RECT()
        if not user.GetClientRect(handle, ctypes.byref(rect)):
            return False
        scale = min(rect.right / 960, rect.bottom / 660)
        margins = ((rect.right - 960 * scale) / 2, (rect.bottom - 660 * scale) / 2)
        desktop = user.GetDC(None)
        if not desktop:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            # Check actual pixels in the hardware-rendered client. Include the
            # adjacent open tile so a uniformly colored region cannot pass.
            samples = [*((cell, (139, 105, 84)) for cell in wall_cells),
                       (open_cell, (59, 100, 100)),
                       (first, (255, 211, 140)), (second, (165, 233, 242))]
            for (x, y), rgb in samples:
                point = W.POINT(round(margins[0] + (24 + 24 * x + 12) * scale),
                                round(margins[1] + (64 + 24 * y + 12) * scale))
                if not user.ClientToScreen(handle, ctypes.byref(point)):
                    return False
                color = gdi.GetPixel(desktop, point.x, point.y)
                if color == 0xFFFFFFFF or any(abs(((color >> (8 * c)) & 255) - wanted) > 8
                                              for c, wanted in enumerate(rgb)):
                    return False
            return True
        finally:
            user.ReleaseDC(None, desktop)

    return visible_authored_tiles


def check_installed_authored_map(player, title, creator, creator_window, offset, temporary, profile, work):
    """Use the installed dialog, then look at the real Player framebuffer."""
    wall_cells = ((5, 4), (5, 5))
    first, second = (3, 4), (10, 5)
    board = [list("." * 32) for _ in range(24)]
    for x, y in wall_cells:
        board[y][x] = "#"
    for (x, y), name in ((first, "A"), (second, "B")):
        board[y][x] = name
    original = ("\r\n".join("".join(row) for row in board) + "\r\n").encode("ascii")
    source = work / "authored field.txt"
    source.write_bytes(original)
    def snapshots():
        return {p.relative_to(profile): (p.stat().st_mtime_ns, sha256(p.read_bytes()).hexdigest())
                for p in profile.rglob("selection-v1-*.json") if p.is_file()}

    protected = snapshots()
    if len(protected) != 1 or window(title):
        raise RuntimeError("Need the earlier ordinary checkpoint and no open Player")
    click(creator_window, offset, "installed Creator authored map button")
    dialog_title = "选择本机自绘地图"
    dialog = wait_for(lambda: window(dialog_title), "installed Creator native authored map picker")
    if process_path(dialog) != creator:
        raise RuntimeError("Authored-map picker is not owned by the installed Creator executable")
    fill_save_dialog(dialog, source)
    wait_for(lambda: not window(dialog_title), "authored map picker closes")
    handle = wait_for(lambda: window(title), "installed paired Player displays authored map")
    if process_path(handle) != player:
        raise RuntimeError("Authored map did not open the same installed Player")
    recipe = wait_for(lambda: next(temporary.glob("mira-assembly-draft-*/work/draft.json"), None),
                      "live volatile authored map recipe")
    if json.loads(recipe.read_bytes())["fog"] is not None:
        raise RuntimeError("Authored map did not keep the explicitly selected no-fog component")

    visible_authored_tiles = rendered_board(handle, wall_cells, (6, 4), first, second)
    foreground(handle, "installed authored field paints its exact visible tiles")
    wait_for(visible_authored_tiles, "authored walls, open tile and both actual scouts rendered", timeout=8)
    keypress(0x78)  # F9 – should not move the authored scouts to old checkpoint cells.
    time.sleep(0.3)
    keypress(0x74)  # F5 – should not write or replace any checkpoint.
    time.sleep(0.3)
    wait_for(visible_authored_tiles, "F9/F5 leave authored scout and terrain pixels unchanged", timeout=4)
    if not user.PostMessageW(handle, 0x0010, 0, 0):
        raise ctypes.WinError(ctypes.get_last_error())
    wait_for(lambda: not window(title) and not recipe.parent.parent.exists(), "authored Player and draft close")
    if source.read_bytes() != original or snapshots() != protected:
        raise RuntimeError("Authored preview changed the original map or a checkpoint")
    print("MIRA_GUI authored_map=installed native_picker=creator owned_player=verified "
          "walls_floor_and_spawns=rendered F9_F5=unchanged cleanup=passed", flush=True)


def check_installed_hosted_editor(creator, player, player_title, composer, offsets, temporary, profile, work, env):
    from compose_demo import new_selection
    from composer_ui import preview_args, save_new_selection
    from field_work_data import FieldWork, SUFFIX

    def snapshots():
        return {p.relative_to(profile): (p.stat().st_mtime_ns, sha256(p.read_bytes()).hexdigest())
                for p in profile.rglob("selection-v1-*.json") if p.is_file()}
    def request_close(handle):
        if not user.PostMessageW(handle, 0x0010, 0, 0):
            raise ctypes.WinError(ctypes.get_last_error())

    def owned(title):
        dialog = wait_for(lambda: window(title), title)
        if process_path(dialog) != creator:
            raise RuntimeError("Hosted editor window has the wrong owner")
        return dialog

    def cancel_dialog(title):
        dialog = owned(title)
        foreground(dialog, title)
        keypress(0x1B)
        wait_for(lambda: not window(title), "cancel " + title)

    def confirm_dialog(title):
        dialog = owned(title)
        user.GetDlgItem.argtypes = (W.HWND, ctypes.c_int)
        user.GetDlgItem.restype = W.HWND
        user.GetWindowRect.argtypes = (W.HWND, ctypes.POINTER(W.RECT))
        ok = user.GetDlgItem(dialog, 1)
        rect = W.RECT()
        pointer = W.POINT(0, 0)
        if not ok or not user.GetWindowRect(ok, ctypes.byref(rect)) or not user.ClientToScreen(dialog, ctypes.byref(pointer)):
            raise RuntimeError("Cannot locate the native OK control")
        click(dialog, ((rect.left + rect.right) // 2 - pointer.x,
                       (rect.top + rect.bottom) // 2 - pointer.y), title + " OK")
        wait_for(lambda: not window(title), "confirm " + title)

    edit, source_size, blank, first_wall, second_wall, fog, save, play, composer_fog, open_work, save_work, play_work = offsets
    foreground(composer, "installed Edit Map")
    user.GetClientRect.argtypes = (W.HWND, ctypes.POINTER(W.RECT))
    user.WindowFromPoint.argtypes = (W.POINT,)
    user.WindowFromPoint.restype = W.HWND
    user.GetAncestor.argtypes = (W.HWND, W.UINT)
    user.GetAncestor.restype = W.HWND
    area, pointer = W.RECT(), W.POINT(*edit)
    in_client = (user.GetClientRect(composer, ctypes.byref(area))
                 and 0 <= pointer.x < area.right and 0 <= pointer.y < area.bottom)
    hit = (in_client and user.ClientToScreen(composer, ctypes.byref(pointer))
           and user.GetAncestor(user.WindowFromPoint(pointer), 2) == composer)
    print(f"MIRA_GUI hosted_open source_client={source_size[0]}x{source_size[1]} "
          f"installed_client={area.right}x{area.bottom} offset={edit} client_hit={int(bool(hit))}",
          flush=True)
    if not hit:
        raise RuntimeError("The calibrated Edit Map pointer missed the installed Creator client")
    click(composer, edit, "installed Edit Map")
    editor_title = "Assembly · 自制地图"
    editor = owned(editor_title)
    if editor == composer or window(player_title):
        raise RuntimeError("Opening editor changed the main window or auto-played")

    click(editor, blank, "installed New Blank Map")
    click(editor, first_wall, "paint one wall on the blank map")
    source = work / "painted on installed Creator.txt"
    click(editor, save, "installed Save Map As")
    fill_save_dialog(owned("另存纯文本地图"), source)
    wait_for(lambda: source.is_file() and not window("另存纯文本地图"), "painted file saved")
    before = source.read_bytes()
    scene = [list("." * 32) for _ in range(24)]
    scene[4][4], scene[4][24], scene[5][5] = "A", "B", "#"
    expected = ("\n".join("".join(row) for row in scene) + "\n").encode("ascii")
    if before != expected:
        raise RuntimeError("Saved map did not consist of blank terrain, two spawns, and exactly the painted wall")

    click(editor, fog, "installed hosted fog selector")
    commit_no_fog(editor)
    click(editor, play, "installed Play Saved Map")
    handle = wait_for(lambda: window(player_title), "installed Player from hosted editor")
    if process_path(handle) != player:
        raise RuntimeError("Hosted editor did not open the paired Player")
    recipe = wait_for(lambda: next(temporary.glob("mira-assembly-draft-*/work/draft.json"), None),
                      "hosted editor volatile recipe")
    if json.loads(recipe.read_bytes())["fog"] is not None:
        raise RuntimeError("Hosted editor did not pass the selected fog option")
    visible = rendered_board(handle, ((5, 5),), (6, 5), (4, 4), (24, 4))
    foreground(handle, "hosted map Player")
    wait_for(visible, "painted wall and both scouts in real paired Player")
    request_close(handle)
    wait_for(lambda: not window(player_title) and not recipe.parent.parent.exists(), "hosted preview cleanup")

    click(editor, second_wall, "dirty hosted editor")
    click(composer, composer_fog, "dirty Creator composition")
    commit_no_fog(composer)
    map_warning = "丢弃草稿？"
    composition_warning = "放弃未保存的改动？"
    request_close(composer)
    cancel_dialog(map_warning)
    if window(editor_title) != editor or not user.IsWindowVisible(composer):
        raise RuntimeError("Cancelling the map prompt closed an editor or composition")
    request_close(composer)
    confirm_dialog(map_warning)
    cancel_dialog(composition_warning)
    if window(editor_title) != editor or not user.IsWindowVisible(composer) or source.read_bytes() != before:
        raise RuntimeError("Cancelling the composition prompt closed a window or changed the saved map")
    # A repeated close still asks about the dirty map; the first confirmation
    # was a preflight only and did not discard edits before the second veto.
    request_close(composer)
    cancel_dialog(map_warning)
    if tuple(profile.rglob("selection-v1-*.json")):
        raise RuntimeError("Hosted draft unexpectedly wrote a checkpoint")
    print("MIRA_GUI hosted_editor=installed drawn=exact saved=exact paired_player=rendered "
          "editor_veto=preserved composer_veto=preserved", flush=True)

    checkpoint_recipe = work / "field-normal-profile-seed.json"
    config = dict(new_selection(), routes="external", fog=None)
    if error := save_new_selection(checkpoint_recipe, config):
        raise RuntimeError(error)
    normal = subprocess.Popen(preview_args(None, checkpoint_recipe, config, paired_root=player.parent.parent),
                              env=env, cwd=player.parent)
    try:
        handle = wait_for(lambda: window(player_title), "ordinary paired Player seeds a checkpoint")
        if process_path(handle) != player:
            raise RuntimeError("Ordinary checkpoint seed has wrong EXE")
        foreground(handle, "normal paired Player")
        keypress(0x74)
        protected = wait_for(snapshots, "ordinary F5 writes a checkpoint")
        request_close(handle)
        normal.wait(timeout=10)
    finally:
        if normal.poll() is None:
            normal.terminate()
            normal.wait(timeout=5)
    wait_for(lambda: not window(player_title), "ordinary seed window closes")

    a, b = work / ("A" + SUFFIX), work / ("B" + SUFFIX)
    original = FieldWork(expected, "external", "none", None)
    a.write_bytes(original.payload())
    click(editor, open_work, "open cold-authored A in installed Creator")
    fill_save_dialog(owned("打开地图或场地作品"), a)
    wait_for(lambda: not window("打开地图或场地作品"), "received A picker closed")
    confirm_dialog(map_warning)  # Existing dirty TXT is not silently discarded.
    click(editor, second_wall, "paint wall in the received work")
    click(editor, save_work, "save received work as B")
    fill_save_dialog(owned("另存派生场地作品"), b)
    wait_for(lambda: b.is_file() and not window("另存派生场地作品"), "B work saved as a new file")
    scene[5][6] = "#"
    expected_b = ("\n".join("".join(row) for row in scene) + "\n").encode("ascii")
    derived = FieldWork(expected_b, "external", "none", original.fingerprint)
    if a.read_bytes() != original.payload() or b.read_bytes() != derived.payload() or window(player_title):
        raise RuntimeError("A/B bytes or lineage were incorrect, or Save As auto-played")
    click(editor, play_work, "play exact B using the installed companion")
    handle = wait_for(lambda: window(player_title), "installed Player opens B")
    if process_path(handle) != player:
        raise RuntimeError("Field work did not use bundled Player")
    b_recipe = wait_for(lambda: next(temporary.glob("mira-assembly-draft-*/work/draft.json"), None),
                        "exact B volatile recipe")
    value = json.loads(b_recipe.read_bytes())
    if value["routes"] != "external" or value["fog"] is not None:
        raise RuntimeError("Expected exact B bundled room providers")
    foreground(handle, "installed Player showing B")
    rendered = rendered_board(handle, ((5, 5), (6, 5)), (7, 5), (4, 4), (24, 4))
    wait_for(rendered, "both derivative wall pixels and exact starts")
    keypress(0x78)
    time.sleep(0.3)
    keypress(0x74)
    time.sleep(0.3)
    wait_for(rendered, "F9/F5 preserve B rendered scene")
    request_close(handle)
    wait_for(lambda: not window(player_title) and not b_recipe.parent.parent.exists(),
             "exact B preview closes and cleans up")
    if snapshots() != protected or a.read_bytes() != original.payload() or b.read_bytes() != derived.payload():
        raise RuntimeError("Exact B preview changed A, B or a checkpoint")
    print("MIRA_GUI installed_field_work=passed parent=exact A=unchanged B=rendered "
          "F9_F5=unchanged cleanup=passed", flush=True)


def check_lane(lane):
    if lane == "preset":
        from creator_preset_smoke import main as check_preset

        check_preset(direct=True)
        return
    from desktop.app import load_catalog, make_window
    repo = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(repo / "experiments/assembly/tools"))
    from composer_ui import Composer, NO_FOG
    from creator_work_fixture import create_source, prepare_recipient, recipient_loaded
    import tkinter as tk

    install, work = map(lambda name: Path(name).resolve(), sys.argv[1:3])
    launcher = install / "FrontierHub.exe"
    creator = install / "_internal/creator/MIRA-Composer.exe"
    player = creator.parent / "_internal/assembly-player/MIRA-Assembly.exe"
    launcher_title = "MIRA · 应用库"
    creator_title = "MIRA · 组装实验"
    player_title = "MIRA Assembly Field"
    source = create_source(work)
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

    # The installed entry supplies the editor factory on every lane. Rehearse
    # the same controls, even if this lane never opens the map editor.
    sys.path.insert(0, str(repo / "examples/assembly-authored-field"))
    from hosted_field_editor import open_hosted_field_editor
    from edit_authored_field import CELL
    root = tk.Tk()
    layout = Composer(root, paired_root=creator.parent / "_internal", allow_library_choice=True,
                      field_editor_factory=open_hosted_field_editor)
    sample_offset = button_offset(root, layout.sample_button)
    sample_bounds = root.winfo_width(), root.winfo_height()
    source_pointer = root.winfo_containing(root.winfo_rootx() + sample_offset[0],
                                          root.winfo_rooty() + sample_offset[1])
    if lane == "sample" and source_pointer is not layout.sample_button:
        raise RuntimeError("The calibrated pointer does not hit the sample button in the equivalent source layout")
    open_package_offset = button_offset(root, layout.open_button)
    if lane == "home-field":
        from field_work_data import FieldWork, SUFFIX
        from hosted_field_editor import read_bundled_field

        received = work / ("received-public-fixture" + SUFFIX)
        expected = FieldWork(read_bundled_field(), "external", "none", None).payload()
        received.write_bytes(expected)
        hx, hy = open_package_offset
        if root.winfo_containing(root.winfo_rootx() + hx, root.winfo_rooty() + hy) is not layout.open_button:
            raise RuntimeError("Calibration missed Creator home Open")
        editor = layout._open_field_editor()
        editor.open_board_path(received)
        if editor.play_work_button.instate(["disabled"]):
            raise RuntimeError("Public field fixture did not load in source rehearsal")
        child = editor.winfo_toplevel()
        play_home_field = button_offset(child, editor.play_work_button)
        hx, hy = play_home_field
        if child.winfo_containing(child.winfo_rootx() + hx, child.winfo_rooty() + hy) is not editor.play_work_button:
            raise RuntimeError("Calibration missed field Play")
        child.destroy()
    new_offset = button_offset(root, layout.new_button)
    fog_x, fog_y = button_offset(root, layout.fog)
    fog_offset = (fog_x + layout.fog.winfo_width() // 2 - 8, fog_y)
    initial_fog = layout.fog.current()
    if lane == "hosted":
        # Installed Creator is still on the untouched first screen when its
        # Edit Map button is clicked. A dirty draft changes the details height.
        edit = button_offset(root, layout.edit_map_button)
        edit_source_size = root.winfo_width(), root.winfo_height()
        source_hit = root.winfo_containing(root.winfo_rootx() + edit[0], root.winfo_rooty() + edit[1])
        if source_hit is not layout.edit_map_button:
            raise RuntimeError("The clean-source pointer does not hit the Edit Map button")
    layout.fog.current(len(layout.fog["values"]) - 1)
    layout.fog.event_generate("<<ComboboxSelected>>")
    draft_offset = button_offset(root, layout.draft_play_button)
    authored_offset = button_offset(root, layout.authored_map_button)
    hosted_offsets = None
    if lane == "hosted":
        from tkinter import ttk
        layout._open_field_editor()  # Geometry only; installed lane uses the real pointer.
        editor = layout._field_editor
        child = editor.winfo_toplevel()
        clear = button_offset(child, editor.new_blank_button)
        canvas_x = editor.canvas.winfo_rootx() - child.winfo_rootx()
        canvas_y = editor.canvas.winfo_rooty() - child.winfo_rooty()
        walls = ((canvas_x + 5 * CELL + CELL // 2, canvas_y + 5 * CELL + CELL // 2),
                 (canvas_x + 6 * CELL + CELL // 2, canvas_y + 5 * CELL + CELL // 2))
        fog_field = next(widget for widget in editor.copy_play_button.master.winfo_children()
                         if isinstance(widget, ttk.Combobox) and str(widget["textvariable"]) == str(editor.fog))
        fog_pos = button_offset(child, fog_field)
        fog_pos = (fog_pos[0] + fog_field.winfo_width() // 2 - 8, fog_pos[1])
        hosted_offsets = (edit, edit_source_size, clear, *walls, fog_pos, button_offset(child, editor.save_button),
                          button_offset(child, editor.play_button), fog_offset, button_offset(child, editor.open_button),
                          button_offset(child, editor.save_work_button), button_offset(child, editor.play_work_button))
        child.destroy()
    # Geometry-only source rehearsal must not leave a dirty Tk editor and
    # block on its real discard modal before the installed test has begun.
    layout.fog.current(initial_fog)
    layout.fog.event_generate("<<ComboboxSelected>>")
    if layout._draft_state() != layout._clean_draft:
        raise RuntimeError("Source geometry rehearsal did not restore the initial clean draft")
    if not layout._open_package(source.package):
        raise RuntimeError("Source Tk could not calibrate the loaded fixture")
    before_status = layout.status.get()
    before_offset = button_offset(root, layout.save_button)
    open_to_play = tab_hops(layout.open_button, layout.play_button)
    layout.fog.current(len(layout.fog["values"]) - 1)
    layout.fog.event_generate("<<ComboboxSelected>>")
    after_offset = button_offset(root, layout.save_button)
    if layout.fog.get() != NO_FOG or layout.status.get() == before_status \
            or not layout.status.get().startswith("改动未保存"):
        raise RuntimeError("Source Tk did not enter the unsaved fog-edited state")
    open_to_fog = tab_hops(layout.open_button, layout.fog)
    fog_to_save = tab_hops(layout.fog, layout.save_button)
    print(f"MIRA_GUI work_source_geometry old_save={before_offset} edited_save={after_offset} "
          f"open_to_fog={open_to_fog} fog_to_save={fog_to_save}", flush=True)
    # Separate bounds/hit evidence at the earlier compact Creator dimensions.
    root.geometry("481x519")
    root.update()
    bx, by = button_offset(root, layout.authored_map_button)
    hit = root.winfo_containing(root.winfo_rootx() + bx, root.winfo_rooty() + by)
    if not (0 <= bx < root.winfo_width() and 0 <= by < root.winfo_height()) or hit is not layout.authored_map_button:
        raise RuntimeError("Compact Creator did not expose the actual authored map button")
    print("MIRA_GUI authored_button=hit window=481x519", flush=True)
    root.destroy()

    destination = work / "B.mira-assembly.zip"
    profile = work / "creator-profile"
    temporary = work / "creator-temp"
    profile.mkdir()
    temporary.mkdir()

    def isolated(profile_dir, temporary_dir):
        return {**os.environ, "APPDATA": str(profile_dir), "LOCALAPPDATA": str(profile_dir),
                "TEMP": str(temporary_dir), "TMP": str(temporary_dir)}

    process = subprocess.Popen([str(launcher)], cwd=install, env=isolated(profile, temporary))
    recipient_process = None
    try:
        main_window = wait_for(lambda: window(launcher_title), "installed launcher window")
        if process_path(main_window) != launcher or window(creator_title) or window(player_title):
            raise RuntimeError("Unexpected launcher identity or implicit launch")
        click(main_window, open_offset, "launcher first-run destination button")
        composer_window = wait_for(lambda: window(creator_title), "installed Composer after launcher click")
        if process_path(composer_window) != creator or window(player_title):
            raise RuntimeError("Unexpected Composer identity or implicit game launch")
        print("MIRA_GUI creator=installed visible_pointer_click=passed", flush=True)
        if lane == "home-field":
            user.WindowFromPoint.argtypes = (W.POINT,)
            user.WindowFromPoint.restype = W.HWND
            user.GetAncestor.argtypes = (W.HWND, W.UINT)
            user.GetAncestor.restype = W.HWND

            def click_owned(handle, offset, label):
                foreground(handle, label)
                point = W.POINT(*offset)
                if (not user.ClientToScreen(handle, ctypes.byref(point))
                        or user.GetAncestor(user.WindowFromPoint(point), 2) != handle):
                    raise RuntimeError("Calibrated native action missed: " + label)
                click(handle, offset, label)

            open_title = "打开组合或作品包"
            editor_title = "Assembly · 自制地图"
            click_owned(composer_window, open_package_offset, "Creator home open")
            dialog = wait_for(lambda: window(open_title), "one Creator home picker")
            if process_path(dialog) != creator or window(editor_title):
                raise RuntimeError("Wrong native picker owner")
            fill_save_dialog(dialog, received)
            editor_handle = wait_for(lambda: window(editor_title), "received work opens in installed editor")
            until = time.monotonic() + 1.4
            while time.monotonic() < until:
                if (process_path(editor_handle) != creator or window(open_title)
                        or window("打开地图或场地作品") or window(player_title)):
                    raise RuntimeError("Opening received work showed a second picker or implicitly launched")
                time.sleep(0.1)
            print("MIRA_CREATOR_HOME_FIELD one_picker=1 installed_field_editor=1 autoplay=0", flush=True)
            click_owned(editor_handle, play_home_field, "explicit field work Play")
            handle = wait_for(lambda: window(player_title), "explicit Play opens paired installed Player")
            if process_path(handle) != player or received.read_bytes() != expected:
                raise RuntimeError("Wrong Player binary or received work changed")
            if not user.PostMessageW(handle, 0x0010, 0, 0):
                raise ctypes.WinError(ctypes.get_last_error())
            wait_for(lambda: not window(player_title), "received field Player closes")
            print("MIRA_CREATOR_HOME_FIELD explicit_play=1 paired_player=1 source_unchanged=1", flush=True)
            return

        if lane == "sample":
            def sample_window():
                if window("另存新组合"):
                    raise RuntimeError("Try sample opened the native Save As dialog")
                return window(player_title)

            sample_start_files = set(profile.rglob("*.json"))
            stage = "installed Creator sample button"
            foreground(composer_window, stage)
            user.GetClientRect.argtypes = (W.HWND, ctypes.POINTER(W.RECT))
            user.WindowFromPoint.argtypes = (W.POINT,)
            user.WindowFromPoint.restype = W.HWND
            user.GetAncestor.argtypes = (W.HWND, W.UINT)
            user.GetAncestor.restype = W.HWND
            area, pointer = W.RECT(), W.POINT(*sample_offset)
            in_client = (user.GetClientRect(composer_window, ctypes.byref(area))
                         and 0 <= pointer.x < area.right and 0 <= pointer.y < area.bottom)
            hit = (in_client and user.ClientToScreen(composer_window, ctypes.byref(pointer))
                   and user.GetAncestor(user.WindowFromPoint(pointer), 2) == composer_window)
            print(f"MIRA_GUI sample_click source_client={sample_bounds[0]}x{sample_bounds[1]} "
                  f"installed_client={area.right}x{area.bottom} "
                  f"source_button_hit={int(source_pointer is layout.sample_button)} client_hit={int(bool(hit))}",
                  flush=True)
            if not hit:
                raise RuntimeError("The calibrated sample pointer missed the installed Creator client")
            click(composer_window, sample_offset, stage)
            sample = wait_for(sample_window, "installed sample window without a save dialog")
            if process_path(sample) != player or destination.exists():
                raise RuntimeError("Unexpected sample identity or composition save")
            print("MIRA_GUI sample_child=verified_installed_player", flush=True)
            if not user.PostMessageW(sample, 0x0010, 0, 0):  # WM_CLOSE
                raise ctypes.WinError(ctypes.get_last_error())
            wait_for(lambda: not sample_window(), "sample window closes", timeout=8)
            if destination.exists() or set(profile.rglob("*.json")) != sample_start_files:
                raise RuntimeError("Try sample created a composition or profile JSON")
            print("MIRA_GUI sample=installed visible_pointer_click=passed save_dialog=not_seen new_json=none", flush=True)
            return

        if lane == "authored":
            check_draft(player, player_title, composer_window, (new_offset, fog_offset, draft_offset),
                        temporary, profile, isolated(profile, temporary), work)
            check_installed_authored_map(player, player_title, creator, composer_window, authored_offset,
                                         temporary, profile, work)
            return

        if lane == "hosted":
            check_installed_hosted_editor(creator, player, player_title, composer_window,
                                          hosted_offsets, temporary, profile, work, isolated(profile, temporary))
            return

        open_title = "打开组合或作品包"
        save_title = "另存作品包"

        def dialog(title):
            found = wait_for(lambda: window(title), "native " + title)
            if process_path(found) != creator:
                raise RuntimeError("Unexpected Creator dialog owner")
            return found

        def assert_unsaved(stage):
            if (destination.exists() or window(player_title)
                    or sha256(source.package.read_bytes()).hexdigest() != source.fingerprint):
                raise RuntimeError("Unexpected write or launch at " + stage)

        user.GetClientRect.argtypes = (W.HWND, ctypes.POINTER(W.RECT))
        user.WindowFromPoint.argtypes = (W.POINT,)
        user.WindowFromPoint.restype = W.HWND
        user.GetAncestor.argtypes = (W.HWND, W.UINT)
        user.GetAncestor.restype = W.HWND
        enum_callback = ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
        user.EnumWindows.argtypes = (enum_callback, W.LPARAM)
        user.GetClassNameW.argtypes = (W.HWND, W.LPWSTR, ctypes.c_int)
        user.GetWindowTextW.argtypes = (W.HWND, W.LPWSTR, ctypes.c_int)
        owner_pid = W.DWORD()
        user.GetWindowThreadProcessId(composer_window, ctypes.byref(owner_pid))

        def owned_windows():
            result = {}
            @enum_callback
            def visit(handle, _):
                pid = W.DWORD()
                user.GetWindowThreadProcessId(handle, ctypes.byref(pid))
                if pid.value == owner_pid.value and user.IsWindowVisible(handle):
                    name = ctypes.create_unicode_buffer(128)
                    title = ctypes.create_unicode_buffer(128)
                    user.GetClassNameW(handle, name, len(name))
                    user.GetWindowTextW(handle, title, len(title))
                    kind = {open_title: "open_work", save_title: "save_work",
                            "另存新组合": "save_json"}.get(title.value, "other")
                    result[handle] = (name.value, kind)
                return True
            user.EnumWindows(visit, 0)
            return result

        def checked_work_click(offset, stage):
            foreground(composer_window, stage)
            area, point = W.RECT(), W.POINT(*offset)
            in_client = (user.GetClientRect(composer_window, ctypes.byref(area))
                         and 0 <= point.x < area.right and 0 <= point.y < area.bottom)
            hit = (in_client and user.ClientToScreen(composer_window, ctypes.byref(point))
                   and user.GetAncestor(user.WindowFromPoint(point), 2) == composer_window)
            print(f"MIRA_GUI work_click stage={stage} client={area.right}x{area.bottom} "
                  f"offset={offset} client_hit={bool(hit)}", flush=True)
            if not hit:
                raise RuntimeError("Calibrated click did not hit the installed Creator client")
            click(composer_window, offset, stage)

        checked_work_click(open_package_offset, "open_work")
        fill_save_dialog(dialog(open_title), source.package)
        wait_for(lambda: not window(open_title), "native open work picker closes")
        imported = wait_for(lambda: next(temporary.glob("mira-assembly-work-*/work/composition.json"), None),
                            "installed sender imports controlled A")
        if json.loads(imported.read_bytes()) != source.recipe:
            raise RuntimeError("Installed sender did not unpack the exact source recipe")
        foreground(composer_window, "sender foreground after Open")
        before_popup = set(owned_windows())
        checked_work_click(fog_offset, "open_work_fog")
        popup = wait_for(
            lambda: next((handle for handle, (kind, _) in owned_windows().items()
                          if handle not in before_popup and kind in ("TkTopLevel", "TkChild")), None),
            "installed work fog list becomes visible")
        print("MIRA_GUI work_package=owned_fog_popup_visible", flush=True)
        key(0x11)
        try:
            keypress(0x23)
        finally:
            key(0x11, True)
        time.sleep(0.25)
        keypress(0x0D)
        wait_for(lambda: popup not in owned_windows(), "installed work fog list closes after selection")
        foreground(composer_window, "sender foreground after fog edit")
        assert_unsaved("fog edit")

        def open_save_dialog():
            checked_work_click(after_offset, "open_save_as")
            try:
                return dialog(save_title)
            except RuntimeError:
                print("MIRA_GUI work_dialog_kinds=" + repr(sorted(owned_windows().values())), flush=True)
                raise

        saver = open_save_dialog()
        print("MIRA_GUI work_package=pointer_save_dialog_owned_by_creator", flush=True)

        foreground(saver, "Save As before cancel")
        keypress(0x1B)
        wait_for(lambda: not window(save_title), "cancel native package Save As")
        foreground(composer_window, "sender foreground after cancelled save")
        assert_unsaved("cancelled save")
        print("MIRA_GUI work_package=cancel_kept_draft_unsaved", flush=True)

        fill_save_dialog(open_save_dialog(), source.package)
        wait_for(lambda: not window(save_title), "attempt overwrite of isolated source returns")
        foreground(composer_window, "sender foreground after attempting existing path")
        assert_unsaved("existing source path")
        print("MIRA_GUI work_package=existing_source_preserved", flush=True)

        fill_save_dialog(open_save_dialog(), destination)
        wait_for(destination.is_file, "explicit B package Save As")
        wait_for(lambda: not window(save_title), "successful B save dialog closes")
        if window(player_title):
            raise RuntimeError("Saving a composition launched the game")
        handoff = prepare_recipient(source, destination, work)
        print("MIRA_GUI work_package=explicit_fog_edit_saved parent_fingerprint=passed", flush=True)

        if not user.PostMessageW(composer_window, 0x0010, 0, 0):
            raise ctypes.WinError(ctypes.get_last_error())
        wait_for(lambda: not window(creator_title), "sender Creator closes")
        recipient_process = subprocess.Popen([str(creator)], cwd=handoff.package.parent,
                                             env=isolated(handoff.profile, handoff.temp))
        cold = wait_for(lambda: window(creator_title), "cold recipient Creator")
        if process_path(cold) != creator:
            raise RuntimeError("Unexpected recipient executable identity")
        click(cold, open_package_offset, "cold recipient opens single work file")
        fill_save_dialog(dialog(open_title), handoff.package)
        wait_for(lambda: recipient_loaded(handoff), "cold recipient imports exact B alone")
        if window(player_title):
            raise RuntimeError("Receiving the work unexpectedly launched the game")
        print("MIRA_GUI work_package=cold_installed_recipient_opened_exact_B", flush=True)
        foreground(cold, "recipient foreground after opening B")
        tab_through(cold, open_to_play)
        space()
        cold_player = wait_for(lambda: window(player_title), "recipient chooses Play on received B")
        if (process_path(cold_player) != player or not recipient_loaded(handoff)
                or sha256(handoff.package.read_bytes()).hexdigest() != handoff.fingerprint):
            raise RuntimeError("Cold recipient did not open the paired Player for unchanged B")
        if not user.PostMessageW(cold_player, 0x0010, 0, 0):
            raise ctypes.WinError(ctypes.get_last_error())
        wait_for(lambda: not window(player_title), "cold recipient Player closes")
        print("MIRA_GUI work_package=cold_installed_recipient_played_exact_B", flush=True)
    finally:
        # This is an isolated disposable runner and the PID is only ours.
        for owned in (recipient_process, process):
            if owned is not None and owned.poll() is None:
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(owned.pid)],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)


LANES = ("home-field",)  # Test-only exact installer proof, not for merge.


def main():
    if len(sys.argv) == 4 and sys.argv[3] in LANES:
        check_lane(sys.argv[3])
        return

    install, work = map(lambda name: Path(name).resolve(), sys.argv[1:3])
    # Each lane's original UTF-8 file is the evidence. The parent process must
    # not abort the remaining lanes when echoing a localized failure to CI.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    results = {}
    for lane in LANES:
        lane_root = work / ("creator-visible-" + lane)
        lane_root.mkdir()
        home = lane_root / "source-home"
        scratch = lane_root / "source-temp"
        home.mkdir()
        scratch.mkdir()
        env = {**os.environ, "APPDATA": str(home), "LOCALAPPDATA": str(home),
               "TEMP": str(scratch), "TMP": str(scratch)}
        print(f"MIRA_GUI_LANE lane={lane} stage=start", flush=True)
        with (work / ("creator-lane-" + lane + ".log")).open("wb") as lane_log:
            child = subprocess.Popen(
                [sys.executable, "-u", str(Path(__file__).resolve()), str(install), str(lane_root), lane],
                env={**env, "PYTHONIOENCODING": "utf-8"}, stdout=lane_log, stderr=subprocess.STDOUT)
            try:
                results[lane] = child.wait(timeout=110)
            except subprocess.TimeoutExpired:
                results[lane] = "timeout"
                # This disposable job owns the harness child and its GUI tree.
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(child.pid)],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
                               timeout=10)
                child.wait(timeout=10)
        print((work / ("creator-lane-" + lane + ".log")).read_text(
            encoding="utf-8", errors="replace"), end="", flush=True)
        print(f"MIRA_GUI_LANE lane={lane} result={results[lane]}", flush=True)
    if any(result != 0 for result in results.values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
