import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from mods.library_profiles import plan_library_selection, review_library_preset
from mods.profile import DependencyNotSelected, DependencyVersionMismatch, Invalid


class ModLibraryProfilesTests(unittest.TestCase):
    def run_cli(self, *args, ok=True):
        proc = subprocess.run([sys.executable, "-m", *map(str, args)], text=True, capture_output=True)
        self.assertEqual(proc.returncode, 0 if ok else 1, proc.stderr)
        return proc.stdout

    def test_review_checks_enabled_limit_before_requesting_missing_packages(self):
        with tempfile.TemporaryDirectory() as tmp:
            library = Path(tmp) / "absent"
            preset = Path(tmp) / "preset.json"
            pins = {f"studio.mod{i}": {"version": 1, "sha256": f"{i:064x}", "enabled": True}
                    for i in range(33)}
            preset.write_text(json.dumps({"schema": 1, "pins": pins}))
            with self.assertRaisesRegex(Invalid, "too many enabled modules"):
                review_library_preset(library, preset)

            pins["studio.mod32"]["enabled"] = False
            preset.write_text(json.dumps({"schema": 1, "pins": pins}))
            review = review_library_preset(library, preset)
            self.assertIsNone(review["plan"])
            self.assertEqual([entry["id"] for entry in review["missing"]], sorted(pins))
            self.assertFalse(library.exists())

    def test_creator_import_and_reuse_exact_profiles(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            library = root / "private"
            library.mkdir(mode=0o700)
            pins = {}
            for ident, version, deps in [("studio.flax", 1, {}), ("studio.loom", 1, {"studio.flax": 1}),
                                         ("studio.flax", 2, {})]:
                source = root / "manifest.json"
                archive = root / f"{ident}-{version}.zip"
                data = json.loads(self.run_cli("tools.mod_creator", "template", ident))
                data.update(version=version, requires=deps)
                source.write_text(json.dumps(data))
                self.run_cli("tools.mod_creator", "pack", source, archive)
                spec = json.loads(self.run_cli("mods.import_package", archive, library))
                pins[ident, version] = {"version": version, "sha256": spec["sha256"], "enabled": True}

            first, second = root / "one.json", root / "two.json"
            flax1, flax2, loom = pins["studio.flax", 1], pins["studio.flax", 2], pins["studio.loom", 1]

            def plan(path, chosen, ok=True):
                path.write_text(json.dumps({"schema": 1, "pins": chosen}))
                output = self.run_cli("mods.library_profiles", library, path, ok=ok)
                return json.loads(output) if ok else output

            before = {p.name: p.read_bytes() for p in library.iterdir()}
            a = plan(first, {"studio.loom": loom, "studio.flax": flax1})
            self.assertEqual([item["id"] for item in a["ordered"]], ["studio.flax", "studio.loom"])
            self.assertEqual(a["ordered"][0]["file"], flax1["sha256"] + ".json")
            b = plan(second, {"studio.flax": flax2, "studio.loom": dict(loom, enabled=False)})
            self.assertEqual([item["version"] for item in b["ordered"]], [2])
            self.assertEqual(b["disabled"], ["studio.loom"])
            self.assertEqual(json.loads(self.run_cli("mods.library_profiles", library, first)), a)
            wrong = {"schema": 1, "pins": {"studio.flax": flax2, "studio.loom": loom}}
            with self.assertRaises(DependencyVersionMismatch) as issue:
                plan_library_selection(library, wrong)
            error = issue.exception
            self.assertEqual((error.module_id, error.dependency_id, error.required_version, error.selected_version),
                             ("studio.loom", "studio.flax", 1, 2))
            self.assertNotIn(str(library), str(error))
            with self.assertRaises(DependencyNotSelected):
                plan_library_selection(library, {"schema": 1, "pins": {"studio.loom": loom}})
            second.write_text(json.dumps(wrong))
            result = subprocess.run([sys.executable, "-m", "mods.library_profiles", str(library), str(second)],
                                    text=True, capture_output=True)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stdout, "")
            self.assertIn("studio.loom: studio.flax must be version 1 (selected 2)", result.stderr)
            self.assertFalse(plan(second, {"studio.flax": dict(flax2, version=3)}, ok=False))
            self.assertEqual(before, {p.name: p.read_bytes() for p in library.iterdir()})
            target = library / (flax1["sha256"] + ".json")
            target.write_bytes(target.read_bytes() + b" ")
            self.assertFalse(self.run_cli("mods.library_profiles", library, first, ok=False))
