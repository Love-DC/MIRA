"""Run once against an existing installed Windows Creator edition; never build/install it.

Usage: python packaging/windows/creator_field_chain_smoke.py INSTALL_DIR NEW_WORK_DIR
Requires a visible Windows desktop, repo checkout for coordinate calibration, and
the caller's exact already-installed Creator/Player. Evidence comes from the binaries.
"""
from contextlib import contextmanager
import ctypes
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from ctypes import wintypes as W

from creator_visible_smoke import (button_offset, click, commit_no_fog, fill_save_dialog, foreground,
                                   key, kernel, keypress, process_path, rendered_board, user, wait_for, window)

CREATOR = "MIRA · 组装实验"
EDITOR = "Assembly · 自制地图"
PLAYER = "MIRA Assembly Field"
OPEN = "打开地图或场地作品"
NEW = "保存新场地作品"
DERIVE = "另存派生场地作品"
DISCARD = "丢弃草稿？"


def owned(title, exe):
    handle = wait_for(lambda: window(title), title)
    if process_path(handle) != exe:
        raise RuntimeError("Unexpected installed window owner: " + title)
    return handle


def checked_click(handle, offset, stage):
    foreground(handle, stage)
    user.WindowFromPoint.argtypes = (W.POINT,)
    user.WindowFromPoint.restype = W.HWND
    user.GetAncestor.argtypes = (W.HWND, W.UINT)
    user.GetAncestor.restype = W.HWND
    point = W.POINT(*offset)
    if not user.ClientToScreen(handle, ctypes.byref(point)):
        raise ctypes.WinError(ctypes.get_last_error())
    if user.GetAncestor(user.WindowFromPoint(point), 2) != handle:
        print("MIRA_FIELD_CHAIN cold_target=window_miss", flush=True)
        raise RuntimeError("Cold recipient input point is outside the editor")
    click(handle, offset, stage)


def recipient_derive_dialog(creator, editor):
    # Classify only known application-owned dialogs, never print a native title.
    # A closed picker alone does not establish that the editor bound the work.
    def observed():
        for kind, title in (("derived", DERIVE), ("new_work", NEW), ("discard_prompt", DISCARD)):
            handle = window(title)
            if handle and process_path(handle) == creator:
                return kind, handle
        return None

    try:
        kind, handle = wait_for(observed, "cold editor native Save As state")
    except RuntimeError:
        active = user.GetForegroundWindow()
        editor_active = active == editor
        try:
            creator_active = bool(active) and process_path(active) == creator
        except OSError:
            creator_active = False
        focus = "editor" if editor_active else "creator_other" if creator_active else "other"
        print("MIRA_FIELD_CHAIN cold_dialog=none cold_focus=" + focus, flush=True)
        raise
    print("MIRA_FIELD_CHAIN cold_dialog=" + kind, flush=True)
    if kind != "derived":
        raise RuntimeError("Cold editor did not bind the received work: " + kind)
    return handle


def received_board_ready(editor, samples):
    """Read fixed public fixture colors; a dismissed picker is not load evidence."""
    user.GetDC.argtypes, user.GetDC.restype = (W.HWND,), W.HDC
    user.ReleaseDC.argtypes = (W.HWND, W.HDC)
    gdi = ctypes.WinDLL("gdi32", use_last_error=True)
    gdi.GetPixel.argtypes = (W.HDC, ctypes.c_int, ctypes.c_int)
    gdi.GetPixel.restype = W.DWORD

    def ready():
        if user.GetForegroundWindow() != editor:
            return False
        desktop = user.GetDC(None)
        if not desktop:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            for x, y, expected in samples:
                point = W.POINT(x, y)
                if not user.ClientToScreen(editor, ctypes.byref(point)):
                    return False
                color = gdi.GetPixel(desktop, point.x, point.y)
                if color == 0xFFFFFFFF or any(
                        abs(((color >> shift) & 255) - ((expected >> shift) & 255)) > 5
                        for shift in (0, 8, 16)):
                    return False
            return True
        finally:
            user.ReleaseDC(None, desktop)

    return ready


