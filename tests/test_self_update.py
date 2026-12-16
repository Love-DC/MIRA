import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from test_signed_release import CryptoSigner, LocalFixture, ORIGIN

if CryptoSigner is not None:
    from tuf.api.exceptions import RepositoryError
    from tuf.ngclient import Updater

    from platform_core.self_update import https_plan, preflight
    from tools.build_preview_feed import build_preview_feed


@unittest.skipIf(CryptoSigner is None, "install requirements-release.txt")
class SelfUpdateTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.installed = self.work / "installed-marker"
        self.installed.write_bytes(b"installed platform unchanged")

    def feed(self, app):
        source, output = self.work / "source", self.work / "feed"
        manifest = f"releases/{app}/preview.json"
        target = f"artifacts/{app}/preview/4/installer.zip"
        body = b"opaque fixture: never executable"
        entries = {
            "catalog.json": {"schema": 1, "apps": [
                {"app_id": app, "channel": "preview", "manifest": manifest}]},
            manifest: {"schema": 1, "app_id": app, "channel": "preview", "sequence": 4,
                       "version": "4-test", "artifacts": [
                           {"target": target, "platform": "windows", "arch": "x86_64",
                            "kind": "zip", "size": len(body),
                            "sha256": hashlib.sha256(body).hexdigest()}]}}
        for name, data in {**{p: json.dumps(v).encode() for p, v in entries.items()}, target: body}.items():
            path = source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        build_preview_feed(source, output)
        self.cache = self.work / "cache"
        self.cache.mkdir(mode=0o700)
        self.root_file = output / "metadata/root.json"
        self.targets = {"/" + path.relative_to(output).as_posix(): path.read_bytes()
                        for path in output.rglob("*") if path.is_file()}
        return "/targets/" + target

    def updater(self):
        return Updater(str(self.cache), ORIGIN + "metadata/", target_base_url=ORIGIN + "targets/",
                       bootstrap=self.root_file.read_bytes(), fetcher=LocalFixture(self.targets))

    def assert_intact(self):
        self.assertEqual(self.installed.read_bytes(), b"installed platform unchanged")

    def test_actual_signed_update_and_replay(self):
        name = self.feed("mira")
        plan = preflight(self.updater(), highest_sequence=3)
        self.assertEqual(plan["activation"], "not-performed")
        self.assertEqual(plan["sequence"], 4)
        self.assertEqual(plan["sha256"], hashlib.sha256(self.targets[name]).hexdigest())
        self.assertNotIn("path", plan)
        with self.assertRaises(ValueError):
            preflight(self.updater(), highest_sequence=4)
        self.assert_intact()

    def test_other_signed_application_is_not_a_platform_update(self):
        self.feed("platform-check")
        with self.assertRaises(ValueError):
            preflight(self.updater(), highest_sequence=3)
        self.assert_intact()

    def test_tampered_target_and_untrusted_root_refused(self):
        name = self.feed("mira")
        self.targets[name] = b"!" * len(self.targets[name])
        with self.assertRaises(RepositoryError):
            preflight(self.updater(), highest_sequence=3)
        with self.assertRaisesRegex(ValueError, "fingerprint"):
            https_plan(ORIGIN, root_file=self.root_file, root_sha256="0"*64,
                       cache=self.cache, highest_sequence=3)
        self.assert_intact()
