import asyncio
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from platform_core.signed_release import StagedRelease
from platform_core.version_store import VersionStore


class VersionStatusCLI(unittest.TestCase):
    def test_no_mutation_and_detects_tampering(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "cache"

            def cli(app="platform-check"):
                return subprocess.run([sys.executable, "-m", "tools.version_status",
                    str(home), app, "preview"], capture_output=True, text=True, encoding="utf-8",
                    cwd=Path(__file__).resolve().parents[1])

            self.assertEqual(cli().returncode, 1)
            self.assertFalse(home.exists())
            store = VersionStore(home, "platform-check", "preview")
            empty = cli()
            self.assertEqual(empty.returncode, 0, empty.stderr)
            self.assertIsNone(json.loads(empty.stdout)["cached_current"])
            self.assertFalse(store.pointer.exists())

            for sequence in (1, 2):
                payload = f"opaque cache entry {sequence}".encode()
                artifact = root / "source"
                artifact.write_bytes(payload)
                release = StagedRelease("platform-check", "preview", f"0.{sequence}", sequence,
                                        "zip", sha256(payload).hexdigest(), artifact)
                asyncio.run(store.activate(release, validate=lambda p, r: True, health=lambda p, r: True))
            before = store.pointer.read_bytes()
            status = cli()
            self.assertEqual(status.returncode, 0, status.stderr)
            data = json.loads(status.stdout)
            self.assertEqual(data["scope"], "artifact-cache-only")
            self.assertTrue(data["current_verified"])
            self.assertEqual(data["cached_current"]["sha256"], release.sha256)
            self.assertEqual(data["cached_previous"]["sequence"], 1)
            self.assertEqual(data["highest_sequence"], 2)
            self.assertEqual(cli("another").returncode, 1)
            (store.blobs / release.sha256).write_bytes(bytes(len(payload)))
            self.assertEqual(cli().returncode, 1)
            self.assertEqual(store.pointer.read_bytes(), before)
