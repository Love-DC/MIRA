"""Opt-in native standard-installer first-handoff proof; for ephemeral Windows CI only."""
import ctypes
from ctypes import wintypes as W
import json
import os
from pathlib import Path
import subprocess
import sys
import tkinter as tk
from unittest.mock import patch

from creator_mod_library_smoke import enter_exact_folder
from creator_visible_smoke import button_offset, click, kernel, process_path, user, wait_for, window

from desktop.app import load_catalog, make_window
from desktop.mod_import_ui import LIBRARY_NAME, choose_received_handoff, show_library
from desktop.windows_private_mod_library import _system_powershell
from tools.mod_creator import archive, validate

LAUNCHER = "MIRA · 应用库"
LIBRARY = "本地 MOD 库（导入预览）"
OPEN_CONFIRM = "打开本地 MOD 库？"
FOLDER_PICKER = "选择收到的 MOD 交接文件夹"
PREVIEW = "MOD 交接文件夹"
IMPORT_CONFIRM = "导入匹配的 MOD"


def integrity_rid(handle):
    """Query the installed window process, never infer from the runner shell."""
    pid = W.DWORD()
    user.GetWindowThreadProcessId(handle, ctypes.byref(pid))
    process = kernel.OpenProcess(0x1000, False, pid)
    if not process:
        raise RuntimeError("Could not inspect installed process token")
    token = W.HANDLE()
    adv = ctypes.WinDLL("advapi32", use_last_error=True)
    adv.OpenProcessToken.argtypes = (W.HANDLE, W.DWORD, ctypes.POINTER(W.HANDLE))
    adv.GetTokenInformation.argtypes = (W.HANDLE, ctypes.c_int, W.LPVOID, W.DWORD, ctypes.POINTER(W.DWORD))
    adv.GetSidSubAuthorityCount.argtypes = (W.LPVOID,)
    adv.GetSidSubAuthorityCount.restype = ctypes.POINTER(ctypes.c_ubyte)
    adv.GetSidSubAuthority.argtypes = (W.LPVOID, W.DWORD)
    adv.GetSidSubAuthority.restype = ctypes.POINTER(W.DWORD)
    try:
        if not adv.OpenProcessToken(process, 0x0008, ctypes.byref(token)):
            raise RuntimeError("Could not query installed process integrity")
        size = W.DWORD()
        adv.GetTokenInformation(token, 25, None, 0, ctypes.byref(size))  # TokenIntegrityLevel
        if not ctypes.sizeof(ctypes.c_void_p) <= size.value <= 512:
            raise RuntimeError("Unexpected token integrity descriptor")
        data = ctypes.create_string_buffer(size.value)
        if not adv.GetTokenInformation(token, 25, data, size.value, ctypes.byref(size)):
            raise RuntimeError("Could not query installed process integrity")
        sid = ctypes.cast(data, ctypes.POINTER(ctypes.c_void_p))[0]  # TOKEN_MANDATORY_LABEL.Label.Sid
        count = adv.GetSidSubAuthorityCount(sid)[0]
        return adv.GetSidSubAuthority(sid, count - 1)[0]
    finally:
        if token:
            kernel.CloseHandle(token)
        kernel.CloseHandle(process)


def known_parent():
    script = (
        "[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false); "
        "[Environment]::GetFolderPath([Environment+SpecialFolder]::LocalApplicationData)"
    )
    result = subprocess.run(
        [str(_system_powershell()), "-NoProfile", "-NonInteractive", "-Command", script],
        check=True, capture_output=True, timeout=12, creationflags=subprocess.CREATE_NO_WINDOW,
    )
    folder = Path(result.stdout.decode("utf-8").strip())
    if not folder.is_absolute():
        raise RuntimeError("Windows did not report a local application-data directory")
    return folder / "MIRA-Local-MOD-Preview"


