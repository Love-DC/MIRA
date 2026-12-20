"""Opt-in Windows source-Tk witness; run from the repository root.

  py -3 experiments/assembly/tools/windows_recovery_dialog_witness.py

Uses real Tk widgets and the Windows common Save As dialog. No installed
release, Godot process, modified assets or mock dialogs are involved.
"""
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk

from composer_ui import Composer, DEFAULT_PARENT, NO_FOG, RecoverPackageDialog
import share_assembly


def click(widget):
    widget.event_generate("<Enter>", x=4, y=4)
    widget.event_generate("<ButtonPress-1>", x=4, y=4)
    widget.event_generate("<ButtonRelease-1>", x=4, y=4)


def drive_save(output, errors):
    from creator_visible_smoke import fill_save_dialog, keypress

    user = ctypes.windll.user32
    user.GetForegroundWindow.restype = wintypes.HWND
    try:
        deadline = time.monotonic() + 7
        while time.monotonic() < deadline:
            hwnd = user.GetForegroundWindow()
            if hwnd:
                pid = wintypes.DWORD()
                user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                title = ctypes.create_unicode_buffer(256)
                kind = ctypes.create_unicode_buffer(32)
                user.GetWindowTextW(hwnd, title, len(title))
                user.GetClassNameW(hwnd, kind, len(kind))
                if pid.value == os.getpid() and kind.value == "#32770" and title.value == "另存可用副本":
                    if output is None:
                        keypress(0x1B)
                    else:
                        fill_save_dialog(hwnd, output)
                    return
            time.sleep(0.04)
        raise RuntimeError("Composer-owned native Save As did not become foreground")
    except Exception as error:
        errors.put(error)


def main():
    if os.name != "nt":
        raise SystemExit("Windows desktop and native Tk are required")
    tools = Path(__file__).resolve().parent
    sys.path[:0] = [str(tools.parents[2]), str(tools.parents[2] / "packaging" / "windows")]
    with tempfile.TemporaryDirectory(prefix="mira-recovery-") as temp:
        folder = Path(temp)
        output = folder / ("recovered" + share_assembly.SUFFIX)
        source = folder / ("received" + share_assembly.SUFFIX)
        original = json.loads(DEFAULT_PARENT.read_bytes())
        recipe = {**original, "routes": "creator.missing_routes"}
        raw = share_assembly._archive({share_assembly.RECIPE: json.dumps(recipe).encode()})
        source.write_bytes(raw)
        root = tk.Tk()
        try:
            root.title("MIRA recovery witness")
            root.geometry("900x700")
            ui = Composer(root, DEFAULT_PARENT)
            root.update()
            ui.fog.set(NO_FOG)
            ui.fog.event_generate("<<ComboboxSelected>>")
            draft, current = ui._draft_state(), ui.parent_value
            assert draft != ui._clean_draft, "expected a genuinely dirty draft"
            assert not ui._open_package(source, confirm_replace=True)
            root.update()
            assert ui.recover_package_button.winfo_viewable()
            for destination in (None, output):
                errors = queue.Queue()
                workers = []

                def choose(attempt=0):
                    dlg = next((w for w in ui.winfo_children() if isinstance(w, RecoverPackageDialog)), None)
                    if dlg is None or not dlg.winfo_viewable():
                        if attempt < 60:
                            root.after(50, choose, attempt + 1)
                        else:
                            errors.put(RuntimeError("Recovery dialog never became visible"))
                            if dlg is not None:
                                dlg.cancel()
                        return
                    try:
                        assert dlg.choice.get() == "", "recovery must start with no selection"
                        dlg.choice.current(tuple(dlg.choice["values"]).index(original["routes"]))
                        dlg.choice.event_generate("<<ComboboxSelected>>")
                        worker = threading.Thread(target=drive_save, args=(destination, errors), daemon=True)
                        workers.append(worker)
                        worker.start()
                        dlg.ok()
                    except Exception as error:
                        errors.put(error)
                        dlg.cancel()

                root.after(40, choose)
                click(ui.recover_package_button)
                for worker in workers:
                    worker.join(8)
                if not errors.empty():
                    raise errors.get_nowait()
                assert len(workers) == 1, "recovery click did not open the real chooser"
                assert output.exists() == (destination is not None)
                assert ui.parent_value is current and ui._draft_state() == draft
                assert source.read_bytes() == raw and ui.preview_process is None
            recovered = share_assembly.open_work(output, folder / "opened")
            assert json.loads(recovered.composition.read_bytes()) == original
            print("MIRA_RECOVERY_DIALOG_NATIVE_PASSED")
        finally:
            root.destroy()


if __name__ == "__main__":
    if sys.argv[1:] == ["--witness-child"]:
        main()
    else:
        if sys.argv[1:]:
            raise SystemExit("Usage: windows_recovery_dialog_witness.py")
        # A native dialog can block the Tk event loop even when the keyboard
        # helper has reported a failure. Reap only the child we started;
        # subprocess.run kills and waits for it on timeout.
        try:
            result = subprocess.run(
                [sys.executable, str(Path(__file__).resolve()), "--witness-child"], timeout=35,
            )
        except subprocess.TimeoutExpired:
            raise SystemExit("Recovery witness timed out; its test process was stopped") from None
        raise SystemExit(result.returncode)
