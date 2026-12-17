"""Reversible offline proof of version inheritance, not a product schema.

Only synthetic public test fixtures are used. The game keeps ownership of
manifest semantics. No account, feed, executable, real save, or permission to
copy any third-party content is presumed.
"""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from experiments.profile_derivation import derive_locked
from mods.profile import Invalid, plan


def write_json(path, value):
    path.write_text(json.dumps(value, sort_keys=True) + "\n", encoding="utf-8")


def build_fixture(root):
    root.mkdir()
    modules = []
    for name, version, requires in (
        ("demo.rules", 2, {}),
        ("demo.cooking", 7, {"demo.rules": 2}),
        ("demo.weather", 4, {}),
    ):
        path = root / (name + ".json")
        write_json(path, dict(schema=1, id=name, version=version,
                              default_enabled=False, requires=requires))
        modules.append(dict(id=name, version=version, requires=requires, conflicts=[],
                            sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
    write_json(root / "catalog.json", dict(schema=1, modules=modules))
    write_json(root / "profile.json",
               dict(schema=1, states={module["id"]: True for module in modules}))


def derive_fixture(parent, target, edits, manifests=None):
    """Materialize the supplied synthetic bytes only, then validate with MIRA."""
    catalog = json.loads((parent / "catalog.json").read_bytes())
    profile = json.loads((parent / "profile.json").read_bytes())
    catalog, profile = derive_locked(catalog, profile, edits)
    target.mkdir()  # Existing parent or sibling cannot be overwritten.
    write_json(target / "catalog.json", catalog)
    write_json(target / "profile.json", profile)
    for module in catalog["modules"]:
        name = module["id"] + ".json"
        path = parent / name
        if name in (manifests or {}):
            (target / name).write_bytes(manifests[name])
        elif path.exists():
            (target / name).write_bytes(path.read_bytes())
    return plan(target)


def snapshot(root):
    return {path.name: path.read_bytes() for path in root.iterdir()}


class ProfileDerivationExperiment(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.base = self.root / "base"
        build_fixture(self.base)
        self.base_plan = plan(self.base)

    def test_two_generations_keep_exact_inherited_pins_offline(self):
        # Any conventional outgoing connection would invalidate this local proof.
        with patch("socket.socket.connect", side_effect=AssertionError("unexpected network")):
            baseline = snapshot(self.base)
            first = self.root / "my-version"
            first_plan = derive_fixture(self.base, first, [{"op": "disable", "id": "demo.weather"}])
            self.assertEqual(first_plan["ordered"],
                             [row for row in self.base_plan["ordered"] if row["id"] != "demo.weather"])
            self.assertEqual(first_plan["disabled"], ["demo.weather"])
            self.assertIs(json.loads((first / "profile.json").read_bytes())["states"]["demo.weather"], False)

            first_snapshot = snapshot(first)
            second = self.root / "my-friends-version"
            second_plan = derive_fixture(first, second, [{"op": "disable", "id": "demo.cooking"}])
            self.assertEqual(second_plan["ordered"],
                             [row for row in self.base_plan["ordered"] if row["id"] == "demo.rules"])
            self.assertEqual(second_plan["disabled"], ["demo.cooking", "demo.weather"])
            self.assertIs(json.loads((second / "profile.json").read_bytes())["states"]["demo.weather"], False)

            self.assertEqual(snapshot(self.base), baseline)
            self.assertEqual(snapshot(first), first_snapshot)
            self.assertEqual(plan(self.base), self.base_plan)
            self.assertEqual(plan(first), first_plan)

    def test_existing_parent_target_and_required_removal_fail_without_parent_changes(self):
        baseline = snapshot(self.base)
        with self.assertRaises(FileExistsError):
            derive_fixture(self.base, self.base, [{"op": "disable", "id": "demo.weather"}])
        with self.assertRaisesRegex(Invalid, r"demo.cooking: enable dependency demo.rules at version 2"):
            derive_fixture(self.base, self.root / "invalid", [{"op": "disable", "id": "demo.rules"}])
        self.assertEqual(snapshot(self.base), baseline)

    def test_ordered_readd_and_replacement_require_exact_locks(self):
        first = self.root / "first"
        derive_fixture(self.base, first, [{"op": "disable", "id": "demo.weather"}])
        old = next(row for row in json.loads((self.base / "catalog.json").read_bytes())["modules"]
                   if row["id"] == "demo.weather")
        new_data = json.dumps(dict(schema=1, id="demo.weather", version=5, requires={},
                                   default_enabled=False)).encode()
        new = {**old, "version": 5, "sha256": hashlib.sha256(new_data).hexdigest()}
        with self.assertRaisesRegex(Invalid, "re-add requires the original lock"):
            derive_fixture(first, self.root / "wrong", [{"op": "add", "lock": new}])
        self.assertFalse((self.root / "wrong").exists())

        # Re-add the original lock, then explicitly replace it. Unchanged pins
        # do not move, even though different bytes are supplied for weather.
        second = self.root / "second"
        edits = [{"op": "add", "lock": old}, {"op": "replace", "lock": new}]
        result = derive_fixture(first, second, edits, {"demo.weather.json": new_data})
        self.assertEqual([row for row in result["ordered"] if row["id"] != "demo.weather"],
                         [row for row in self.base_plan["ordered"] if row["id"] != "demo.weather"])
        self.assertIn({"id": "demo.weather", "version": 5, "sha256": new["sha256"],
                       "file": "demo.weather.json"}, result["ordered"])
        self.assertEqual(plan(first)["disabled"], ["demo.weather"])

    def test_new_module_requires_supplied_manifest_bytes(self):
        data = json.dumps(dict(schema=1, id="demo.workshop", version=1,
                               requires={"demo.rules": 2}, default_enabled=False)).encode()
        lock = dict(id="demo.workshop", version=1, sha256=hashlib.sha256(data).hexdigest(),
                    requires={"demo.rules": 2}, conflicts=[])
        edits = [{"op": "add", "lock": lock}]
        with patch("socket.socket.connect", side_effect=AssertionError("unexpected network")):
            with self.assertRaises(FileNotFoundError):
                derive_fixture(self.base, self.root / "missing", edits)
            result = derive_fixture(self.base, self.root / "ready", edits,
                                    {"demo.workshop.json": data})
        self.assertEqual(result["ordered"][-1]["id"], "demo.workshop")
        self.assertNotIn("demo.workshop", {row["id"] for row in plan(self.base)["ordered"]})

    def test_bad_parent_dependency_is_not_hidden_by_edits(self):
        write_json(self.base / "profile.json", dict(schema=1, states={"demo.cooking": True}))
        with self.assertRaisesRegex(Invalid, r"demo.cooking: enable dependency demo.rules at version 2"):
            derive_fixture(self.base, self.root / "bad", [{"op": "disable", "id": "demo.cooking"}])
        self.assertFalse((self.root / "bad").exists())

    def test_unrelated_parent_files_never_follow_fixture(self):
        (self.base / "private-save-sentinel.txt").write_text("synthetic marker", encoding="utf-8")
        child = self.root / "child"
        self.assertEqual(derive_fixture(self.base, child, []), self.base_plan)
        self.assertEqual(set(snapshot(child)), {
            "catalog.json", "profile.json", "demo.cooking.json", "demo.rules.json", "demo.weather.json"
        })


if __name__ == "__main__":
    unittest.main(verbosity=2)
