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
