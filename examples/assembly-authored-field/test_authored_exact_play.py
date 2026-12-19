"""Recipient-side check: one map read, then exact bytes into normal play."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import authored_board
from authored_play_args import read_play_args, write_play_args
from run_authored_field import FIXTURE, check_board, read_board, run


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

    def test_data_reader_keeps_the_existing_normalization_and_checks_local_path_before_io(self):
        self.assertEqual(check_board(self.received), authored_board.check_board(self.received))
        self.assertEqual(authored_board.read_board(self.source, local_path=lambda path: path), self.data)
        with patch("pathlib.Path.lstat", side_effect=AssertionError("must not stat a refused path")):
            def reject(path):
                self.assertEqual(path, self.source)
                raise ValueError("refused by local-path policy")

            with self.assertRaisesRegex(ValueError, "refused by local-path policy"):
                authored_board.read_board(self.source, local_path=reject)
        self.assertEqual(self.source.read_bytes(), self.received)
        self.source.write_bytes(b"." * 1025)
        with self.assertRaisesRegex(ValueError, "exceeds 1 KiB"):
            authored_board.read_board(self.source, local_path=lambda path: path)

    def test_composer_path_import_reads_verified_map_without_example_on_sys_path(self):
        probe = r"""
from hashlib import sha256
from importlib.util import find_spec, module_from_spec, spec_from_file_location
from pathlib import Path
import sys

composer, runner, received, expected = sys.argv[1:]
sys.path.insert(0, composer)
before = sys.path[:]
assert "authored_board" not in sys.modules
assert find_spec("authored_board") is None
try:
    from authored_board import check_board
except ModuleNotFoundError as error:
    assert error.name == "authored_board"
else:
    raise AssertionError("the old static sibling import unexpectedly worked")

spec = spec_from_file_location("_mira_fixed_authored_map", runner)
module = module_from_spec(spec)
spec.loader.exec_module(module)
data = module.read_board(Path(received))
assert sha256(data).hexdigest() == expected
assert b"\r" not in data
assert sys.path == before and "authored_board" not in sys.modules
print("MIRA_AUTHORED_PATH_IMPORT old_static_missing=1 fixed_local=1 clean_sys_path=1 normalized=1")
"""
        directory = FIXTURE.parent
        composer = directory.parents[1] / "experiments" / "assembly" / "tools"
        result = subprocess.run(
            [sys.executable, "-I", "-S", "-c", probe, str(composer), str(directory / "run_authored_field.py"),
             str(self.source), self.digest],
            cwd=composer, check=False, capture_output=True, encoding="utf-8",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("old_static_missing=1 fixed_local=1 clean_sys_path=1 normalized=1", result.stdout)
        print(result.stdout.strip(), flush=True)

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


class AuthoredPlayArgsRoundtripTest(unittest.TestCase):
    def test_native_receiver_format_roundtrips_all_bundled_choices(self):
        digest = sha256(read_board(FIXTURE)).hexdigest()
        for routes in authored_board.ROUTES:
            for fog in authored_board.FOGS:
                with self.subTest(routes=routes, fog=fog):
                    text = write_play_args(digest, routes, fog)
                    self.assertEqual(text, f"--expect-sha256 {digest} --routes {routes} --fog {fog}")
                    self.assertEqual(read_play_args(text), (digest, routes, fog))

    def test_formatter_refuses_unsafe_values_and_receiver_rejects_a_different_map(self):
        original = read_board(FIXTURE)
        digest = sha256(original).hexdigest()
        for args in ((None, "external", "none"), ("x" * 64, "grid_astar", "simple_fog"),
                     (digest, "C:/private/provider.gd", "none"), (digest, "external", "none C:/map")):
            with self.subTest(args=args), self.assertRaises(ValueError):
                write_play_args(*args)

        other_map = check_board(original.replace(b".", b"#", 1))
        self.assertNotEqual(other_map, original)
        self.assertNotEqual(sha256(other_map).hexdigest(), digest)
        received = read_play_args(write_play_args(digest, "external", "none"))
        self.assertEqual((received[0] == sha256(original).hexdigest(),
                          received[0] == sha256(other_map).hexdigest()), (True, False))
        print("MIRA_AUTHORED_SHARE_ARGS ordinary_receiver=1 unsafe_refused=1 wrong_map_digest=1", flush=True)
