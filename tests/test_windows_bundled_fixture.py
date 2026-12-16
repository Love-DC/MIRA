from hashlib import sha256
import importlib.util
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from desktop import app

spec = importlib.util.spec_from_file_location(
    "mira_windows_entrypoint",
    Path(__file__).resolve().parents[1] / "packaging" / "windows" / "entrypoint.py",
)
entrypoint = importlib.util.module_from_spec(spec)
spec.loader.exec_module(entrypoint)


class BundledFixtureTests(unittest.TestCase):
    def test_frozen_default_requires_both_pins_and_does_not_launch(self):
        with TemporaryDirectory() as work:
            root = Path(work)
            fixture = root / "fixtures" / "platform-check-preview"
            pins = {}
            for slot in ("A", "B"):
                path = fixture / slot / "platform-check.exe"
                path.parent.mkdir(parents=True)
                path.write_bytes(slot.encode())
                pins[slot] = sha256(slot.encode()).hexdigest()
            with patch.object(sys, "_MEIPASS", str(root), create=True), patch(
                "platform_core.fixture_install.platform.system", return_value="Windows"
            ), patch("platform_core.fixture_install.platform.machine", return_value="AMD64"), patch(
                "platform_core.fixture_install.PINS", {"Windows": pins}
            ), patch.object(entrypoint, "main") as main:
                entrypoint.run([])
                main.assert_called_once_with([], default_catalog=root / "fixtures" / "preview",
                                             default_fixture_dir=fixture)
                (fixture / "B" / "platform-check.exe").write_bytes(b"wrong")
                entrypoint.run([])
                self.assertIsNone(main.call_args.kwargs["default_fixture_dir"])
                with self.assertRaises(SystemExit):
                    entrypoint.run(["--check-bundled-fixtures"])

    def test_explicit_catalog_does_not_expose_default_fixture(self):
        with patch.object(app, "load_catalog", return_value=[]), patch.object(
            app, "make_window", return_value=(unittest.mock.Mock(),)
        ) as make_window:
            app.main([], default_fixture_dir=Path("fixture"))
            self.assertEqual(make_window.call_args.kwargs["platform_check_dir"], Path("fixture"))
            app.main(["--catalog", "another"], default_fixture_dir=Path("fixture"))
            self.assertIsNone(make_window.call_args.kwargs["platform_check_dir"])
