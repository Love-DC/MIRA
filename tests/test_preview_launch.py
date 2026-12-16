from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from platform_core import preview_launch as launcher


class FixtureLaunchTests(unittest.TestCase):
    def test_run_receives_only_copied_pinned_bytes_and_fixed_arguments(self):
        with TemporaryDirectory() as directory:
            source = Path(directory) / "source"
            payload = b"controlled test data"
            source.write_bytes(payload)
            temporary_paths = []

            def run(argv, *, cwd, env, check):
                copied = Path(argv[0])
                temporary_paths.append(copied)
                self.assertNotEqual(copied.parent, source.parent)
                self.assertEqual(copied.parent, Path(cwd))
                self.assertEqual(copied.read_bytes(), payload)
                self.assertEqual(argv[1:], ["--test-state", "read", directory])
                self.assertEqual(env, {})
                self.assertFalse(check)
                return type("Result", (), {"returncode": 0})()

            with patch.object(launcher, "PINS", {"Linux": {"A": sha256(payload).hexdigest()}}), patch.object(
                launcher.platform, "system", return_value="Linux"
            ), patch.object(launcher.platform, "machine", return_value="x86_64"), patch.object(
                launcher.subprocess, "run", side_effect=run
            ) as process:
                self.assertEqual(launcher.launch(source, "A", action="read", state_dir=Path(directory)), 0)
                source.write_bytes(b"changed")
                with self.assertRaisesRegex(ValueError, "未启动"):
                    launcher.launch(source, "A")
            process.assert_called_once()
            self.assertFalse(temporary_paths[0].exists())
