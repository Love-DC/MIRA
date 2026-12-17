"""Two independent disposable feed publishers using real loopback TLS."""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from functools import partial
from hashlib import sha256
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import ip_address
import json
import os
from pathlib import Path
import ssl
import subprocess
import sys
import tempfile
from threading import Thread
import unittest
from zipfile import ZipFile

from test_signed_release import CryptoSigner

if CryptoSigner is not None:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID
    from tools.build_preview_feed import build_preview_feed


@contextmanager
def serve_local(directory, cert_directory, requests):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "MIRA local test only")])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=1)).not_valid_after(now + timedelta(days=1))
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ip_address("127.0.0.1"))]), critical=False)
            .sign(key, hashes.SHA256()))
    cert_path = cert_directory / "tls-test.pem"
    key_path = cert_directory / "tls-test.key"
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))

    class Handler(SimpleHTTPRequestHandler):
        def do_GET(self):
            requests.append(self.path)
            super().do_GET()

        def log_message(self, *_args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=str(directory))) as server:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(cert_path, key_path)
        server.socket = ctx.wrap_socket(server.socket, server_side=True)
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        try:
            yield f"https://127.0.0.1:{server.server_port}", cert_path
        finally:
            server.shutdown()
            thread.join()


def build_local(directory, app_id):
    directory.mkdir()
    source = directory / "source"
    manifest = f"releases/{app_id}/preview.json"
    artifact = f"artifacts/{app_id}/preview/1/check.zip"
    (source / artifact).parent.mkdir(parents=True)
    with ZipFile(source / artifact, "w") as package:
        package.writestr("README.txt", f"Data-only fixture for {app_id}")
    data = (source / artifact).read_bytes()
    row = {"app_id": app_id, "channel": "preview", "manifest": manifest}
    release = {"schema": 1, "app_id": app_id, "channel": "preview", "sequence": 1, "version": "0.1-test",
               "artifacts": [{"target": artifact, "platform": "windows", "arch": "x86_64", "kind": "zip",
                              "size": len(data), "sha256": sha256(data).hexdigest()}]}
    (source / manifest).parent.mkdir(parents=True)
    (source / manifest).write_text(json.dumps(release), encoding="utf-8")
    (source / "catalog.json").write_text(json.dumps({"schema": 1, "apps": [row]}), encoding="utf-8")
    output = directory / "feed"
    build_preview_feed(source, output)
    return output


def discover(feed_url, root, ca, cache):
    cache.mkdir(mode=0o700)
    return subprocess.run(
        [sys.executable, "-m", "desktop.app", "--headless", "--feed", feed_url, "--feed-root", str(root),
         "--feed-cache", str(cache)],
        env={**os.environ, "SSL_CERT_FILE": str(ca), "PYTHONUTF8": "1"},
        capture_output=True, encoding="utf-8", timeout=10,
    )


@unittest.skipIf(CryptoSigner is None, "install requirements-release.txt")
class TwoLocalPublishersTests(unittest.TestCase):
    def test_two_local_feeds_are_discoverable_with_independent_roots(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            east, west = home / "east", home / "west"
            east_feed = build_local(east, "platform-check")
            west_feed = build_local(west, "community-check")
            east_root = east_feed / "metadata/root.json"
            west_root = west_feed / "metadata/root.json"
            self.assertNotEqual(east_root.read_bytes(), west_root.read_bytes())
            east_requests, west_requests = [], []
            with serve_local(east_feed, east, east_requests) as (east_url, east_cert):
                with serve_local(west_feed, west, west_requests) as (west_url, west_cert):
                    self.assertNotEqual(east_url, west_url)
                    for directory, url, root, cert, expected, requests in (
                        (east, east_url, east_root, east_cert, "platform-check", east_requests),
                        (west, west_url, west_root, west_cert, "community-check", west_requests),
                    ):
                        result = discover(url, root, cert, directory / "cache")
                        self.assertEqual(result.returncode, 0, result.stderr)
                        rows = json.loads(result.stdout)
                        self.assertEqual([row["app_id"] for row in rows], [expected])
                        self.assertFalse(rows[0]["installable"])
                        self.assertFalse(rows[0]["launchable"])
                        self.assertEqual([path for path in requests if path.startswith("/targets/")],
                                         ["/targets/catalog.json"])
                    west_requests.clear()
                    wrong_root = discover(west_url, east_root, west_cert, west / "wrong-root-cache")
                    self.assertNotEqual(wrong_root.returncode, 0)
                    self.assertEqual(wrong_root.stdout.strip(), "")
                    self.assertFalse(any(path.startswith("/targets/") for path in west_requests))
