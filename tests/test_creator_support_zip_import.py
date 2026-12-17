"""The contextual Creator dependency import accepts only the selected main MOD's leaf support."""
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from experiments.assembly.tools import assembly_mod_profile as assembly
from mods import profile
from tools import mod_creator


class CreatorSupportZipImportTest(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        self.library = self.root / "private"
        self.library.mkdir(mode=0o700)
        self.main = assembly.import_assembly_mod(self.archive(
            "main", mod_id="studio.fog", version=1,
            extra={"requires": {"studio.core": 2}, "assembly_selection": {"fog": None}},
        ), self.library)

    def archive(self, filename, *, mod_id="studio.core", version=2, extra=None):
        data = {"schema": 1, "id": mod_id, "version": version,
                "default_enabled": False, "provider": "content", **(extra or {})}
        payload = mod_creator.canonical(data)
        record = {"id": mod_id, "version": version, "sha256": hashlib.sha256(payload).hexdigest(),
                  "requires": data.get("requires", {}), "conflicts": []}
        path = self.root / (filename + ".zip")
        path.write_bytes(mod_creator.archive(payload, record))
        return path

    def snapshot(self):
        return {item.name: item.read_bytes() for item in self.library.iterdir()}

    def test_same_version_two_support_zips_do_not_choose_or_apply_anything(self):
        before = self.snapshot()
        match = self.archive("metadata")
        second = self.archive("scalar", extra={"work_time_factor": 0.75})
        for archive in (match, second):
            with self.assertRaisesRegex(ValueError, "Assembly selection"):
                assembly.import_assembly_mod(archive, self.library)
        self.assertEqual(self.snapshot(), before)
        choices = [assembly.import_support_zip(archive, self.library, self.main) for archive in (match, second)]
        self.assertEqual(assembly.dependency_choices(self.library, self.main),
                         sorted(choices, key=lambda item: item.sha256))
        self.assertNotEqual(*[item.sha256 for item in choices])
        self.assertEqual(assembly.imported_choices(self.library), [self.main])
        draft = assembly.compose_demo.new_selection()
        original = draft.copy()
        with self.assertRaises(profile.DependencyNotSelected):
            assembly.apply_imported_choice(self.library, mod_id=self.main.mod_id, version=self.main.version,
                                           sha256=self.main.sha256, draft=draft)
        child = assembly.apply_imported_choice(self.library, mod_id=self.main.mod_id, version=self.main.version,
                                               sha256=self.main.sha256, draft=draft, dependency=choices[1])
        self.assertEqual(child, {**original, "fog": None})
        self.assertEqual(draft, original)

    def test_wider_wrong_or_corrupt_archive_leaves_existing_library_unchanged(self):
        before = self.snapshot()
        cases = (
            ("other", {"mod_id": "studio.other"}), ("wrong-version", {"version": 1}),
            ("nested", {"extra": {"requires": {"studio.third": 1}}}),
            ("other-assembly", {"extra": {"assembly_selection": {"routes": "external"}}}),
            ("opaque-recipe", {"extra": {"recipes": [{"unknown_inner_field": "not checked by platform"}]}}),
            ("opaque-plant", {"extra": {"plants": [{"unknown_inner_field": "not checked by platform"}]}}),
            ("unknown", {"extra": {"script": "not accepted"}}),
        )
        for label, options in cases:
            with self.subTest(label=label), self.assertRaises(ValueError):
                assembly.import_support_zip(self.archive(label, **options), self.library, self.main)
            self.assertEqual(self.snapshot(), before)

        extra_zip = self.archive("extra")
        with ZipFile(extra_zip, "a") as z:
            z.writestr("untrusted.gd", "not run")
        with self.assertRaises(ValueError):
            assembly.import_support_zip(extra_zip, self.library, self.main)
        self.assertEqual(self.snapshot(), before)

    def test_corrupt_main_cannot_authorize_a_support_import(self):
        original_main = self.library / (self.main.sha256 + ".json")
        original_main.write_bytes(original_main.read_bytes() + b" ")
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, "SHA or identity mismatch"):
            assembly.import_support_zip(self.archive("candidate"), self.library, self.main)
        self.assertEqual(self.snapshot(), before)
