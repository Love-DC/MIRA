import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from desktop.app import load_catalog, read_model
from platform_core.catalog import read_json, validate_catalog, verify_local


class CatalogTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.apps = []

    def put(self, name, value):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value if isinstance(value, bytes) else json.dumps(value).encode("utf-8"))
        return path

    def add(self, app, platform, arch, kind, content):
        manifest = f"releases/{app}/preview.json"
        target = f"artifacts/{app}/preview/1/demo.{kind}"
        row = {"app_id": app, "channel": "preview", "manifest": manifest}
        release = {"schema": 1, "app_id": app, "channel": "preview", "sequence": 1, "version": "0.1-test",
                   "artifacts": [{"target": target, "platform": platform, "arch": arch, "kind": kind,
                                  "size": len(content), "sha256": hashlib.sha256(content).hexdigest()}]}
        self.apps.append(row)
        self.put("catalog.json", {"schema": 1, "apps": self.apps})
        self.put(manifest, release)
        return manifest, self.put(target, content)

    def test_empty_works_without_game(self):
        self.put("catalog.json", {"schema": 1, "apps": []})
        self.assertEqual(verify_local(self.root), (0, 0))
        self.assertEqual(read_model(load_catalog(self.root)), [])

    def test_two_unknown_apps_remain_data_only(self):
        self.add("meadow-notes", "windows", "x86_64", "zip", b"artifact bytes")
        self.add("quiet-clock", "linux", "arm64", "tar.gz", b"second artifact")
        self.assertEqual(verify_local(self.root), (2, 2))
        self.assertEqual([r["app_id"] for r in read_model(load_catalog(self.root))], ["meadow-notes", "quiet-clock"])
        self.assertTrue(all(not r["installable"] and not r["launchable"] for r in read_model(load_catalog(self.root))))

    def test_path_and_unknown_execution_fields_fail(self):
        manifest, _ = self.add("test-app", "windows", "x86_64", "zip", b"test")
        release = read_json(self.root / manifest)
        for field in ("command", "executable", "script"):
            with self.subTest(field=field):
                self.put(manifest, {**release, field: "do-not-run"})
                with self.assertRaises(ValueError):
                    verify_local(self.root)
        with self.assertRaises(ValueError):
            validate_catalog({"schema": 1, "apps": [{**self.apps[0], "manifest": "../outside"}]})

    def test_wrong_digest_and_missing_file_fail(self):
        _, path = self.add("test-app", "windows", "x86_64", "zip", b"test")
        path.write_bytes(b"nope")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            verify_local(self.root)
        path.unlink()
        with self.assertRaisesRegex(ValueError, "缺少文件"):
            verify_local(self.root)

    def test_duplicates_and_wrong_schema_types_fail(self):
        self.put("catalog.json", b'{"schema":1,"apps":[],"apps":[]}')
        with self.assertRaisesRegex(ValueError, "重复"):
            verify_local(self.root)
        self.put("catalog.json", {"schema": True, "apps": []})
        with self.assertRaises(ValueError):
            verify_local(self.root)
