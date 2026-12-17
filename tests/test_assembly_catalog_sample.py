"""Assembly Field exercises the generic offline catalog without gaining trust."""

import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from experiments.assembly.tools.build_catalog_sample import APP_ID, EXE, FILES, build_catalog
from platform_core.catalog import verify_local
from platform_core.local_windows_approval import LocalWindowsTestLaunch, read_local_windows_approval
from platform_core.version_store import VersionStore
from platform_core.windows_game_install import _cached_entry_digest


REPO = Path(__file__).resolve().parents[1]


class AssemblyCatalogSampleTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.source, self.output = root / "public export", root / "offline catalog"
        self.source.mkdir()
        # Header-shaped fixture only; never executed. Real Godot export is verified separately.
        self.pe = bytearray(90)
        self.pe[:2] = b"MZ"
        struct.pack_into("<I", self.pe, 60, 64)
        struct.pack_into("<4sH", self.pe, 64, b"PE\0\0", 0x8664)
        struct.pack_into("<H", self.pe, 88, 0x20B)
        for name in FILES:
            path = self.source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            published = REPO / "experiments/assembly" / name
            path.write_bytes(published.read_bytes() if name.startswith("upstream/") and published.is_file()
                             else b"public notice fixture")
        (self.source / EXE).write_bytes(self.pe)
        (self.source / "SOURCE-COMMIT.txt").write_text("a" * 40 + "\n", encoding="ascii")
        self.declare_digest()

    def declare_digest(self):
        sha = hashlib.sha256((self.source / EXE).read_bytes()).hexdigest()
        (self.source / "SHA256SUMS.txt").write_text(f"{sha}  {EXE}\n", encoding="ascii")

    def test_discovery_does_not_authorize_installation_or_require_uf(self):
        app = build_catalog(self.source, self.output)
        self.assertEqual(verify_local(self.output), (1, 1))
        manifest = json.loads((self.output / app["manifest"]).read_bytes())
        zip_path = self.output / manifest["artifacts"][0]["target"]
        with ZipFile(zip_path) as archive:
            self.assertEqual(set(archive.namelist()), set(FILES))
            self.assertEqual(archive.read(EXE), self.pe)
        view = subprocess.run(
            [sys.executable, "-X", "utf8", "-m", "desktop.app", "--headless",
             "--catalog", str(self.output)], cwd=REPO, capture_output=True,
            text=True, encoding="utf-8", timeout=15, check=True,
        )
        self.assertEqual(json.loads(view.stdout), [{
            "app_id": APP_ID, "channel": "preview", "title": APP_ID,
            "installable": False, "launchable": False,
        }])

    def test_standalone_catalog_bytes_do_not_supply_local_launch_approval(self):
        app = build_catalog(self.source, self.output)
        manifest_path = self.output / app["manifest"]
        manifest = json.loads(manifest_path.read_bytes())
        artifact = manifest["artifacts"][0]
        package = self.output / artifact["target"]
        self.assertEqual((app["app_id"], app["channel"], manifest["sequence"]),
                         ("mira-assembly-field", "preview", 1))

        owner_dir = self.source.parent / "owner-test"
        owner_dir.mkdir(mode=0o700)
        for metadata in (self.output / "catalog.json", manifest_path):
            raw = metadata.read_bytes()
            candidate = owner_dir / metadata.name
            candidate.write_bytes(raw)
            # An exact pin for public metadata does not turn a catalog or a
            # release manifest into a separate operator approval.
            with self.assertRaises(ValueError):
                read_local_windows_approval(candidate, expected_sha256=hashlib.sha256(raw).hexdigest())

        # The generic launch verifier must be able to check the exact member
        # list, including public upstream notices. No signature is assumed.
        sidecars = {name: hashlib.sha256((self.source / name).read_bytes()).hexdigest()
                    for name in FILES if name != EXE}
        self.assertEqual(_cached_entry_digest(package, EXE, sidecars), hashlib.sha256(self.pe).hexdigest())
        license_name = "upstream/GridSearch-LICENSE.txt"
        self.assertEqual((self.source / license_name).read_bytes(),
                         (REPO / "experiments/assembly" / license_name).read_bytes())
        with self.assertRaisesRegex(ValueError, "cached files differ"):
            _cached_entry_digest(package, EXE, {k: v for k, v in sidecars.items() if k != license_name})

        # A separate record for an unrelated app/channel cannot enable this
        # entry, even if that test record references identical release bytes.
        dummy = dict(schema=1, scope="mira-local-windows-test", app_id="unrelated-demo", channel="stable",
                     platform="windows", arch="x86_64", publisher_sha256="1" * 64, entrypoint=EXE,
                     versions=[dict(sequence=1, sha256=artifact["sha256"], sidecars=sidecars)])
        record = owner_dir / "independent-test-only.json"
        raw = json.dumps(dummy).encode()
        record.write_bytes(raw)
        approval = read_local_windows_approval(record, expected_sha256=hashlib.sha256(raw).hexdigest())
        store = VersionStore(owner_dir / "versions", approval.app_id, approval.channel)
        launch = LocalWindowsTestLaunch(approval, store, 1)
        with (patch("platform_core.local_windows_approval._windows_launch_supported", return_value=True),
              patch("platform_core.windows_game_install.subprocess.Popen") as process):
            self.assertFalse(launch.available(app))
            with self.assertRaisesRegex(ValueError, "not approved"):
                launch.start(app)
            process.assert_not_called()
        self.assertFalse(store.pointer.exists())
        self.assertFalse((store.home / "installed").exists())

    def test_bad_export_checksum_does_not_publish_catalog(self):
        (self.source / EXE).write_bytes(self.pe + b"changed after export")
        with self.assertRaises(ValueError):
            build_catalog(self.source, self.output)
        self.assertFalse(self.output.exists())

    def test_non_windows_or_wrong_architecture_is_not_labeled_windows_x64(self):
        struct.pack_into("<H", self.pe, 68, 0xAA64)
        (self.source / EXE).write_bytes(self.pe)
        self.declare_digest()
        with self.assertRaisesRegex(ValueError, "x86-64"):
            build_catalog(self.source, self.output)
        self.assertFalse(self.output.exists())

    def test_existing_output_is_not_replaced(self):
        self.output.mkdir()
        sentinel = self.output / "notes.txt"
        sentinel.write_bytes(b"keep")
        with self.assertRaisesRegex(ValueError, "new catalog"):
            build_catalog(self.source, self.output)
        self.assertEqual(list(self.output.iterdir()), [sentinel])
        self.assertEqual(sentinel.read_bytes(), b"keep")


if __name__ == "__main__":
    unittest.main()
