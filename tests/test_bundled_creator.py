import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from desktop.bundled_creator import creator_action


class BundledCreatorTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.directory = self.root / "creator"
        self.directory.mkdir()
        self.exe = self.directory / "MIRA-Composer.exe"
        self.exe.write_bytes(b"test loader")
        self.sidecar = self.directory / "other.dll"
        self.sidecar.write_bytes(b"test dependency")
        self.pins = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                     for p in (self.exe, self.sidecar)}

    @patch("desktop.bundled_creator.subprocess.Popen")
    def test_missing_never_advertises_and_no_open_without_click(self, launch):
        self.assertIsNone(creator_action(self.root, {}))
        action = creator_action(self.root, self.pins)
        self.assertTrue(callable(action))
        launch.assert_not_called()
        action()
        launch.assert_called_once_with([str(self.exe)], cwd=self.directory, shell=False)
        self.exe.unlink()
        self.assertIsNone(creator_action(self.root, self.pins))

    @patch("desktop.bundled_creator.subprocess.Popen")
    def test_revalidates_after_discovery(self, launch):
        action = creator_action(self.root, self.pins)
        self.sidecar.write_bytes(b"modified")
        with self.assertRaises(ValueError):
            action()
        launch.assert_not_called()

    @patch("desktop.bundled_creator.subprocess.Popen")
    def test_extra_or_incomplete_tree_never_opens(self, launch):
        action = creator_action(self.root, self.pins)
        self.sidecar.unlink()
        with self.assertRaises(ValueError):
            action()
        self.sidecar.write_bytes(b"test dependency")
        (self.directory / "new.dll").write_bytes(b"unexpected")
        with self.assertRaises(ValueError):
            action()
        launch.assert_not_called()
