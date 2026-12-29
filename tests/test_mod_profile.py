import json
from pathlib import Path
import shutil
import tempfile
import unittest

from mods.profile import Invalid, plan


class ProfileTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name) / "bundle"
        shutil.copytree(Path(__file__).resolve().parents[1] / "fixtures" / "mods", self.root)

    def change(self, file, edit):
        p = self.root / file
        data = json.loads(p.read_bytes())
        edit(data)
        p.write_text(json.dumps(data), encoding="utf-8")

    def test_valid_dependency_first_order_and_disabled(self):
        result = plan(self.root)
        self.assertEqual([e["id"] for e in result["ordered"]], ["garden.flax", "garden.mill"])
        self.assertEqual(result["disabled"], ["garden.alt"])

    def test_explicit_activation_only(self):
        self.change("profile.json", lambda v: v["states"].clear())
        self.assertEqual(plan(self.root)["ordered"], [])

    def test_dependency_disabled(self):
        self.change("profile.json", lambda v: v["states"].update({"garden.flax": False}))
        with self.assertRaisesRegex(Invalid, "enable dependency garden.flax"):
            plan(self.root)

    def test_exact_version_mismatch(self):
        self.change("catalog.json", lambda v: v["modules"][0].update(version=2))
        with self.assertRaisesRegex(Invalid, "must be version 1"):
            plan(self.root)

    def test_one_sided_conflict_is_enforced(self):
        self.change("profile.json", lambda v: v["states"].update({"garden.alt": True}))
        with self.assertRaisesRegex(Invalid, "conflict"):
            plan(self.root)

    def test_cycle(self):
        self.change("catalog.json", lambda v: v["modules"][0].update(requires={"garden.mill": 1}))
        with self.assertRaisesRegex(Invalid, r"^dependency cycle: garden\.flax -> garden\.mill -> garden\.flax$"):
            plan(self.root)

    def test_cycle_excludes_dependent_that_sorts_first(self):
        # Flax depends on mill, but only mill participates in the self-cycle.
        self.change("catalog.json", lambda v: v["modules"][0].update(requires={"garden.mill": 1}))
        self.change("catalog.json", lambda v: v["modules"][1].update(requires={"garden.mill": 1}))
        with self.assertRaisesRegex(Invalid, r"^dependency cycle: garden\.mill -> garden\.mill$"):
            plan(self.root)

    def test_byte_pin_catches_same_version_edit(self):
        p = self.root / "garden.flax.json"
        p.write_bytes(p.read_bytes() + b" ")
        with self.assertRaisesRegex(Invalid, "SHA-256 mismatch"):
            plan(self.root)

    def test_game_dependency_metadata_cannot_disagree(self):
        self.change("garden.mill.json", lambda v: v.update(requires={}))
        with self.assertRaisesRegex(Invalid, "requirements mismatch"):
            plan(self.root)

    def test_duplicate_profile_key(self):
        (self.root / "profile.json").write_text('{"schema":1,"states":{"garden.mill":true,"garden.mill":false}}')
        with self.assertRaisesRegex(Invalid, "duplicate JSON key"):
            plan(self.root)

    def test_unknown_profile_and_nonbool(self):
        for entry in ({"garden.unknown": True}, {"garden.flax": 1}):
            with self.subTest(state=entry):
                self.change("profile.json", lambda v: v.update(states=entry))
                with self.assertRaisesRegex(Invalid, "non-boolean"):
                    plan(self.root)

    def test_reject_file_symlink(self):
        p = self.root / "garden.flax.json"
        actual = self.root / "unselected-copy.json"
        p.rename(actual)
        try:
            p.symlink_to(actual)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks disabled on this workstation")
        with self.assertRaisesRegex(Invalid, "not a regular file"):
            plan(self.root)

    def test_oversized_selection(self):
        (self.root / "garden.flax.json").write_bytes(b" " * 65_537)
        with self.assertRaisesRegex(Invalid, "oversized"):
            plan(self.root)

    def test_ignores_disabled_file_and_does_not_execute_script(self):
        ignored = self.root / "garden.alt.json"
        ignored.unlink()
        ignored.write_bytes(b"not JSON; no selected bytes")
        script = self.root / "install.py"
        script.write_text("raise RuntimeError('must never run this')")
        self.assertEqual(len(plan(self.root)["ordered"]), 2)

    def test_reserved_uf_cannot_be_selected_as_community(self):
        self.change("catalog.json", lambda v: v["modules"][0].update(id="uf.fog_of_war"))
        with self.assertRaisesRegex(Invalid, "invalid or duplicate module"):
            plan(self.root)


if __name__ == "__main__":
    unittest.main()
