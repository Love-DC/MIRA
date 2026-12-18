import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from mods.import_package import import_package
from tools.mod_creator import archive, validate


class ModPresetReviewCLITests(unittest.TestCase):
    def test_review_reports_exact_missing_pin_and_ready_plan_without_library_writes(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            vault = root / "empty recipient vault"
            manifest = root / "creator.json"
            manifest.write_text('{"schema":1,"id":"studio.flax","version":2,'
                                '"default_enabled":false,"provider":"content"}', encoding="utf-8")
            data, desc = validate(manifest)
            package = root / "朋友的亚麻.zip"
            package.write_bytes(archive(data, desc))
            preset = root / "朋友的预设.json"
            pin = {"version": 2, "sha256": desc["sha256"], "enabled": True}
            preset.write_text(json.dumps({"schema": 1, "pins": {"studio.flax": pin}}), encoding="utf-8")
            original_preset = preset.read_bytes()
            original_package = package.read_bytes()

            def check(*flags):
                return subprocess.run(
                    [sys.executable, "-m", "mods.library_profiles", *flags, str(vault), str(preset)],
                    capture_output=True, encoding="utf-8",
                )

            default_missing = check()
            self.assertEqual(default_missing.returncode, 1)
            self.assertEqual(default_missing.stdout, "")
            reviewed = check("--review")
            self.assertEqual(reviewed.returncode, 0, reviewed.stderr)
            self.assertEqual(json.loads(reviewed.stdout), {
                "missing": [{"id": "studio.flax", "version": 2, "sha256": desc["sha256"]}], "plan": None,
            })
            self.assertNotIn(str(root), reviewed.stdout)
            self.assertFalse(vault.exists())

            vault.mkdir(mode=0o700)
            import_package(package, vault)
            before = {item.name: item.read_bytes() for item in vault.iterdir()}
            ready = check("--review")
            planned = check()
            self.assertEqual(ready.returncode, 0, ready.stderr)
            self.assertEqual(planned.returncode, 0, planned.stderr)
            self.assertEqual(json.loads(ready.stdout), {"missing": [], "plan": json.loads(planned.stdout)})
            self.assertEqual(before, {item.name: item.read_bytes() for item in vault.iterdir()})
            self.assertEqual(preset.read_bytes(), original_preset)
            self.assertEqual(package.read_bytes(), original_package)