def close(handle, title):
    if not user.PostMessageW(handle, 0x0010, 0, 0):
        raise ctypes.WinError(ctypes.get_last_error())
    wait_for(lambda: not window(title), title + " closed")


def choose(creator, editor, offset, title, path, *, save_phase=None):
    click(editor, offset, title)
    fill_save_dialog(owned(title, creator), path)
    if save_phase is None:
        wait_for(lambda: not window(title), title + " closed")
        return

    def finished():
        return not window(title) and path.is_file() and path.stat().st_size > 0

    try:
        wait_for(finished, save_phase + " exact nonempty fixture file", timeout=12)
    except RuntimeError:
        siblings = tuple(path.parent.iterdir())
        print(f"MIRA_FIELD_CHAIN stage={save_phase} dialog_open={int(bool(window(title)))} "
              f"exact_is_file={int(path.is_file())} directories={sum(x.is_dir() for x in siblings)} "
              f"files={sum(x.is_file() for x in siblings)} "
              f"matching_prefix={sum(x.is_file() and x.name.startswith(path.name) for x in siblings)}",
              flush=True)
        raise


def point(handle, x, y):
    user.GetClientRect.argtypes = (W.HWND, ctypes.POINTER(W.RECT))
    rect = W.RECT()
    if not user.GetClientRect(handle, ctypes.byref(rect)):
        raise ctypes.WinError(ctypes.get_last_error())
    scale = min(rect.right / 960, rect.bottom / 660)
    return W.POINT(round((rect.right - 960 * scale) / 2 + x * scale),
                   round((rect.bottom - 660 * scale) / 2 + y * scale))


def pointer(handle, x, y):
    pos = point(handle, x, y)
    if not user.ClientToScreen(handle, ctypes.byref(pos)) or not user.SetCursorPos(pos.x, pos.y):
        raise ctypes.WinError(ctypes.get_last_error())


class ProcessEntry(ctypes.Structure):
    _fields_ = (("size", W.DWORD), ("usage", W.DWORD), ("pid", W.DWORD),
                ("heap", ctypes.c_size_t), ("module", W.DWORD), ("threads", W.DWORD),
                ("parent", W.DWORD), ("priority", W.LONG), ("flags", W.DWORD),
                ("name", W.WCHAR * 260))


def installed_player_pids(player):
    snapshot = kernel.CreateToolhelp32Snapshot
    snapshot.argtypes, snapshot.restype = (W.DWORD, W.DWORD), W.HANDLE
    first, following = kernel.Process32FirstW, kernel.Process32NextW
    first.argtypes = following.argtypes = (W.HANDLE, ctypes.POINTER(ProcessEntry))
    first.restype = following.restype = W.BOOL
    handle = snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    results = set()
    entry = ProcessEntry(ctypes.sizeof(ProcessEntry))
    try:
        available = first(handle, ctypes.byref(entry))
        while available:
            if entry.name.casefold() == player.name.casefold():
                process = kernel.OpenProcess(0x1000, False, entry.pid)
                if process:
                    try:
                        length = W.DWORD(32768)
                        buffer = ctypes.create_unicode_buffer(length.value)
                        if (kernel.QueryFullProcessImageNameW(process, 0, buffer, ctypes.byref(length))
                                and Path(buffer.value) == player):
                            results.add(entry.pid)
                    finally:
                        kernel.CloseHandle(process)
            available = following(handle, ctypes.byref(entry))
    finally:
        kernel.CloseHandle(handle)
    return results


def has_other_player_window(pids):
    if not pids:
        return False
    found = False
    callback_type = ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)

    @callback_type
    def note(handle, _):
        nonlocal found
        pid = W.DWORD()
        user.GetWindowThreadProcessId(handle, ctypes.byref(pid))
        if pid.value in pids and user.IsWindowVisible(handle):
            found = True
            return False
        return True

    user.EnumWindows.argtypes = (callback_type, W.LPARAM)
    user.EnumWindows.restype = W.BOOL
    user.EnumWindows(note, 0)
    return found


