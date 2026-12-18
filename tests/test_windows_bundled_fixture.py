from hashlib import sha256
import importlib.util
from io import StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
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

    def test_frozen_build_revision_is_forwarded_only_when_valid(self):
        revision = "0123456789abcdef" * 2 + "01234567"
        with TemporaryDirectory() as work, patch.object(sys, "_MEIPASS", work, create=True), patch.object(
            entrypoint, "main"
        ) as main:
            for value, expected in ((revision, revision), ("private-path-not-a-commit", None)):
                with self.subTest(has_revision=expected is not None), patch.dict(
                    sys.modules, {"mira_launcher_identity": SimpleNamespace(REVISION=value)}
                ):
                    main.reset_mock()
                    entrypoint.run([])
                    main.assert_called_once()
                    options = main.call_args.kwargs
                    if expected is None:
                        self.assertNotIn("build_revision", options)
                    else:
                        self.assertEqual(options["build_revision"], expected)
                    self.assertTrue(options["default_fixture_unavailable"])
                    self.assertIsNone(options["default_fixture_dir"])
                    main.reset_mock()
                    with patch("sys.stdout", new_callable=StringIO) as printed:
                        entrypoint.run(["--build-info"])
                    self.assertEqual(json.loads(printed.getvalue()), {"build_base_commit": expected})
                    main.assert_not_called()

    def test_explicit_catalog_does_not_expose_default_fixture(self):
        with patch.object(app, "load_catalog", return_value=[]), patch.object(
            app, "make_window", return_value=(unittest.mock.Mock(),)
        ) as make_window:
            app.main([], default_fixture_dir=Path("fixture"))
            self.assertEqual(make_window.call_args.kwargs["platform_check_dir"], Path("fixture"))
            app.main(["--catalog", "another"], default_fixture_dir=Path("fixture"))
            self.assertIsNone(make_window.call_args.kwargs["platform_check_dir"])

    def test_missing_preview_bundle_only_warns_in_default_catalog_mode(self):
        with TemporaryDirectory() as work, patch.object(sys, "_MEIPASS", work, create=True), patch.object(
            entrypoint, "main"
        ) as main:
            entrypoint.run([])
            self.assertTrue(main.call_args.kwargs["default_fixture_unavailable"])
            self.assertIsNone(main.call_args.kwargs["default_fixture_dir"])
        with patch.object(app, "load_catalog", return_value=[]), patch.object(
            app, "make_window", return_value=(unittest.mock.Mock(),)
        ) as window:
            app.main([], default_fixture_unavailable=True)
            self.assertTrue(window.call_args.kwargs["bundled_unavailable"])
            app.main(["--catalog", "other"], default_fixture_unavailable=True)
            self.assertFalse(window.call_args.kwargs["bundled_unavailable"])
            app.main(["--platform-check-dir", "manual"], default_fixture_unavailable=True)
            self.assertFalse(window.call_args.kwargs["bundled_unavailable"])

    def test_details_direct_only_the_supported_preview_to_install_controls(self):
        fixture = {"app_id": "platform-check", "channel": "preview"}
        stable = {"app_id": "platform-check", "channel": "stable"}
        game = {"app_id": "unbroken-frontier", "channel": "preview"}
        self.assertIn("使用下方", app.installation_hint(fixture, test_panel=True))
        warning = app.installation_hint(fixture, bundled_unavailable=True)
        self.assertIn("校验失败", warning)
        self.assertIn("已禁用新安装", warning)
        self.assertIn("管理已安装的测试版", warning)
        self.assertIn("不可安装", app.installation_hint(fixture))
        for row in (stable, game):
            self.assertIn("不可安装", app.installation_hint(row, test_panel=True, bundled_unavailable=True))
