"""Opt-in real Tk regression: DISPLAY=... MIRA_TEST_TK=1 python -m unittest discover -s tests."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from desktop.app import make_window


@unittest.skipUnless(os.environ.get("MIRA_TEST_TK") == "1", "requires a real Tk display")
class PreviewDetailTkTests(unittest.TestCase):
    def test_small_window_detail_can_scroll_without_displacing_fixture_controls(self):
        rows = [
            {"app_id": "unbroken-frontier", "channel": "preview"},
            {"app_id": "platform-check", "channel": "preview"},
        ]
        with TemporaryDirectory() as home, patch("desktop.fixture_ui.default_store", return_value=Path(home)):
            root, listing, _, actions = make_window(rows, platform_check_dir=Path(home))
            self.addCleanup(root.destroy)
            root.geometry("545x400")
            root.update()
            shell = listing.master
            pane = shell.grid_slaves(row=1, column=1)[0]
            detail = pane.nametowidget("description")
            self.assertEqual(detail.cget("state"), "disabled")
            self.assertGreater(detail.winfo_height(), 2 * detail.dlineinfo("1.0")[3])
            self.assertTrue(all(button.instate(["disabled"]) for button in actions))
            install = shell.grid_slaves(row=4, column=0)[0].nametowidget("install_a")
            self.assertLessEqual(install.winfo_rooty() - root.winfo_rooty() + install.winfo_height(),
                                 root.winfo_height())
            detail.yview_moveto(1.0)
            root.update()
            self.assertEqual(detail.yview()[1], 1.0)
            listing.selection_clear(0, "end")
            listing.selection_set(1)
            listing.event_generate("<<ListboxSelect>>")
            root.update()
            self.assertEqual(detail.yview()[0], 0.0)
            self.assertIn("使用下方", detail.get("1.0", "end"))

    def test_scaled_keyboard_detail_does_not_trap_tab_or_clip_install_actions(self):
        import tkinter as tk

        rows = [
            {"app_id": "unbroken-frontier", "channel": "preview"},
            {"app_id": "platform-check", "channel": "preview"},
        ]
        real_tk = tk.Tk

        def scaled():
            root = real_tk()
            root.tk.call("tk", "scaling", 2.5)
            return root

        with TemporaryDirectory() as home, patch("tkinter.Tk", side_effect=scaled), patch(
            "desktop.fixture_ui.default_store", return_value=Path(home)
        ):
            root, listing, _, actions = make_window(rows, platform_check_dir=Path(home),
                                                    fixture_download=lambda *_: None)
            try:
                root.geometry("545x400")
                root.update()
                root.focus_force()
                listing.focus_set()
                root.update()
                shell = listing.master
                description = shell.grid_slaves(row=1, column=1)[0].nametowidget("description")
                listing.event_generate("<Tab>")
                root.update()
                self.assertIs(root.focus_get(), description)
                self.assertGreater(description.winfo_height(), 3 * description.dlineinfo("1.0")[3])
                description.event_generate("<Next>")
                root.update()
                self.assertGreater(description.yview()[0], 0.0)
                description.event_generate("<Tab>")
                root.update()
                panel = shell.grid_slaves(row=4, column=0)[0]
                self.assertIs(root.focus_get(), panel.nametowidget("install_a"))
                download = panel.nametowidget("download_b")
                self.assertLessEqual(download.winfo_rootx() - root.winfo_rootx() + download.winfo_width(),
                                     root.winfo_width())
                self.assertLessEqual(download.winfo_rooty() - root.winfo_rooty() + download.winfo_height(),
                                     root.winfo_height())
                description.focus_set()
                description.event_generate("<Shift-Tab>")
                root.update()
                self.assertIs(root.focus_get(), listing)
                self.assertTrue(all(button.instate(["disabled"]) for button in actions))
            finally:
                root.destroy()