def observe_cold_player(player, temporary):
    facts = dict(draft_seen=False, player_seen=False, player_alive=False, other_window_seen=False)
    def check():
        handle = window(PLAYER)
        if handle:
            return handle
        facts["draft_seen"] |= any(temporary.glob("mira-assembly-draft-*/work/draft.json"))
        pids = installed_player_pids(player)
        facts["player_seen"] |= bool(pids)
        facts["player_alive"] = bool(pids)
        facts["other_window_seen"] |= has_other_player_window(pids)
        return None

    try:
        return wait_for(check, PLAYER)
    except RuntimeError:
        print("MIRA_FIELD_CHAIN " + " ".join(f"{name}={int(flag)}" for name, flag in facts.items()),
              flush=True)
        raise


def move_both(handle):
    foreground(handle, "received B Player")
    # Box from above-left of both starts to below-right (scene plane).
    pointer(handle, 24 + 3 * 24, 64 + 3 * 24)
    user.mouse_event(0x0002, 0, 0, 0, 0)
    try:
        pointer(handle, 24 + 26 * 24, 64 + 6 * 24)
        time.sleep(0.12)
    finally:
        user.mouse_event(0x0004, 0, 0, 0, 0)
    time.sleep(0.12)
    pointer(handle, 24 + 12 * 24 + 12, 64 + 10 * 24 + 12)
    user.mouse_event(0x0008, 0, 0, 0, 0)
    user.mouse_event(0x0010, 0, 0, 0, 0)


