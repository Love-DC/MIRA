import socket
import ssl
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, patch

try:
    from tuf.api.exceptions import DownloadError, DownloadHTTPError
    from platform_core.https_transport import ReleaseSourceUnavailable, SameOriginHTTPSFetcher, build_https_updater
except ImportError:
    SameOriginHTTPSFetcher = None

MODULE = "platform_core.https_transport"
URL = "https://releases.test.invalid/feed/targets/a/preview/package.zip"


@unittest.skipIf(SameOriginHTTPSFetcher is None, "install requirements-release.txt")
class HttpsTransportTests(unittest.TestCase):
    def setUp(self):
        self.fetcher = SameOriginHTTPSFetcher("https://releases.test.invalid/feed")

    def make_response(self, mock, status=200, encoding="identity"):
        link = mock.return_value
        response = MagicMock()
        response.status = status
        response.getheader.return_value = encoding
        response.read1.side_effect = [b"verified by caller", b""]
        link.getresponse.return_value.__enter__.return_value = response
        return link

    def test_direct_verified_tls(self):
        with patch(MODULE + ".http.client.HTTPSConnection") as mock:
            connection = self.make_response(mock)
            self.assertEqual(b"".join(self.fetcher._fetch(URL)), b"verified by caller")
            context = mock.call_args.kwargs["context"]
            self.assertTrue(context.check_hostname)
            self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
            connection.request.assert_called_once_with(
                "GET", "/feed/targets/a/preview/package.zip", headers={"Accept-Encoding": "identity"})
            connection.close.assert_called_once()

    def test_invalid_origins_and_paths_rejected_before_connect(self):
        variants = [
            URL.replace("https", "http"), URL.replace("test.invalid", "evil.invalid"),
            URL.replace("invalid/", "invalid:8080/"), URL.replace("releases.", "x@releases."),
            URL + "?token=one", URL + "#other", URL.replace("feed/", "feed-foreign/"),
            URL.replace("/targets/", "/unrestricted/"), URL.replace("/a/", "/../"),
            URL.replace("/a/", "/%2e%2e/"), URL.replace("/a/", "//"), URL.replace("/a/", "/\\/"),
        ]
        with patch(MODULE + ".http.client.HTTPSConnection") as mock:
            for invalid in variants:
                with self.subTest(invalid=invalid), self.assertRaises(DownloadError):
                    list(self.fetcher._fetch(invalid))
            mock.assert_not_called()

    def test_redirect_stops_after_one_request(self):
        with patch(MODULE + ".http.client.HTTPSConnection") as mock:
            for status in (301, 302, 303, 307, 308):
                with self.subTest(status=status), self.assertRaisesRegex(DownloadError, "redirect"):
                    connection = self.make_response(mock, status)
                    list(self.fetcher._fetch(URL))
            self.assertEqual(connection.request.call_count, 5)

    def test_404_preserved_and_compression_refused(self):
        with patch(MODULE + ".http.client.HTTPSConnection") as mock:
            self.make_response(mock, 404)
            with self.assertRaises(DownloadHTTPError) as raised:
                list(self.fetcher._fetch(URL))
            self.assertEqual(raised.exception.status_code, 404)
            self.assertNotIsInstance(raised.exception, ReleaseSourceUnavailable)
            self.make_response(mock, encoding="gzip")
            with self.assertRaisesRegex(DownloadError, "Content-Encoding"):
                list(self.fetcher._fetch(URL))

    def test_tls_certificate_error_fail_closed(self):
        with patch(MODULE + ".http.client.HTTPSConnection") as mock:
            link = self.make_response(mock)
            link.request.side_effect = ssl.SSLCertVerificationError("test invalid certificate")
            with self.assertRaises(DownloadError) as raised:
                list(self.fetcher._fetch(URL))
            self.assertNotIsInstance(raised.exception, ReleaseSourceUnavailable)
            link.close.assert_called_once()

    def test_only_explicit_connection_and_temporary_server_failures_are_unavailable(self):
        with patch(MODULE + ".http.client.HTTPSConnection") as mock:
            for error in (TimeoutError(), ConnectionRefusedError(), socket.gaierror()):
                with self.subTest(error=type(error)):
                    link = self.make_response(mock)
                    link.request.side_effect = error
                    with self.assertRaises(ReleaseSourceUnavailable):
                        list(self.fetcher.fetch(URL))
            link.request.side_effect = None
            for status in (502, 503, 504):
                with self.subTest(status=status), self.assertRaises(ReleaseSourceUnavailable):
                    self.make_response(mock, status)
                    list(self.fetcher.fetch(URL))

    def test_private_sources_have_separate_cache(self):
        with TemporaryDirectory() as directory, patch(MODULE + ".Updater") as create:
            cache = Path(directory)
            with self.assertRaisesRegex(ValueError, "independently"):
                build_https_updater(base_url="https://releases.test.invalid", bootstrap=b"", cache_dir=cache)
            for url, root in [("https://releases.test.invalid", b"test A"), ("https://other.invalid", b"test A"),
                              ("https://releases.test.invalid", b"test B")]:
                build_https_updater(base_url=url, bootstrap=root, cache_dir=cache)
            self.assertEqual(len({c.args[0] for c in create.call_args_list}), 3)
