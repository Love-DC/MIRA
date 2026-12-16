import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from desktop.mod_import_ui import choose_and_import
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
