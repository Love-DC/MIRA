"""Recipient-side check: one map read, then exact bytes into normal play."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from run_authored_field import FIXTURE, read_board, run


class ExactNormalPlayTest(unittest.TestCase):
    def setUp(self):
        self.temp = Path(self.enterContext(TemporaryDirectory()))
        self.godot = self.temp / "local-godot.exe"
        self.godot.touch()
        self.source = self.temp / "received.txt"
        self.data = read_board(FIXTURE)
        self.received = self.data.replace(b"\n", b"\r\n")
        self.source.write_bytes(self.received)
        self.digest = sha256(self.data).hexdigest()

    def test_normal_play_hands_the_exact_normalized_bytes_to_player(self):
        def observe_real_project(args, **kwargs):
            project = Path(args[args.index("--path") + 1])
            self.assertEqual((project / "authored-field.txt").read_bytes(), self.data)
            config = json.loads(Path(args[args.index("--composition") + 1]).read_text(encoding="utf-8"))
            self.assertEqual((config["routes"], config["fog"]), ("external", None))
            self.assertNotIn("--headless", args)
            self.assertIn("--draft-preview", args)
            self.assertEqual(kwargs["env"]["APPDATA"], str(project.parent / "profile"))
            self.assertEqual(self.source.read_bytes(), self.received)
            return type("Result", (), {"returncode": 0})()

        with patch("run_authored_field.read_board", wraps=read_board) as read, \
             patch("run_authored_field.subprocess.run", side_effect=observe_real_project) as launch:
            self.assertEqual(run(self.godot, self.source, expected_sha256=self.digest,
                                 routes="external", fog="none"), 0)
            read.assert_called_once_with(self.source)
            launch.assert_called_once()
        print("MIRA_AUTHORED_EXACT_PLAY normalized=1 read_once=1 routed=1 isolated=1", flush=True)

    def test_bad_expected_hash_or_options_leave_player_and_original_untouched(self):
        with patch("run_authored_field.shutil.copytree") as copy, \
             patch("run_authored_field.subprocess.run") as launch:
            for expected in ("0" * 64, "xyz"):
                with self.subTest(expected=expected), self.assertRaisesRegex(ValueError, "SHA-256"):
                    run(self.godot, self.source, expected_sha256=expected)
            with self.assertRaisesRegex(ValueError, "bundled"):
                run(self.godot, self.source, expected_sha256=self.digest, routes="received-route.py")
            with self.assertRaisesRegex(ValueError, "Text export"):
                run(self.godot, self.source, emit_text=self.temp / "should-not-exist.txt")
            copy.assert_not_called()
            launch.assert_not_called()
        self.assertEqual(self.source.read_bytes(), self.received)
        self.assertFalse((self.temp / "should-not-exist.txt").exists())
