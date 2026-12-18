"""Native Windows test: two open Platform Check panels share one fixture store."""
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from desktop.fixture_ui import add_fixture_panel
from platform_core.fixture_install import FixtureStore


@unittest.skipUnless(os.name == "nt" and os.getenv("MIRA_TEST_TK") == "1",
                     "Windows native Tk witness is opt-in")
class FixtureLaunchWindowsTk(unittest.TestCase):
    def test_stale_window_refreshes_and_launches_only_after_fresh_click(self):
        from tkinter import Tk, Toplevel

        fixtures = Path(os.environ["MIRA_PINNED_FIXTURES"])
        with tempfile.TemporaryDirectory() as work:
            store_dir = Path(work) / "store"
            store = FixtureStore(store_dir)
            store.install("A", fixtures / "A" / "platform-check.exe")
            root = Tk()
            try:
                other = Toplevel(root)
                with patch("desktop.fixture_ui.default_store", return_value=store_dir), patch(
                    "platform_core.fixture_install.launch", return_value=0
                ) as launch:
                    stale = add_fixture_panel(root, fixtures)
                    fresh = add_fixture_panel(other, fixtures)
                    stale.pack()
                    fresh.pack()
                    root.update()

                    def status(panel):
                        label = panel.nametowidget("fixture_status")
                        return label.getvar(label.cget("textvariable"))

                    def wait_for(panel, expected):
                        deadline = time.monotonic() + 8
                        while time.monotonic() < deadline:
                            root.update()
                            if expected in status(panel):
                                return
                            time.sleep(0.02)
                        self.fail(f"Expected {expected!r}; got {status(panel)!r}")

                    self.assertTrue(stale.winfo_viewable() and fresh.winfo_viewable())
                    self.assertIn("当前：A（0.1.0）", status(stale))
                    fresh.nametowidget("install_b").invoke()
                    wait_for(fresh, "当前：B（0.2.0）")
                    self.assertEqual(store.state(), ("B", "A"))
                    self.assertIn("当前：A（0.1.0）", status(stale))
                    stale.nametowidget("launch_installed").invoke()
                    wait_for(stale, "未启动：当前测试版本已改变")
                    launch.assert_not_called()
                    self.assertIn("当前：B（0.2.0）", status(stale))
                    self.assertEqual(store.state(), ("B", "A"))

                    stale.nametowidget("launch_installed").invoke()
                    wait_for(stale, "测试应用已退出（状态 0）")
                    launch.assert_called_once_with(store_dir / "windows-B.bin", "B",
                                                   action="display", state_dir=None)
                    self.assertEqual(store.state(), ("B", "A"))
            finally:
                root.destroy()
