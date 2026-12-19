"""Exercise the publisher CLI without trusting or executing its input."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

from platform_core.catalog import read_json, verify_local
from platform_core.signed_release import stage_signed_release
from test_signed_release import CryptoSigner, LocalFixture, ORIGIN

if CryptoSigner is not None:
    from tuf.ngclient import Updater


APP, CHANNEL = "independent-scout", "preview"


class WindowsReleaseTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source, self.output = self.root / "我的预览.zip", self.root / "staged"
        with ZipFile(self.source, "w") as archive:
            archive.writestr("hello.txt", "Data only; never executed.")
        self.payload = self.source.read_bytes()

    def cli(self, module, *args):
        return subprocess.run([sys.executable, "-m", module, *map(str, args)], capture_output=True,
                              encoding="utf-8", timeout=15, env={**os.environ, "PYTHONUTF8": "1"})

    def stage(self, *options):
        return self.cli("tools.stage_windows_release", self.source, self.output,
                        "--app-id", APP, "--channel", CHANNEL, "--sequence", 7, "--version", "0.1.0", *options)

    def test_real_layout_and_no_overwrite(self):
        result = self.stage()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(verify_local(self.output), (1, 1))
        manifest = self.output / f"releases/{APP}/{CHANNEL}.json"
        artifact = read_json(manifest)["artifacts"][0]
        self.assertEqual(artifact["target"], f"artifacts/{APP}/{CHANNEL}/7/windows-x64.zip")
        self.assertEqual((artifact["platform"], artifact["arch"], artifact["kind"]), ("windows", "x86_64", "zip"))
        self.assertEqual((artifact["size"], artifact["sha256"]),
                         (len(self.payload), hashlib.sha256(self.payload).hexdigest()))
        self.assertEqual((self.output / artifact["target"]).read_bytes(), self.payload)
        self.assertEqual(self.source.read_bytes(), self.payload)
        original = manifest.read_bytes()
        self.assertEqual(self.stage().returncode, 1)
        self.assertEqual(manifest.read_bytes(), original)

    def test_one_zip_is_enough_to_see_a_read_only_library_entry(self):
        result = self.stage()
        self.assertEqual(result.returncode, 0, result.stderr)
        browse = self.cli("desktop.app", "--catalog", self.output, "--headless")
        self.assertEqual(browse.returncode, 0, browse.stderr)
        self.assertEqual(json.loads(browse.stdout), [dict(app_id=APP, channel=CHANNEL, title=APP,
                              installable=False, launchable=False)])
        self.assertFalse((self.output / "metadata").exists())

    def test_non_zip_and_directory_only_leave_no_output_or_scratch(self):
        self.source.write_bytes(b"not a zip")
        self.assertEqual(self.stage().returncode, 1)
        self.assertEqual(set(self.root.iterdir()), {self.source})
        with ZipFile(self.source, "w") as archive:
            archive.writestr("empty/", "")
        before = self.source.read_bytes()
        self.assertEqual(self.stage().returncode, 1)
        self.assertEqual(set(self.root.iterdir()), {self.source})
        self.assertEqual(self.source.read_bytes(), before)

    def test_optional_preapproval_layout_accepts_exact_multifile_package_without_executing(self):
        with ZipFile(self.source, "w") as archive:
            archive.writestr("Scout.exe", "placeholder, deliberately not an executable")
            archive.writestr("assets/", "")
            archive.writestr("assets/Scout.pck", "fixture map data")
            archive.writestr("readme.txt", "fixture instructions")
        original = self.source.read_bytes()
        result = self.stage("--expect-entrypoint", "Scout.exe",
                            "--expect-sidecar", "assets/Scout.pck", "--expect-sidecar", "readme.txt")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("未解包或执行", result.stdout)
        self.assertIn("不授予安装许可", result.stdout)
        artifact = read_json(self.output / f"releases/{APP}/{CHANNEL}.json")["artifacts"][0]
        self.assertEqual((self.output / artifact["target"]).read_bytes(), original)
        self.assertFalse(any(path.name == "Scout.exe" for path in self.output.rglob("*")))
        self.assertFalse((self.output / "metadata").exists())

    def test_expected_layout_refuses_extra_folder_missing_and_extra_sidecars_atomically(self):
        for label, members in (
            ("wrapped", ("game/Scout.exe", "game/assets/Scout.pck")),
            ("missing", ("Scout.exe",)),
            ("extra", ("Scout.exe", "assets/Scout.pck", "support.txt")),
            ("empty stray folder", ("Scout.exe", "assets/Scout.pck", "unused/")),
        ):
            with self.subTest(label=label):
                with ZipFile(self.source, "w") as archive:
                    for name in members:
                        archive.writestr(name, "" if name.endswith("/") else "not a runnable fixture")
                before = self.source.read_bytes()
                result = self.stage("--expect-entrypoint", "Scout.exe", "--expect-sidecar", "assets/Scout.pck")
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertEqual(set(self.root.iterdir()), {self.source})
                self.assertEqual(self.source.read_bytes(), before)

    def test_explicit_sidecars_require_an_entrypoint_and_no_duplicate_names(self):
        self.assertEqual(self.stage("--expect-sidecar", "hello.txt").returncode, 1)
        self.assertEqual(self.stage("--expect-entrypoint", "hello.exe",
                                    "--expect-sidecar", "HELLO.EXE").returncode, 1)
        self.assertEqual(set(self.root.iterdir()), {self.source})

    @unittest.skipIf(CryptoSigner is None, "install requirements-release.txt")
    def test_unlisted_id_round_trips_through_existing_real_tuf_client(self):
        result = self.stage()
        self.assertEqual(result.returncode, 0, result.stderr)
        feed, cache = self.root / "feed", self.root / "cache"
        cache.mkdir()
        result = self.cli("tools.build_preview_feed", self.output, feed)
        self.assertEqual(result.returncode, 0, result.stderr)
        files = {"/" + p.relative_to(feed).as_posix(): p.read_bytes()
                 for p in feed.rglob("*") if p.is_file()}
        updater = Updater(str(cache), ORIGIN + "metadata/", target_base_url=ORIGIN + "targets/",
                          bootstrap=files["/metadata/root.json"], fetcher=LocalFixture(files))
        with stage_signed_release(updater, app_id=APP, channel=CHANNEL, platform="windows", arch="x86_64") as staged:
            self.assertEqual(staged.path.read_bytes(), self.payload)
            self.assertEqual(staged.sequence, 7)
