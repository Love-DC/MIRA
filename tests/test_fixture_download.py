from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from zipfile import ZipFile

try:
    from platform_core.fixture_download import stage_fixture
except ImportError:
    stage_fixture = None


@unittest.skipUnless(stage_fixture, "requires TUF")
class FixtureDownloadTests(unittest.TestCase):
    def test_signed_stage_handoff_still_requires_exact_slot_and_refuses_overwrite(self):
        with TemporaryDirectory() as root:
            root = Path(root)
            artifact = root / "package.zip"
            with ZipFile(artifact, "w") as archive:
                archive.writestr("platform-check.exe", b"known test bytes")
            target = root / "A"
            target.mkdir(mode=0o700)

            @contextmanager
            def stage(updater, **kwargs):
                self.assertEqual(kwargs, dict(app_id="platform-check", channel="preview",
                                              platform="windows", arch="x86_64", highest_sequence=1))
                yield SimpleNamespace(path=artifact, kind="zip")

            pins = {"Windows": dict(A=sha256(b"known test bytes").hexdigest(), B="0" * 64)}
            with patch("platform_core.fixture_download.stage_signed_release", stage), patch(
                    "platform_core.fixture_download.PINS", pins):
                with self.assertRaises(ValueError):
                    stage_fixture(None, "B", target, highest_sequence=1)
                self.assertFalse((target / "platform-check.exe").exists())
                self.assertEqual(stage_fixture(None, "A", target, highest_sequence=1).read_bytes(),
                                 b"known test bytes")
                with self.assertRaises(FileExistsError):
                    stage_fixture(None, "A", target, highest_sequence=1)
                with ZipFile(artifact, "a") as archive:
                    archive.writestr("readme.txt", "unrequested file")
                with self.assertRaises(ValueError):
                    stage_fixture(None, "A", target, highest_sequence=1)

    def test_real_signed_feed_yields_only_the_pinned_fixture(self):
        import json
        from test_signed_release import APP, CHANNEL, MANIFEST, ORIGIN, PACKAGE, LocalFixture
        from tools.build_preview_feed import build_preview_feed
        from tuf.ngclient import Updater

        with TemporaryDirectory() as work:
            root = Path(work)
            source = root / "source"
            keyfeed = root / "feed"
            cache = root / "cache"
            target = root / "A"
            for directory in (cache, target):
                directory.mkdir(mode=0o700)
            binary = b"signed test fixture; not an executable"
            archive_path = source / PACKAGE
            archive_path.parent.mkdir(parents=True)
            with ZipFile(archive_path, "w") as archive:
                archive.writestr("platform-check.exe", binary)
            packed = archive_path.read_bytes()
            manifest = source / MANIFEST
            manifest.parent.mkdir(parents=True)
            manifest.write_text(json.dumps(dict(schema=1, app_id=APP, channel=CHANNEL, sequence=2,
                version="2-local", artifacts=[dict(target=PACKAGE, platform="windows", arch="x86_64",
                    kind="zip", size=len(packed), sha256=sha256(packed).hexdigest())])), encoding="utf-8")
            (source / "catalog.json").write_text(json.dumps(dict(schema=1, apps=[
                dict(app_id=APP, channel=CHANNEL, manifest=MANIFEST)])), encoding="utf-8")
            build_preview_feed(source, keyfeed)
            files = {"/" + p.relative_to(keyfeed).as_posix(): p.read_bytes()
                     for p in keyfeed.rglob("*") if p.is_file()}
            updater = Updater(str(cache), ORIGIN + "metadata/", target_base_url=ORIGIN + "targets/",
                              bootstrap=files["/metadata/root.json"], fetcher=LocalFixture(files))
            with patch("platform_core.fixture_download.PINS", {"Windows": {"A": sha256(binary).hexdigest()}}):
                self.assertEqual(stage_fixture(updater, "A", target, highest_sequence=1).read_bytes(), binary)
