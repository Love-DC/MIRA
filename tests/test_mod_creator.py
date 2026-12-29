import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

from mods.import_package import verify_package
from mods.profile import MAX, plan
from tools.mod_creator import canonical, template_payload

ROOT = Path(__file__).resolve().parents[1]


class ModCreatorTests(unittest.TestCase):
    def invoke(self, *args):
        return subprocess.run([sys.executable, "-m", "tools.mod_creator", *map(str, args)],
                              cwd=ROOT, capture_output=True, check=False)

    def test_cli_package_is_reproducible_and_compatible_with_profile(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "draft.json"
            template = self.invoke("template", "farm.flax")
            self.assertEqual(template.returncode, 0, template.stderr)
            data = json.loads(template.stdout)
            data["plants"] = [{"id": 3, "name": "亚麻", "color": "#AABB50", "weight": 0.1,
                                "harvest": "crop.flax"}]
            source.write_text(json.dumps(data, indent=2), encoding="utf-8")
            first = root / "a.zip"
            second = root / "b.zip"
            self.assertEqual(self.invoke("pack", source, first).returncode, 0)
            source.write_text(json.dumps(data, sort_keys=True, ensure_ascii=False), encoding="utf-8")
            self.assertEqual(self.invoke("pack", source, second).returncode, 0)
            self.assertEqual(first.read_bytes(), second.read_bytes())
            entry = json.loads(self.invoke("validate", source).stdout)
            with zipfile.ZipFile(first) as bundle:
                self.assertEqual(bundle.namelist(), ["catalog.json", "farm.flax.json"])
                content = bundle.read("farm.flax.json")
                self.assertEqual(hashlib.sha256(content).hexdigest(), entry["sha256"])
                self.assertEqual(json.loads(content), data)
                for name in bundle.namelist():
                    (root / name).write_bytes(bundle.read(name))
            (root / "profile.json").write_text('{"schema":1,"states":{"farm.flax":true}}')
            self.assertEqual(plan(root)["ordered"][0]["id"], "farm.flax")

    def test_animal_manifest_round_trips_as_data_without_enabling(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            draft = root / "animals.json"
            package = root / "dune-hopper.zip"
            library = root / "library"
            library.mkdir(mode=0o700)
            template = self.invoke("template", "studio.dune_hopper", "--animals")
            self.assertEqual(template.returncode, 0, template.stderr)
            data = json.loads(template.stdout)
            self.assertEqual(set(data), {"schema", "id", "version", "default_enabled", "provider", "animals"})
            self.assertEqual(data["animals"], [])
            data["animals"].append({
                "key": "studio.dune_hopper", "species_id": 6, "name": "Dune hopper",
                "template": "wild_herbivore", "appearance": "coat.teal",
            })
            draft.write_text(json.dumps(data), encoding="utf-8")
            packed = self.invoke("pack", draft, package)
            self.assertEqual(packed.returncode, 0, packed.stderr)
            with zipfile.ZipFile(package) as bundle:
                self.assertEqual(bundle.namelist(), ["catalog.json", "studio.dune_hopper.json"])
                original = bundle.read("studio.dune_hopper.json")
            imported = subprocess.run(
                [sys.executable, "-m", "mods.import_package", str(package), str(library)],
                cwd=ROOT, capture_output=True, check=False,
            )
            self.assertEqual(imported.returncode, 0, imported.stderr)
            record = json.loads(imported.stdout)
            expected = library / (hashlib.sha256(original).hexdigest() + ".json")
            self.assertEqual(record["id"], data["id"])
            self.assertEqual(record["sha256"], expected.stem)
            self.assertEqual(list(library.iterdir()), [expected])
            self.assertEqual(expected.read_bytes(), original)
            self.assertEqual(json.loads(original), data)

            for invalid in ({"animals": data["animals"][0]}, {"animals": ["dune_hopper"]},
                            {"script": "loader.gd"}):
                with self.subTest(invalid=invalid):
                    bad_output = root / "not-created.zip"
                    draft.write_text(json.dumps({**data, **invalid}), encoding="utf-8")
                    failed = self.invoke("pack", draft, bad_output)
                    self.assertEqual(failed.returncode, 1, failed.stderr)
                    self.assertFalse(bad_output.exists())

    def test_item_manifest_round_trips_as_data_without_enabling(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            draft = root / "items.json"
            package = root / "stamped-clay.zip"
            library = root / "library"
            library.mkdir(mode=0o700)
            template = self.invoke("template", "studio.stamped_clay", "--items")
            self.assertEqual(template.returncode, 0, template.stderr)
            empty = json.loads(template.stdout)
            self.assertEqual(empty, {"schema": 1, "id": "studio.stamped_clay", "version": 1,
                                     "default_enabled": False, "provider": "content", "items": []})
            draft.write_text(json.dumps(empty), encoding="utf-8")
            self.assertEqual(self.invoke("validate", draft).returncode, 0)
            mod = {**empty, "items": [{"id": "studio.clay_token", "name": "Clay token"},
                                     {"id": "studio.berry_tile", "name": "Berry tile", "nutrition": 0.5}]}
            draft.write_text(json.dumps(mod), encoding="utf-8")
            packed = self.invoke("pack", draft, package)
            self.assertEqual(packed.returncode, 0, packed.stderr)
            with zipfile.ZipFile(package) as bundle:
                self.assertEqual(bundle.namelist(), ["catalog.json", "studio.stamped_clay.json"])
                original = bundle.read("studio.stamped_clay.json")
            received = subprocess.run(
                [sys.executable, "-m", "mods.import_package", str(package), str(library)],
                cwd=ROOT, capture_output=True, check=False)
            self.assertEqual(received.returncode, 0, received.stderr)
            digest = hashlib.sha256(original).hexdigest()
            self.assertEqual(json.loads(received.stdout)["sha256"], digest)
            self.assertEqual(list(library.iterdir()), [library / (digest + ".json")])
            self.assertEqual((library / (digest + ".json")).read_bytes(), original)
            self.assertEqual(json.loads(original), mod)
            for malformed in ({"items": {"id": "studio.bad"}}, {"items": [13]},
                              {"items": None}, {"script": "unknown.gd"}):
                with self.subTest(malformed=malformed):
                    draft.write_text(json.dumps({**mod, **malformed}), encoding="utf-8")
                    missing = root / "not-created.zip"
                    rejected = self.invoke("pack", draft, missing)
                    self.assertEqual(rejected.returncode, 1, rejected.stderr)
                    self.assertFalse(missing.exists())

    def test_building_manifest_round_trips_as_uninterpreted_data(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            draft = root / "building.json"
            package = root / "demo-building.zip"
            library = root / "library"
            library.mkdir(mode=0o700)
            template = self.invoke("template", "studio.paper_building", "--buildings")
            self.assertEqual(template.returncode, 0, template.stderr)
            data = json.loads(template.stdout)
            self.assertEqual(data, {"schema": 1, "id": "studio.paper_building", "version": 1,
                                    "default_enabled": False, "provider": "content", "buildings": []})
            draft.write_text(json.dumps(data), encoding="utf-8")
            self.assertEqual(self.invoke("validate", draft).returncode, 0)
            # Neutral fixture, not an example of a particular game's building fields.
            data["buildings"] = [{"title": "Paper model", "demo_data": {"labels": ["A", "B"]}}]
            draft.write_text(json.dumps(data), encoding="utf-8")
            packed = self.invoke("pack", draft, package)
            self.assertEqual(packed.returncode, 0, packed.stderr)
            with zipfile.ZipFile(package) as bundle:
                self.assertEqual(bundle.namelist(), ["catalog.json", "studio.paper_building.json"])
                original = bundle.read("studio.paper_building.json")
            received = subprocess.run(
                [sys.executable, "-m", "mods.import_package", str(package), str(library)],
                cwd=ROOT, capture_output=True, check=False)
            self.assertEqual(received.returncode, 0, received.stderr)
            digest = hashlib.sha256(original).hexdigest()
            self.assertEqual(json.loads(received.stdout)["sha256"], digest)
            self.assertEqual(list(library.iterdir()), [library / (digest + ".json")])
            self.assertEqual((library / (digest + ".json")).read_bytes(), original)
            self.assertEqual(json.loads(original), data)
            for malformed in ({"buildings": {}}, {"buildings": [None]},
                              {"buildings": "not a list"}, {"script": "unsupported.gd"}):
                with self.subTest(malformed=malformed):
                    draft.write_text(json.dumps({**data, **malformed}), encoding="utf-8")
                    missing = root / "not-created.zip"
                    rejected = self.invoke("pack", draft, missing)
                    self.assertEqual(rejected.returncode, 1, rejected.stderr)
                    self.assertFalse(missing.exists())

    def test_exact_external_dependency_is_recorded_not_installed(self):
        validated = self.invoke("validate", ROOT / "fixtures/mods/garden.mill.json")
        self.assertEqual(validated.returncode, 0, validated.stderr)
        self.assertEqual(json.loads(validated.stdout)["requires"], {"garden.flax": 1})

    def test_generated_catalog_must_fit_the_import_limit(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            draft = root / "draft.json"
            package = root / "preview.zip"
            data = json.loads(template_payload("test.dependency"))
            # Fill the catalog to the last byte, then grow the MOD ID by one.
            data["requires"] = {f"a.b{i}": 1 for i in range(5540)}
            draft.write_bytes(canonical(data))
            packed = self.invoke("pack", draft, package)
            self.assertEqual(packed.returncode, 0, packed.stderr)
            with zipfile.ZipFile(package) as bundle:
                self.assertEqual(bundle.getinfo("catalog.json").file_size, MAX)
            self.assertEqual(verify_package(package)["requires"], data["requires"])

            data["id"] += "x"
            draft.write_bytes(canonical(data))
            self.assertLess(draft.stat().st_size, MAX)
            target = root / "oversized.zip"
            for args in (("validate", draft), ("pack", draft, target)):
                with self.subTest(command=args[0]):
                    failed = self.invoke(*args)
                    self.assertEqual(failed.returncode, 1)
                    self.assertIn(b"catalog.json", failed.stderr)
            self.assertFalse(target.exists())

    def test_invalid_input_cannot_create_or_overwrite_package(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            draft = root / "draft.json"
            target = root / "test.zip"
            template = self.invoke("template", "farm.flax").stdout
            for bad in (b'{"id":"farm.flax","id":"farm.other"}',
                        template.replace(b"false", b"true"),
                        template.replace(b'"version":1', b'"version":true'),
                        template.replace(b'"requires":{}', b'"requires":{"farm.flax":1}'),
                        template.replace(b'"version":1', b'"script":"external.exe","version":1'),
                        template.replace(b'"version":1', b'"work_time_factor":1e999,"version":1')):
                draft.write_bytes(bad)
                result = self.invoke("pack", draft, target)
                self.assertEqual(result.returncode, 1)
                self.assertFalse(target.exists())
            draft.write_bytes(template)
            target.write_bytes(b"keep existing")
            self.assertEqual(self.invoke("pack", draft, target).returncode, 1)
            self.assertEqual(target.read_bytes(), b"keep existing")


if __name__ == "__main__":
    unittest.main()
