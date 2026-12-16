"""Drive the actual headless desktop entry with a read-only signed catalog."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from desktop import app

try:
    from tuf.api.exceptions import DownloadError, RepositoryError
except ImportError:
    DownloadError = None


@unittest.skipUnless(DownloadError, "requires TUF")
class DesktopTrustedTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "trusted-root.json"
        self.root.write_bytes(b"independent test root")
        self.cache = Path(folder.name) / "cache"
        self.cache.mkdir(mode=0o700)
        self.argv = ["--feed", "https://fixture.invalid/", "--feed-root", str(self.root),
                     "--feed-cache", str(self.cache), "--headless"]

    def test_read_only_positive_no_offline_fallback(self):
        with patch("platform_core.https_transport.build_https_updater") as create, patch(
            "platform_core.signed_release.read_signed_catalog",
            return_value=[{"app_id": "independent-game", "channel": "stable"}]
        ) as read, patch.object(app, "load_catalog") as offline, redirect_stdout(StringIO()) as out:
            app.main(self.argv, default_catalog=Path("must-not-be-read"))
        create.assert_called_once_with(base_url="https://fixture.invalid/",
                                       bootstrap=b"independent test root", cache_dir=self.cache)
        read.assert_called_once_with(create.return_value)
        offline.assert_not_called()
        self.assertEqual(json.loads(out.getvalue()), [{
            "app_id": "independent-game", "channel": "stable", "title": "independent-game",
            "installable": False, "launchable": False}])
        self.assertEqual(list(self.cache.iterdir()), [])

    def test_failed_trust_or_transport_never_outputs_offline_catalog(self):
        for error, diagnostic in ((RepositoryError(), "未通过校验"), (DownloadError(), "HTTPS")):
            with self.subTest(diagnostic=diagnostic), patch("platform_core.https_transport.build_https_updater"), patch(
                "platform_core.signed_release.read_signed_catalog", side_effect=error
            ), patch.object(app, "load_catalog") as offline, redirect_stdout(StringIO()) as out, redirect_stderr(
                StringIO()
            ) as err, self.assertRaises(SystemExit) as stopped:
                app.main(self.argv, default_catalog=Path("must-not-be-read"))
            offline.assert_not_called()
            self.assertEqual(out.getvalue(), "")
            self.assertEqual(stopped.exception.code, 2)
            self.assertIn(diagnostic, err.getvalue())
            self.assertEqual(list(self.cache.iterdir()), [])

    def test_missing_required_flags_and_locked_cache(self):
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            app.main(["--feed", "https://fixture.invalid/"])
        lock = self.cache / ".frontier-desktop.lock"
        lock.touch()
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            app.main(self.argv)
        self.assertTrue(lock.is_file())

    @unittest.skipUnless(os.name == "posix", "owner mode checks use POSIX")
    def test_nonprivate_cache_rejected(self):
        self.cache.chmod(0o755)
        with patch("platform_core.https_transport.build_https_updater") as create, redirect_stderr(
            StringIO()
        ), self.assertRaises(SystemExit):
            app.main(self.argv)
        create.assert_not_called()
