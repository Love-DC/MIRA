from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest

from tools import mod_creator
from mods.import_package import import_package
from experiments.assembly.tools import assembly_mod_profile as assembly, compose_demo


class ImportedAssemblyChoiceTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.library = self.root / "library"
        self.library.mkdir(mode=0o700)
        self.draft = compose_demo.derive_child(compose_demo.new_selection(), terrain="canal_crossings",
                                               fog="shadow_fog", relay_site="split_relay")

    def put(self, name, data, dependencies=None):
        source = self.root / (name + ".json")
        package = self.root / (name + ".zip")
        source.write_text(json.dumps({"schema": 1, "id": name, "version": 1, "provider": "content",
                                      "default_enabled": False, "requires": dependencies or {},
                                      "assembly_selection": data}), encoding="utf-8")
        payload, entry = mod_creator.validate(source)
        package.write_bytes(mod_creator.archive(payload, entry))
        descriptor = import_package(package, self.library)
        package.unlink()  # This test's own temporary original; never a user or library file.
        return assembly.ImportedChoice(descriptor["id"], descriptor["version"], descriptor["sha256"])

    def choose(self, item, **overrides):
        return assembly.apply_imported_choice(self.library, draft=self.draft,
            **({"mod_id": item.mod_id, "version": item.version, "sha256": item.sha256} | overrides))

    def test_imported_bytes_are_sufficient_to_apply_only_routes_and_fog(self):
        item = self.put("studio.routes", {"routes": "external", "fog": None})
        self.assertEqual(assembly.imported_choices(self.library), [item])
        before = dict(self.draft)
        original = {p.name: p.read_bytes() for p in self.library.iterdir()}
        result = self.choose(item)
        self.assertEqual(result, {**before, "routes": "external", "fog": None})
        self.assertEqual((result["terrain"], result["relay_site"]), ("canal_crossings", "split_relay"))
        self.assertEqual(self.draft, before)
        self.assertEqual({p.name: p.read_bytes() for p in self.library.iterdir()}, original)

    def test_refuses_wrong_version_missing_deps_and_modified_library(self):
        item = self.put("studio.routes", {"routes": "external"}, {"studio.dep": 1})
        before = dict(self.draft)
        with self.assertRaises(ValueError):
            self.choose(item, version=2)
        with self.assertRaisesRegex(ValueError, "dependency"):
            self.choose(item)
        cached = self.library / (item.sha256 + ".json")
        cached.write_bytes(cached.read_bytes() + b" ")
        self.assertEqual(assembly.imported_choices(self.library), [])
        with self.assertRaisesRegex(ValueError, "mismatch"):
            self.choose(item)
        self.assertEqual(self.draft, before)

    def test_unbundled_provider_or_unrelated_controls_are_rejected(self):
        before = dict(self.draft)
        path = self.put("studio.bad_route", {"routes": "../path_external.gd"})
        with self.assertRaisesRegex(ValueError, "unknown provider"):
            self.choose(path)
        ctrl = self.put("studio.bad_key", {"terrain": "chunk_map"})
        with self.assertRaisesRegex(ValueError, "routes and/or fog only"):
            self.choose(ctrl)
        self.assertEqual(self.draft, before)
