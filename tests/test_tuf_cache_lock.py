from contextlib import redirect_stderr
from hashlib import sha256
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from test_signed_release import CryptoSigner

if CryptoSigner is not None:
    from desktop.app import trusted_updater
    from platform_core.fixture_download import main as fixture_download
    from platform_core.self_update import https_plan


@unittest.skipIf(CryptoSigner is None, "requires TUF")
class SharedCacheTests(unittest.TestCase):
    def test_desktop_owner_blocks_fixture_and_self_update(self):
        with TemporaryDirectory() as tmp:
            base = Path(tmp).absolute()
            root = base / "root.json"
            root.write_bytes(b"fixture bootstrap")
            cache, scratch = base / "cache", base / "scratch"
            for directory in (cache, scratch):
                directory.mkdir(mode=0o700)
            feed = "https://example.invalid/"
            options = dict(feed=feed, root_file=root, root_sha256=sha256(root.read_bytes()).hexdigest(),
                           cache=cache, highest_sequence=2)
            sentinel = object()
            with patch("platform_core.https_transport.build_https_updater", return_value=sentinel) as owner, \
                    patch("platform_core.self_update.build_https_updater") as self_builder, \
                    patch("platform_core.fixture_download.build_https_updater") as fixture_builder:
                with trusted_updater(feed, root, cache) as current:
                    self.assertIs(current, sentinel)
                    with self.assertRaisesRegex(ValueError, "正在使用"):
                        https_plan(**options)
                    with redirect_stderr(StringIO()) as err, self.assertRaises(SystemExit) as stopped:
                        fixture_download(["A", "--feed", feed, "--root", str(root), "--cache", str(cache),
                                          "--directory", str(scratch)])
                    self.assertEqual(stopped.exception.code, 1)
                    self.assertIn("正在使用", err.getvalue())
                    self.assertEqual(len(list(cache.iterdir())), 1)
                owner.assert_called_once()
                self_builder.assert_not_called()
                fixture_builder.assert_not_called()
                self.assertEqual(list(cache.iterdir()), [])
