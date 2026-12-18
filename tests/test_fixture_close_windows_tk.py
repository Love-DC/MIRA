"""One native Windows close witness with a real code-pinned Platform Check popup."""
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from time import monotonic, sleep
import unittest

from platform_core.fixture_install import FixtureStore

_LAUNCHER = """
from pathlib import Path
import json
import sys
from desktop.app import make_window

rows = [{"app_id": "unbroken-frontier", "channel": "preview"},
        {"app_id": "platform-check", "channel": "preview"}]
root, listing, title, _ = make_window(rows, platform_check_dir=Path(sys.argv[1]),
                                      prefer_bundled_preview_fixture=True)
root.update()
panel = listing.master.grid_slaves(row=4, column=0)[0]
button = panel.nametowidget("launch_installed")
Path(sys.argv[2]).write_text(json.dumps({"title": title.get(), "launchable": button.instate(["!disabled"])}))
if sys.argv[3] == "display":
    root.after(50, button.invoke)
root.mainloop()
"""


class NativeOwnedWindows:
    def __init__(self):
        self.user = ctypes.windll.user32
        self.kernel = ctypes.windll.kernel32
        self.user.FindWindowW.argtypes = (wintypes.LPCWSTR, wintypes.LPCWSTR)
        self.user.FindWindowW.restype = wintypes.HWND
        self.user.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
        self.user.PostMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
        self.kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        self.kernel.OpenProcess.restype = wintypes.HANDLE
        self.kernel.QueryFullProcessImageNameW.argtypes = (
            wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)
        )
        self.kernel.CloseHandle.argtypes = (wintypes.HANDLE,)

    def find(self, caption, *, pid=None, beneath=None):
        hwnd = self.user.FindWindowW(None, caption)
        if not hwnd:
            return None
        owner = wintypes.DWORD()
        self.user.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if pid is not None and owner.value != pid:
            return None
        if beneath is not None:
            handle = self.kernel.OpenProcess(0x1000, False, owner.value)
            if not handle:
                return None
            try:
                path = ctypes.create_unicode_buffer(32768)
                length = wintypes.DWORD(len(path))
                if not self.kernel.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(length)):
                    return None
                exe = Path(path.value)
                if exe.name.lower() != "platform-check.exe" or not exe.is_relative_to(beneath):
                    return None
            finally:
                self.kernel.CloseHandle(handle)
        return hwnd

    def close(self, hwnd):
        if hwnd and not self.user.PostMessageW(hwnd, 0x0010, 0, 0):
            raise OSError("could not request an owned window close")


@unittest.skipUnless(os.name == "nt" and os.environ.get("MIRA_TEST_TK") == "1"
                     and os.environ.get("GITHUB_ACTIONS") == "true",
                     "isolated native Windows runner with pinned fixture")
class StandardFixtureCloseTest(unittest.TestCase):
    def test_standard_close_waits_for_real_fixture_and_reopens(self):
        import json

        root_dir = Path(tempfile.mkdtemp(prefix="mira-owned-close-", dir=os.environ["RUNNER_TEMP"])).resolve()
        # Let the disposable runner clean this directory. In particular do not
        # remove a store lock that the bad path may have left behind.
        fixtures = Path(os.environ["MIRA_PINNED_FIXTURES"])
        local = root_dir / "local"
        temp = root_dir / "tmp"
        temp.mkdir()
        env = dict(os.environ, LOCALAPPDATA=str(local), TEMP=str(temp), TMP=str(temp))
        profile = local / "MIRA" / "platform-check"
        store = FixtureStore(profile)
        store.install("A", fixtures / "A" / "platform-check.exe")
        lock = profile / "windows-switch.lock"
        save = profile / "representative-save"
        save.write_bytes(b"unchanged")
        windows = NativeOwnedWindows()
        children = []

        def start(mode):
            state = root_dir / (mode + ".json")
            log = root_dir / (mode + ".log")
            with log.open("wb") as stream:
                proc = subprocess.Popen(
                    [sys.executable, "-c", _LAUNCHER, str(fixtures), str(state), mode],
                    env=env, stdout=stream, stderr=stream, creationflags=subprocess.CREATE_NO_WINDOW,
                )
            children.append((proc, log))
            return proc, state

        def until(predicate, failure):
            deadline = monotonic() + 12
            while monotonic() < deadline:
                value = predicate()
                if value:
                    return value
                sleep(0.08)
            tails = [log.read_text(encoding="utf-8", errors="replace")[-1200:] for _, log in children]
            self.fail(f"{failure}: {tails!r}")

        def launcher(proc):
            return windows.find("MIRA · 应用库", pid=proc.pid)

        def popup():
            return windows.find("Platform Check 0.1.0", beneath=temp)

        def busy_notice(proc):
            return windows.find("版本操作仍在进行", pid=proc.pid)

        try:
            proc, ready = start("display")
            until(lambda: ready.is_file() and launcher(proc), "standard launcher did not open")
            until(lambda: lock.is_dir() and popup(), "actual pinned version popup or switch lease missing")
            self.assertEqual(json.loads(ready.read_text()), {"title": "Platform Check", "launchable": True})
            windows.close(launcher(proc))
            until(lambda: proc.poll() is not None or busy_notice(proc), "no response to plain Windows close")
            print(f"MIRA_FIXTURE_CLOSE launcher_exited={proc.poll() is not None} "
                  f"lock_present={lock.is_dir()} owned_popup={bool(popup())}")
            self.assertIsNone(proc.poll(), "ordinary close abandoned a live fixture operation")
            self.assertTrue(lock.is_dir() and popup())
            windows.close(busy_notice(proc))
            until(lambda: not busy_notice(proc), "operation prompt did not dismiss")
            windows.close(popup())
            until(lambda: not lock.exists() and not popup(), "normal fixture exit did not release its own switch lease")
            windows.close(launcher(proc))
            self.assertEqual(proc.wait(timeout=12), 0)
            self.assertEqual(store.state(), ("A", None))
            self.assertEqual(save.read_bytes(), b"unchanged")

            opened, state = start("reopen")
            until(lambda: state.is_file() and launcher(opened), "standard launcher did not reopen")
            self.assertEqual(json.loads(state.read_text()), {"title": "Platform Check", "launchable": True})
            self.assertFalse(lock.exists())
            windows.close(launcher(opened))
            self.assertEqual(opened.wait(timeout=12), 0)
            print("MIRA_FIXTURE_CLOSE reopen=ok safe_exit=ok data_preserved=ok")
        finally:
            windows.close(popup())
            for proc, _ in children:
                if proc.poll() is None:
                    deadline = monotonic() + 12
                    while proc.poll() is None and monotonic() < deadline:
                        prompt = busy_notice(proc)
                        dialog = popup()
                        if prompt or dialog:
                            windows.close(prompt)
                            windows.close(dialog)
                        else:
                            windows.close(launcher(proc))
                        sleep(0.2)
                    proc.wait(timeout=1)