def calibrate(creator):
    import tkinter as tk
    from tkinter import ttk
    from composer_ui import Composer
    from hosted_field_editor import open_hosted_field_editor, read_bundled_field
    from edit_authored_field import CELL, COLORS

    root = tk.Tk()
    try:
        layout = Composer(root, paired_root=creator.parent / "_internal", allow_library_choice=True,
                          field_editor_factory=open_hosted_field_editor)
        edit = button_offset(root, layout.edit_map_button)
        layout._open_field_editor()
        tool = layout._field_editor
        child = tool.winfo_toplevel()
        values = {name: button_offset(child, getattr(tool, widget)) for name, widget in (
            ("blank", "new_blank_button"), ("open", "open_button"), ("save", "save_work_button"),
            ("play", "play_work_button"))}
        for name, widget in (("open", tool.open_button), ("save", tool.save_work_button),
                             ("play", tool.play_work_button)):
            x, y = values[name]
            if child.winfo_containing(child.winfo_rootx() + x, child.winfo_rooty() + y) is not widget:
                raise RuntimeError("Cold Creator source calibration missed " + name)
        for name in ("routes", "fog"):
            var = getattr(tool, name)
            widget = next(w for w in tool.copy_play_button.master.winfo_children()
                          if isinstance(w, ttk.Combobox) and str(w["textvariable"]) == str(var))
            x, y = button_offset(child, widget)
            values[name] = (x + widget.winfo_width() // 2 - 8, y)
        cx = tool.canvas.winfo_rootx() - child.winfo_rootx()
        cy = tool.canvas.winfo_rooty() - child.winfo_rooty()
        values.update(edit=edit, wall_a=(cx + 5 * CELL + CELL // 2, cy + 5 * CELL + CELL // 2),
                      wall_c=(cx + 6 * CELL + CELL // 2, cy + 5 * CELL + CELL // 2))
        fixture_cells = ((5, 5, "#"), (12, 5, "."), (6, 5, "."))
        stock = read_bundled_field().decode("ascii").splitlines()
        if sum(stock[y][x] != mark for x, y, mark in fixture_cells) < 2:
            raise RuntimeError("Cold fixture needs two canvas samples distinct from the bundled map")
        # Tk RGB byte order becomes a Windows COLORREF (low byte red).
        values["recipient_board"] = tuple(
            (cx + x * CELL + 3, cy + y * CELL + 3, int.from_bytes(bytes.fromhex(COLORS[mark][1:]), "little"))
            for x, y, mark in fixture_cells)
        return values
    finally:
        root.destroy()


@contextmanager
def open_editor(creator, work, offsets):
    work.mkdir()
    profile, temporary = work / "profile", work / "temp"
    profile.mkdir()
    temporary.mkdir()
    env = {**os.environ, "APPDATA": str(profile), "LOCALAPPDATA": str(profile),
           "TEMP": str(temporary), "TMP": str(temporary)}
    if any(window(title) for title in (CREATOR, EDITOR, PLAYER)):
        raise RuntimeError("Close previous Creator/Player before a fresh profile")
    process = subprocess.Popen([str(creator)], cwd=creator.parent, env=env)
    try:
        host = owned(CREATOR, creator)
        click(host, offsets["edit"], "installed Edit Map")
        editor = owned(EDITOR, creator)
        yield editor, profile, temporary
        close(host, CREATOR)
        process.wait(timeout=10)
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=10)


def no_slots(profile):
    if tuple(profile.rglob("selection-v1-*.json")):
        raise RuntimeError("Work preview wrote a save slot")


_witness_stage = "startup"


def witness_stage(stage):
    global _witness_stage
    _witness_stage = stage


def write_witness_summary(result):
    destination = os.environ.get("GITHUB_STEP_SUMMARY")
    if destination:
        with Path(destination).open("a", encoding="utf-8") as stream:
            stream.write(f"### Installed Creator cold-chain witness\n\n"
                         f"- Stage: `{_witness_stage}`\n"
                         f"- Result: `{result}`\n")


def main():
    witness_stage("calibration")
    repo = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(repo / "experiments/assembly/tools"), str(repo / "examples/assembly-authored-field")]
    from compose_demo import _local_manifest
    from field_work_data import FieldWorkIO, SUFFIX

    install, work = (Path(arg).resolve() for arg in sys.argv[1:3])
    work.mkdir()
    creator = (install / "_internal/creator/MIRA-Composer.exe").resolve(strict=True)
    player = (creator.parent / "_internal/assembly-player/MIRA-Assembly.exe").resolve(strict=True)
    data = FieldWorkIO(_local_manifest)
    at = calibrate(creator)

    a, b = (work / (name + SUFFIX) for name in ("A", "B"))
    witness_stage("open-author")
    with open_editor(creator, work / "author", at) as (editor, profile, temporary):
        click(editor, at["blank"], "create a blank map in installed Creator")
        click(editor, at["wall_a"], "paint one wall")
        click(editor, at["routes"], "choose external route implementation")
        commit_no_fog(editor)  # Select the last item of the open combobox; here it is external.
        click(editor, at["fog"], "choose no fog")
        commit_no_fog(editor)
        witness_stage("save-A")
        choose(creator, editor, at["save"], NEW, a, save_phase="save-A")
        witness_stage("verify-A")
        aw = data.read_work(a)
        scene = [list("." * 32) for _ in range(24)]
        scene[4][4], scene[4][24], scene[5][5] = "A", "B", "#"
        geometry = ("\n".join("".join(row) for row in scene) + "\n").encode("ascii")
        if (aw.board, aw.routes, aw.fog, aw.direct_parent_sha256) != (geometry, "external", "none", None):
            raise RuntimeError("A did not originate as the intended blank-map edit")
        click(editor, at["routes"], "choose the other bundled route implementation")
        time.sleep(0.15)
        key(0x11)
        try:
            keypress(0x24)  # Ctrl+Home selects the first option, grid_astar.
        finally:
            key(0x11, True)
        keypress(0x0D)
        foreground(editor, "route choice applied to A draft")
        witness_stage("save-B")
        choose(creator, editor, at["save"], DERIVE, b, save_phase="save-B")
        witness_stage("verify-B")
        bw = data.read_work(b)
        if a.read_bytes() != aw.payload() or (bw.board, bw.routes, bw.fog, bw.direct_parent_sha256) != (
                aw.board, "grid_astar", aw.fog, aw.fingerprint):
            raise RuntimeError("B did not preserve map and fog while replacing only A's route provider")
        no_slots(profile)
        print("MIRA_FIELD_CHAIN authored=blank A=external B=grid_astar board=unchanged", flush=True)

    witness_stage("prepare-recipient")
    inbox = work / "recipient-inbox"
    inbox.mkdir()
    received, c = (inbox / (name + SUFFIX) for name in ("B", "C"))
    received.write_bytes(bw.payload())
    witness_stage("open-recipient")
    with open_editor(creator, work / "recipient", at) as (editor, profile, temporary):
        if tuple(inbox.iterdir()) != (received,):
            raise RuntimeError("Cold recipient inbox must contain only B")
        witness_stage("receive-B")
        choose(creator, editor, at["open"], OPEN, received)
        if window(PLAYER):
            raise RuntimeError("Opening B implicitly started the Player")
        foreground(editor, "cold editor after native Open")
        try:
            wait_for(received_board_ready(editor, at["recipient_board"]), "cold B board rendered in Creator")
        except RuntimeError:
            print("MIRA_FIELD_CHAIN cold_board=not_observed", flush=True)
            raise
        print("MIRA_FIELD_CHAIN cold_board=received", flush=True)
        if window(PLAYER):
            raise RuntimeError("Opening B implicitly started the Player")
        witness_stage("receive-B-derive-dialog")
        checked_click(editor, at["save"], "verify that B is accepted through the native derived Save As title")
        dialog = recipient_derive_dialog(creator, editor)
        foreground(dialog, "cancel exact recipient derived Save As")
        keypress(0x1B)
        witness_stage("receive-B-cancel-no-write")
        wait_for(lambda: not window(DERIVE), "recipient derived Save As cancels")
        if (tuple(inbox.iterdir()) != (received,) or received.read_bytes() != bw.payload()
                or window(PLAYER)):
            raise RuntimeError("Cancelled Save As must not write or play the received field")
        witness_stage("play-click")
        checked_click(editor, at["play"], "explicit paired play of received B")
        witness_stage("player-title-not-visible")
        handle = observe_cold_player(player, temporary)
        witness_stage("player-owner-unreadable")
        actual_player = process_path(handle)
        if actual_player != player:
            witness_stage("player-owner-mismatch")
            raise RuntimeError("Unexpected installed window owner: " + PLAYER)
        witness_stage("recipe-readable")
        recipe = wait_for(lambda: next(temporary.glob("mira-assembly-draft-*/work/draft.json"), None),
                          "live received-work recipe")
        value = json.loads(recipe.read_bytes())
        witness_stage("recipe-route-fog-match")
        if value["routes"] != "grid_astar" or value["fog"] is not None:
            raise RuntimeError("Cold recipient did not preserve B's exact route/fog")
        witness_stage("verify-B-render")
        foreground(handle, "received B renderer")
        walls, empty = ((5, 5),), (7, 5)
        wait_for(rendered_board(handle, walls, empty, (4, 4), (24, 4)), "B displays starts")
        witness_stage("move-selected-units")
        move_both(handle)
        wait_for(rendered_board(handle, walls, empty, (12, 10), (12, 11)),
                 "box-selected scouts both moved to the right-click destination", timeout=18)
        witness_stage("verify-play-cleanup")
        close(handle, PLAYER)
        wait_for(lambda: not recipe.parent.parent.exists(), "temporary play cleans up")
        no_slots(profile)
        click(editor, at["wall_c"], "recipient paints a second wall in B")
        witness_stage("save-C")
        choose(creator, editor, at["save"], DERIVE, c, save_phase="save-C")
        witness_stage("verify-C-and-originals")
        cw = data.read_work(c)
        scene[5][6] = "#"
        expected_c = ("\n".join("".join(row) for row in scene) + "\n").encode("ascii")
        if (cw.board, cw.routes, cw.fog, cw.direct_parent_sha256) != (
                expected_c, bw.routes, bw.fog, bw.fingerprint):
            raise RuntimeError("C was not the exact intended derivative of the received B")
        if any(path.read_bytes() != payload for path, payload in (
                (a, aw.payload()), (b, bw.payload()), (received, bw.payload()))):
            raise RuntimeError("Workflow modified an existing work")
        witness_stage("close-recipient")
        print("MIRA_FIELD_CHAIN cold_inbox=B-only paired_player=exact RTS_moved=2 C=derived originals=unchanged",
              flush=True)


if __name__ == "__main__":
    try:
        main()
    except (TimeoutError, subprocess.TimeoutExpired):
        write_witness_summary("timeout")
        raise
    except Exception:
        write_witness_summary("failed")
        raise
    else:
        witness_stage("complete")
        write_witness_summary("passed")
