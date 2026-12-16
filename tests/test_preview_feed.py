"""The actual publisher entry point and TUF launcher client round-trip."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

from platform_core.signed_release import stage_signed_release
from test_signed_release import APP, CHANNEL, MANIFEST, ORIGIN, PACKAGE, LocalFixture, CryptoSigner

if CryptoSigner is not None:
    from tuf.ngclient import Updater


@unittest.skipIf(CryptoSigner is None, "install requirements-release.txt")
class PreviewFeedTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source, self.output, self.cache = (self.root / p for p in ("input", "output", "cache"))
        self.cache.mkdir()
        self.package = self.source / PACKAGE
        self.package.parent.mkdir(parents=True)
        with ZipFile(self.package, "w") as archive:
            archive.writestr("hello.txt", "Offline preview, no native executable.")
        self.payload = self.package.read_bytes()
        self.manifest = self.source / MANIFEST
        self.manifest.parent.mkdir(parents=True)
        row = dict(app_id=APP, channel=CHANNEL, manifest=MANIFEST)
        release = dict(schema=1, app_id=APP, channel=CHANNEL, sequence=2, version="2-local", artifacts=[
            dict(target=PACKAGE, platform="windows", arch="x86_64", kind="zip", size=len(self.payload),
                 sha256=hashlib.sha256(self.payload).hexdigest())])
        self.manifest.write_text(json.dumps(release), encoding="utf-8")
        (self.source / "catalog.json").write_text(json.dumps(dict(schema=1, apps=[row])), encoding="utf-8")
        (self.source / "extra.txt").write_bytes(b"not declared")

    def publish(self, destination=None):
        return subprocess.run([sys.executable, "-m", "tools.build_preview_feed", str(self.source),
                               str(destination or self.output)], capture_output=True, encoding="utf-8",
                              timeout=15, env={**os.environ, "PYTHONUTF8": "1"})

    def test_cli_output_consumed_by_real_client(self):
        result = self.publish()
        self.assertEqual(result.returncode, 0, result.stderr)
        files = {"/" + p.relative_to(self.output).as_posix(): p.read_bytes()
                 for p in self.output.rglob("*") if p.is_file()}
        self.assertEqual(set(files), {"/targets/catalog.json", "/targets/" + MANIFEST, "/targets/" + PACKAGE,
                                      "/metadata/root.json", "/metadata/targets.json",
                                      "/metadata/snapshot.json", "/metadata/timestamp.json"})
        updater = Updater(str(self.cache), ORIGIN + "metadata/", target_base_url=ORIGIN + "targets/",
                          bootstrap=files["/metadata/root.json"], fetcher=LocalFixture(files))
        with stage_signed_release(updater, app_id=APP, channel=CHANNEL, platform="windows", arch="x86_64") as staged:
            self.assertEqual(staged.path.read_bytes(), self.payload)
            self.assertEqual(staged.sequence, 2)

    def test_bad_input_leaves_no_feed(self):
        self.package.write_bytes(self.payload[:-1] + bytes([self.payload[-1] ^ 1]))
        result = self.publish()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("SHA-256", result.stderr)
        self.assertFalse(self.output.exists())
        self.assertEqual(set(self.root.iterdir()), {self.source, self.cache})

    def test_new_identity_and_refusal_to_overwrite(self):
        result = self.publish()
        self.assertEqual(result.returncode, 0, result.stderr)
        bootstrap = (self.output / "metadata/root.json").read_bytes()
        result = self.publish()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual((self.output / "metadata/root.json").read_bytes(), bootstrap)
        second = self.root / "another"
        result = self.publish(second)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotEqual((second / "metadata/root.json").read_bytes(), bootstrap)
