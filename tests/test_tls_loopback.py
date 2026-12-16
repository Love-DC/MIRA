"""Real local TLS/RSA certificate, TUF and checksum verification."""
import ipaddress
import json
import os
from contextlib import redirect_stdout
from io import StringIO
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import ssl
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch

from desktop import app as desktop

import test_signed_release as signed
from test_signed_release import APP, CHANNEL, CryptoSigner

if CryptoSigner is not None:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID
    from tuf.api.exceptions import DownloadError
    from tuf.ngclient import Updater

    from platform_core.https_transport import SameOriginHTTPSFetcher
    from platform_core.signed_release import stage_signed_release


@unittest.skipIf(CryptoSigner is None, "install requirements-release.txt")
class LocalTlsTests(unittest.TestCase):
    def test_real_tls_certificate_and_signed_staging(self):
        files, payload = signed.SignedReleaseTests().fixture()
        requested = []

        class FixtureHandler(BaseHTTPRequestHandler):
            def do_GET(self):
                requested.append(self.path)
                if self.path == "/targets/redirect":
                    self.send_response(302)
                    self.send_header("Location", "/metadata/root.json")
                    self.end_headers()
                    return
                value = files.get(self.path)
                if value is None:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Length", str(len(value)))
                self.end_headers()
                self.wfile.write(value)

            def log_message(self, _fmt, *_args):
                pass

        with TemporaryDirectory() as tmp:
            directory = Path(tmp)
            cert_file, key_file = directory / "tls.pem", directory / "tls.key"
            key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
            subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Frontier Local Test")])
            now = datetime.now(timezone.utc)
            cert = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject)
                    .public_key(key.public_key()).serial_number(x509.random_serial_number())
                    .not_valid_before(now - timedelta(minutes=1)).not_valid_after(now + timedelta(days=1))
                    .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), critical=False)
                    .sign(key, hashes.SHA256()))
            cert_file.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
            key_file.write_bytes(key.private_bytes(serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
            with ThreadingHTTPServer(("127.0.0.1", 0), FixtureHandler) as server:
                server_tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                server_tls.load_cert_chain(cert_file, key_file)
                server.socket = server_tls.wrap_socket(server.socket, server_side=True)
                thread = threading.Thread(target=lambda: server.serve_forever(poll_interval=0.05), daemon=True)
                thread.start()
                try:
                    origin = f"https://127.0.0.1:{server.server_port}"
                    with self.assertRaises(DownloadError):
                        list(SameOriginHTTPSFetcher(origin).fetch(origin + "/metadata/root.json"))
                    self.assertEqual(requested, [])
                    fetcher = SameOriginHTTPSFetcher(origin)
                    # Test fixture only, not a production trust bypass.
                    fetcher._context.load_verify_locations(cafile=str(cert_file))
                    with self.assertRaises(DownloadError):
                        list(fetcher.fetch(origin + "/targets/redirect"))
                    self.assertEqual(requested, ["/targets/redirect"])
                    cache = directory / "cache"
                    cache.mkdir(mode=0o700)
                    updater = Updater(str(cache), fetcher.metadata_base, target_base_url=fetcher.targets_base,
                        bootstrap=files["/metadata/root.json"], fetcher=fetcher)
                    with stage_signed_release(updater, app_id=APP, channel=CHANNEL,
                                              platform="windows", arch="x86_64") as release:
                        self.assertEqual(release.path.read_bytes(), payload)
                    requested.clear()
                    bootstrap = directory / "test-root.json"
                    bootstrap.write_bytes(files["/metadata/root.json"])
                    with patch.dict(os.environ, {"SSL_CERT_FILE": str(cert_file)}):
                        with redirect_stdout(StringIO()) as output:
                            desktop.main(["--headless", "--feed", origin, "--feed-root", str(bootstrap),
                                          "--feed-cache", str(cache)])
                    result = json.loads(output.getvalue())
                    self.assertEqual([row["app_id"] for row in result], [APP])
                    self.assertFalse(result[0]["installable"])
                    self.assertFalse(result[0]["launchable"])
                    self.assertIn("/targets/catalog.json", requested)
                    self.assertTrue(all(path == "/targets/catalog.json" for path in requested
                                        if path.startswith("/targets/")))

                finally:
                    server.shutdown()
                    thread.join()
