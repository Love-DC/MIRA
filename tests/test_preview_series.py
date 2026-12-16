"""Build multiple signed feed revisions and reuse an actual TUF client cache."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from platform_core.signed_release import stage_signed_release
from test_signed_release import APP, CHANNEL, MANIFEST, ORIGIN, LocalFixture, CryptoSigner

if CryptoSigner is not None:
    from tuf.api.exceptions import RepositoryError
    from tuf.ngclient import Updater


@unittest.skipIf(CryptoSigner is None, "install requirements-release.txt")
class PreviewSeriesTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.output, self.cache = self.work / "feed", self.work / "cache"
        self.cache.mkdir()
        self.inputs = [self.create_source(n) for n in (8, 11, 17)]

    def create_source(self, sequence):
        root = self.work / f"input-{sequence}"
        path = f"artifacts/{APP}/{CHANNEL}/{sequence}/fixture.zip"
        payload = f"fixture-bytes-{sequence}".encode("ascii")
        artifact = dict(target=path, platform="windows", arch="x86_64", kind="zip",
                        size=len(payload), sha256=hashlib.sha256(payload).hexdigest())
        for name, data in {
            "catalog.json": json.dumps(dict(schema=1, apps=[
                dict(app_id=APP, channel=CHANNEL, manifest=MANIFEST)])).encode(),
            MANIFEST: json.dumps(dict(schema=1, app_id=APP, channel=CHANNEL, sequence=sequence,
                                      version=f"{sequence}.0-test", artifacts=[artifact])).encode(),
            path: payload,
        }.items():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_bytes(data)
        return root

    def build(self):
        args = [sys.executable, "-m", "tools.build_preview_feed", str(self.inputs[0]), str(self.output)]
        for source in self.inputs[1:]:
            args += ["--next", str(source)]
        return subprocess.run(args, capture_output=True, encoding="utf-8", timeout=15,
                              env={**os.environ, "PYTHONUTF8": "1"})

    def stage(self, number, **kwargs):
        feed = self.output / str(number)
        files = {"/" + path.relative_to(feed).as_posix(): path.read_bytes()
                 for path in feed.rglob("*") if path.is_file()}
        return stage_signed_release(
            Updater(str(self.cache), ORIGIN + "metadata/", target_base_url=ORIGIN + "targets/",
                    bootstrap=self.bootstrap, fetcher=LocalFixture(files)),
            app_id=APP, channel=CHANNEL, platform="windows", arch="x86_64", **kwargs)

    def test_a_b_c_same_root_persistent_client_and_stale_revision_refused(self):
        result = self.build()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.bootstrap = (self.output / "1/metadata/root.json").read_bytes()
        high = 0
        for number, sequence in enumerate((8, 11, 17), start=1):
            self.assertEqual((self.output / str(number) / "metadata/root.json").read_bytes(), self.bootstrap)
            with self.stage(number, highest_sequence=high) as release:
                self.assertEqual(release.sequence, sequence)
                self.assertEqual(release.path.read_bytes(), f"fixture-bytes-{sequence}".encode())
            for role in ("timestamp", "snapshot", "targets"):
                self.assertEqual(json.loads((self.cache / f"{role}.json").read_bytes())["signed"]["version"],
                                 number)
            high = sequence
        # Client must refuse older, still correctly-signed TUF metadata regardless of app ledger.
        with self.assertRaises(RepositoryError), self.stage(2):
            self.fail("stale TUF revision accepted")

    def test_failed_last_revision_leaves_no_feed(self):
        (self.inputs[-1] / MANIFEST).unlink()
        result = self.build()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertFalse(self.output.exists())
        self.assertEqual(set(self.work.iterdir()), {*self.inputs, self.cache})