def dialog_button(handle, control_id):
    user.GetDlgItem.argtypes = (W.HWND, ctypes.c_int)
    user.GetDlgItem.restype = W.HWND
    user.IsWindowEnabled.argtypes = (W.HWND,)
    button = user.GetDlgItem(handle, control_id)
    if not button or not user.IsWindowEnabled(button) or not user.PostMessageW(button, 0x00F5, 0, 0):
        raise RuntimeError("Native confirmation button unavailable")


def calibrate(repo, fixture, handoff):
    """Read geometry from the same source build; all tested actions use the installed EXE."""
    root, *_ = make_window(load_catalog(repo / "fixtures/preview"), prepare_private_mod_parent=lambda: fixture)
    try:
        shell = root.winfo_children()[0]
        launch = button_offset(root, shell.nametowidget("open_installed_mod_library"))
        show_library(root, fixture)
        library = next(w for w in root.winfo_children() if isinstance(w, tk.Toplevel) and w.title() == LIBRARY)
        review = button_offset(library, library.nametowidget("library.review_handoff"))
        listing = library.nametowidget("library.records")
        copy = button_offset(library, library.nametowidget("library.actions.copy_digest"))
        listing.insert("end", "geometry only")
        library.update()
        x, y, _w, height = listing.bbox(0)
        select = (listing.winfo_rootx() - library.winfo_rootx() + x + 8,
                  listing.winfo_rooty() - library.winfo_rooty() + y + height // 2)
        with patch("tkinter.filedialog.askdirectory", return_value=str(handoff)):
            choose_received_handoff(library, fixture)
        preview = next(w for w in library.winfo_children() if isinstance(w, tk.Toplevel) and w.title() == PREVIEW)
        action = button_offset(preview, preview.nametowidget("handoff_preview.import_matches"))
        return launch, review, action, select, copy
    finally:
        root.destroy()


def main():
    if os.environ.get("GITHUB_ACTIONS") != "true" or not os.environ.get("RUNNER_TEMP"):
        raise RuntimeError("First handoff proof is reserved for a disposable hosted runner")
    install, work = (Path(arg).resolve() for arg in sys.argv[1:3])
    runner_temp = Path(os.environ["RUNNER_TEMP"]).resolve()
    if not (work.is_relative_to(runner_temp) and install.is_relative_to(work)):
        raise RuntimeError("First handoff proof requires the isolated CI install")
    binary = install / "FrontierHub.exe"
    repo = Path(__file__).resolve().parents[2]
    parent = known_parent()
    vault = parent / LIBRARY_NAME
    if os.path.lexists(parent):
        raise RuntimeError("Existing MOD storage left untouched; witness requires first use")
    fixture = work / "handoff-witness"
    handoff = fixture / "receive"
    handoff.mkdir(parents=True)
    manifest = fixture / "mod.json"
    identity = "mira.installed_handoff_fixture"
    manifest.write_text(json.dumps({
        "schema": 1, "id": identity, "version": 1, "requires": {}, "provider": "content",
        "default_enabled": False, "assembly_selection": {"fog": None},
    }), encoding="utf-8")
    payload, descriptor = validate(manifest)
    digest = descriptor["sha256"]
    package = handoff / "test-mod.zip"
    package.write_bytes(archive(payload, descriptor))
    preset = handoff / "preset.json"
    preset.write_text(json.dumps({
        "schema": 1, "pins": {identity: {"version": 1, "sha256": digest, "enabled": True}},
    }), encoding="utf-8")
    originals = {p: p.read_bytes() for p in (package, preset)}
    start_offset, review_offset, import_offset, first_row, copy_offset = calibrate(repo, fixture, handoff)

    def owned(title):
        handle = window(title)
        if handle and process_path(handle) != binary:
            raise RuntimeError("Unexpected owner for installed native boundary")
        return handle

    def wait_window(title):
        return wait_for(lambda: owned(title), title)

    def no_player():
        if window("MIRA Assembly Field") or window("Unbroken Frontier"):
            raise RuntimeError("Local MOD proof unexpectedly launched a game")

    def show_real_library(app, confirm):
        click(app, start_offset, "open installed MOD library")
        dialog_button(wait_window(OPEN_CONFIRM), 1 if confirm else 2)
        wait_for(lambda: not owned(OPEN_CONFIRM), "library confirmation closes")
        return wait_window(LIBRARY) if confirm else None

    def stop(process, app):
        user.PostMessageW(app, 0x0010, 0, 0)
        wait_for(lambda: not owned(LAUNCHER) and not owned(LIBRARY), "installed app closes")
        process.wait(timeout=8)

    record = vault / (digest + ".json")
    for cold in (False, True):
        process = subprocess.Popen([str(binary)], cwd=work)
        try:
            app = wait_window(LAUNCHER)
            if integrity_rid(app) != 8192:  # SECURITY_MANDATORY_MEDIUM_RID
                print("MIRA_GUI first_handoff=not_verified reason=installed_process_not_medium", flush=True)
                raise RuntimeError("Installed EXE does not run at medium integrity on this runner")
            no_player()
            if not cold:
                if os.path.lexists(parent):
                    raise RuntimeError("Startup created MOD storage before consent")
                show_real_library(app, False)
                if os.path.lexists(parent) or owned(LIBRARY):
                    raise RuntimeError("Cancelled library opt-in wrote or opened storage")
            library = show_real_library(app, True)
            if not cold:
                if not parent.is_dir() or os.path.lexists(vault):
                    raise RuntimeError("Explicit library open did not leave an uncreated vault")
                click(library, review_offset, "review installed incoming MOD folder")
                picker = wait_window(FOLDER_PICKER)
                enter_exact_folder(picker, handoff)
                preview = wait_window(PREVIEW)
                if os.path.lexists(vault):
                    raise RuntimeError("Read-only installed handoff preview created the vault")
                click(preview, import_offset, "review explicit first import")
                dialog_button(wait_window(IMPORT_CONFIRM), 7)  # IDNO
                wait_for(lambda: not owned(IMPORT_CONFIRM), "declined first import")
                if os.path.lexists(vault):
                    raise RuntimeError("Declined first import wrote a vault")
                click(preview, import_offset, "approve exact first import")
                dialog_button(wait_window(IMPORT_CONFIRM), 6)  # IDYES
                wait_for(record.is_file, "exact manifest appears in the private vault")
                if not user.PostMessageW(preview, 0x0010, 0, 0):
                    raise RuntimeError("First handoff preview did not close")
                wait_for(lambda: not owned(PREVIEW), "close read-only preview")
                print("MIRA_GUI first_handoff=confirmed medium=1 optin_cancel_clean=1 import_cancel_clean=1", flush=True)

            # Assert the real refreshed or cold-loaded list, not just its on-disk manifest.
            clipboard = tk.Tk()
            clipboard.withdraw()
            try:
                clipboard.clipboard_clear()
                clipboard.clipboard_append("not copied yet")
                clipboard.update()
                click(library, first_row, "select actual imported line")
                click(library, copy_offset, "copy exact imported digest")
                def exact_clipboard():
                    clipboard.update()
                    try:
                        return clipboard.clipboard_get() == digest
                    except tk.TclError:
                        return False

                wait_for(exact_clipboard, "exact digest can be copied from installed library")
            finally:
                clipboard.destroy()
            if set(vault.iterdir()) != {record} or record.read_bytes() != payload:
                raise RuntimeError("Disk vault differs from its exact one-item test handoff")
            no_player()
            if any(path.read_bytes() != expected for path, expected in originals.items()):
                raise RuntimeError("The incoming handoff was changed")
            stop(process, app)
        finally:
            if process.poll() is None:
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    print("MIRA_GUI first_handoff=exact_installed_medium native_reload=1 vault_records=1 untouched=1 no_launch=1",
          flush=True)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, tk.TclError, subprocess.SubprocessError):
        # Don't put system paths, process-token identifiers or exception payloads in public logs.
        raise SystemExit("Installed first handoff stopped at a Windows/test-fixture boundary") from None
