import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from desktop.mod_import_ui import LIBRARY_NAME, choose_and_import, show_library
from mods.import_package import import_package
from tools.mod_creator import archive, validate


class ModImportUITests(unittest.TestCase):
    def test_dialog_selection_reaches_real_import(self):
        with TemporaryDirectory() as tmp:
            parent = Path(tmp)
            source = parent / "source.json"
            source.write_text('{"schema":1,"id":"maker.test","version":1,"default_enabled":false,"provider":"content"}')
            package = parent / "source.zip"
            payload, entry = validate(source)
            package.write_bytes(archive(payload, entry))
            with patch("tkinter.filedialog.askopenfilename", return_value=str(package)), \
                 patch("tkinter.messagebox.showinfo") as info:
                choose_and_import(None, parent)
            self.assertIn("未启用", info.call_args.args[1])
            self.assertEqual((parent / "frontier-hub-mod-preview" / (entry["sha256"] + ".json")).read_bytes(), payload)

    def test_cancel_creates_nothing(self):
        with TemporaryDirectory() as tmp:
            with patch("tkinter.filedialog.askopenfilename", return_value=""):
                choose_and_import(None, Path(tmp))
            self.assertEqual(list(Path(tmp).iterdir()), [])

    @unittest.skipUnless(os.name == "posix", "test POSIX privacy permissions")
    def test_nonprivate_parent_rejected(self):
        with TemporaryDirectory() as tmp:
            parent = Path(tmp)
            parent.chmod(0o755)
            with patch("tkinter.filedialog.askopenfilename", return_value="source.zip"), \
                 patch("tkinter.messagebox.showerror") as error:
                choose_and_import(None, parent)
            error.assert_called_once()
            self.assertEqual(list(parent.iterdir()), [])

    @unittest.skipUnless(os.environ.get("MIRA_TEST_TK") == "1", "requires native Tk test display")
    def test_library_copies_the_exact_selected_manifest_digest(self):
        import json
        import tkinter as tk

        def click(control, x, y):
            control.update()
            self.assertTrue(control.winfo_ismapped())
            control.event_generate("<Enter>", x=x, y=y)
            control.event_generate("<ButtonPress-1>", x=x, y=y)
            control.update()
            control.event_generate("<ButtonRelease-1>", x=x, y=y)
            control.update()

        parent = Path(self.enterContext(TemporaryDirectory()))
        library = parent / LIBRARY_NAME
        library.mkdir(mode=0o700)
        expected = []
        for factor in (1, 2):
            source = parent / f"manifest-{factor}.json"
            source.write_text(json.dumps({"schema": 1, "id": "maker.same", "version": 1,
                                          "default_enabled": False, "provider": "content",
                                          "work_time_factor": factor}), encoding="utf-8")
            payload, descriptor = validate(source)
            package = parent / f"manifest-{factor}.zip"
            package.write_bytes(archive(payload, descriptor))
            self.assertEqual(import_package(package, library), descriptor)
            expected.append(descriptor["sha256"])
        expected.sort()
        self.assertNotEqual(expected[0][:12], expected[1][:12])
        before = {path.name: path.read_bytes() for path in library.iterdir()}

        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.clipboard_clear()
        root.clipboard_append("not copied")
        show_library(root, parent)
        root.update()
        window = next(child for child in root.winfo_children() if isinstance(child, tk.Toplevel))
        body = window.nametowidget("library")
        listing = body.nametowidget("records")
        copy = body.nametowidget("actions.copy_digest")
        detail = body.nametowidget("digest")
        self.assertEqual(listing.size(), 2)
        self.assertTrue(copy.instate(["disabled"]))
        self.assertEqual(root.clipboard_get(), "not copied")

        for index, digest in enumerate(expected):
            self.assertIn(f"{digest[:12]} · maker.same · 版本 1", listing.get(index))
            x, y, _, height = listing.bbox(index)
            click(listing, x + 2, y + height // 2)
            self.assertEqual(listing.curselection(), (index,))
            self.assertIn(digest, detail.cget("text"))
            self.assertFalse(copy.instate(["disabled"]))
            click(copy, 8, 8)
            self.assertEqual(root.clipboard_get(), digest)

        self.assertEqual({path.name: path.read_bytes() for path in library.iterdir()}, before)
