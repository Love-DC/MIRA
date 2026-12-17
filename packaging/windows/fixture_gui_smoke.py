"""Drive the real Tk preview panel with pinned native fixtures and isolated files.

Set PYTHONPATH to the repository and execute this file. The tested launch button performs a real noninteractive fixture read
instead of leaving the Windows informational message box open. This is source
GUI acceptance, not automation of the frozen installer or Windows desktop.
"""
from argparse import ArgumentParser
import os
from pathlib import Path
import platform
from tempfile import TemporaryDirectory
from threading import Thread
import time
import tkinter as tk
from unittest.mock import patch

from desktop.app import make_window
from platform_core.fixture_install import FixtureStore


def click(root, button):
    root.update()
    if button.instate(["disabled"]):
        raise RuntimeError(f"Unexpected disabled button: {button}")
    button.event_generate("<Enter>", x=5, y=5)
    button.event_generate("<ButtonPress-1>", x=5, y=5)
    button.event_generate("<ButtonRelease-1>", x=5, y=5)


def wait_enabled(root, button):
    end = time.monotonic() + 10
    while time.monotonic() < end:
        root.update()
        if button.instate(["!disabled"]):
            return
        time.sleep(0.02)
    raise RuntimeError(f"Timed out waiting for {button}")


def confirm_uninstall(root, panel, result):
    """Click Yes through the native confirmation; never replace the prompt."""
    if platform.system() == "Windows":
        import ctypes
        from ctypes import wintypes

        def poll():
            api = ctypes.WinDLL("user32", use_last_error=True)
            api.FindWindowW.argtypes = (wintypes.LPCWSTR, wintypes.LPCWSTR)
            api.FindWindowW.restype = wintypes.HWND
            api.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
            api.GetDlgItem.argtypes = (wintypes.HWND, ctypes.c_int)
            api.GetDlgItem.restype = wintypes.HWND
            api.PostMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
            end = time.monotonic() + 8
            while time.monotonic() < end:
                dialog = api.FindWindowW("#32770", "卸载测试应用")
                pid = wintypes.DWORD()
                if dialog and api.GetWindowThreadProcessId(dialog, ctypes.byref(pid)) and pid.value == os.getpid():
                    yes = api.GetDlgItem(dialog, 6)  # IDYES
                    if yes and api.PostMessageW(yes, 0x00F5, 0, 0):  # BM_CLICK
                        result.append(True)
                        return
                time.sleep(0.03)
        Thread(target=poll, daemon=True).start()
    else:
        end = time.monotonic() + 8

        def poll():
            yes = f"{panel}.__tk__messagebox.yes"
            if root.tk.call("winfo", "exists", yes):
                root.tk.call(yes, "invoke")
                result.append(True)
            elif time.monotonic() < end:
                root.after(30, poll)
        root.after(30, poll)


def verify(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def smoke(fixtures, workspace):
    store = workspace / "platform-check"
    saves = workspace / "saves"
    saves.mkdir()
    marker = saves / "platform-check-fixture-v1.marker"
    launches = []

    class NoninteractiveFixtureStore(FixtureStore):
        def launch(self):
            status = super().launch(action="read", state_dir=saves)
            launches.append(status)
            return status

    with patch("desktop.fixture_ui.default_store", return_value=store), patch(
        "desktop.fixture_ui.FixtureStore", NoninteractiveFixtureStore
    ):
        root, _, _, _ = make_window([], platform_check_dir=fixtures)
        try:
            panels = [child for child in root.winfo_children()[0].winfo_children()
                      if child.winfo_class() == "TLabelframe"]
            panel, = panels
            a, b, launch, uninstall = (panel.nametowidget(name) for name in
                                     ("install_a", "install_b", "launch_installed", "uninstall"))
            verify(launch.instate(["disabled"]), "Launch was enabled before explicit install")
            verify(FixtureStore(store).state() == (None, None), "Fixture installed without a click")
            click(root, a)
            wait_enabled(root, launch)
            verify(FixtureStore(store).state() == ("A", None), "A not installed via the GUI")
            verify(FixtureStore(store).launch(action="write", state_dir=saves) == 0, "Could not seed fixture data")
            original = marker.read_bytes()
            click(root, launch)
            wait_enabled(root, launch)
            verify(launches == [0], "GUI launch did not start a successful native fixture read")
            confirmed = []
            confirm_uninstall(root, panel, confirmed)
            click(root, uninstall)
            wait_enabled(root, b)
            verify(confirmed == [True], "Actual uninstall confirmation was not accepted")
            verify(FixtureStore(store).state() == (None, None), "Fixture remained active")
            verify(launch.instate(["disabled"]), "Launch enabled after uninstall")
            verify(marker.read_bytes() == original, "Uninstall changed fixture data")
        finally:
            root.destroy()
    print("Tk install A, native launch/read, uninstall confirmation, and retained save passed")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", required=True, type=lambda path: Path(path).resolve())
    args = parser.parse_args()
    with TemporaryDirectory(prefix="mira-fixture-gui-") as directory:
        smoke(args.fixtures, Path(directory))


if __name__ == "__main__":
    main()
