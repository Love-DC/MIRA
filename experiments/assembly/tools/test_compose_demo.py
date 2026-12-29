"""CLI integration tests against the actual shipped demo catalog and composition."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


HERE = Path(__file__).resolve().parent
DEMO = HERE.parent
TOOL = HERE / "compose_demo.py"


class ComposeDemoTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.parent = self.work / "parent.json"
        shutil.copyfile(DEMO / "composition.json", self.parent)
        self.source = self.parent.read_bytes()
        self.output = self.work / "child.json"

    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, str(TOOL), *map(str, args)], cwd=self.work, text=True,
            encoding="utf-8", capture_output=True, timeout=10,
        )

    def derive(self, *args, output=None, catalog=None, parent=None):
        options = [] if catalog is None else ["--catalog", catalog]
        return self.run_cli(*options, "derive", "--parent", parent or self.parent,
                            "--output", output or self.output, *args)

    def test_validate_checked_in_selection_without_writing_or_launching(self):
        result = self.run_cli("validate", self.parent)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Local composition is compatible", result.stdout)
        self.assertIn("no code was loaded", result.stdout)
        self.assertEqual(list(self.work.iterdir()), [self.parent])
        self.assertEqual(self.parent.read_bytes(), self.source)

    def test_player_size_limit_applies_to_recipes_only(self):
        limit = 16 * 1024
        catalog = self.work / "components.json"
        catalog.write_bytes((DEMO / "components.json").read_bytes().ljust(limit + 1))
        self.assertEqual(self.run_cli("--catalog", catalog, "list").returncode, 0)
        exact = self.source.ljust(limit)
        self.parent.write_bytes(exact)
        self.assertEqual(self.run_cli("validate", self.parent).returncode, 0)

        self.parent.write_bytes(exact + b" ")
        for result in (self.run_cli("validate", self.parent), self.derive("--fog", "none")):
            with self.subTest(command=result.args):
                self.assertEqual(result.returncode, 1)
                self.assertIn("16 KiB", result.stderr)
        self.assertFalse(self.output.exists())
        self.assertEqual(self.parent.read_bytes(), exact + b" ")

    def test_validate_reports_bad_slot_without_editing_the_received_manifest(self):
        data = json.loads(self.source)
        data["routes"] = "not-a-local-provider"
        invalid = json.dumps(data).encode("utf-8")
        self.parent.write_bytes(invalid)
        result = self.run_cli("validate", self.parent)
        self.assertEqual(result.returncode, 1)
        self.assertIn("routes: unknown provider", result.stderr)
        self.assertIn("available routes.cardinal providers:", result.stderr)
        self.assertIn("grid_astar", result.stderr)
        self.assertEqual(list(self.work.iterdir()), [self.parent])
        self.assertEqual(self.parent.read_bytes(), invalid)
        print("MIRA_COMPOSITION_PREFLIGHT wrong_slot=1 unchanged=1", flush=True)

    def test_validate_and_repair_one_missing_route_by_explicit_choice(self):
        received = {**json.loads(self.source), "routes": "other_grid"}
        original = json.dumps(received).encode("utf-8")
        self.parent.write_bytes(original)
        report = self.run_cli("validate", self.parent)
        self.assertEqual(report.returncode, 1)
        self.assertIn("unknown provider", report.stderr)
        result = self.derive("--routes", "grid_astar")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(self.output.read_bytes()), {**received, "routes": "grid_astar"})
        self.assertEqual(self.run_cli("validate", self.output).returncode, 0)
        self.assertEqual(self.parent.read_bytes(), original)

    def test_validate_repair_refuses_an_unfixed_slot_or_invalid_replacement(self):
        base = json.loads(self.source)
        cases = (
            ({**base, "routes": "other_grid", "fog": "other_fog"}, ("--routes", "grid_astar"), "fog: unknown"),
            ({**base, "routes": "other_grid", "fog": "other_fog"},
             ("--routes", "grid_astar", "--fog", "none"), "routes: unknown"),
            ({**base, "routes": "other_grid"}, ("--routes", "unavailable"), "routes: unknown"),
            ({**base, "routes": "../not-a-provider.gd"}, ("--routes", "grid_astar"), "routes: unknown"),
            ({**base, "routes": "simple_fog"}, ("--routes", "grid_astar"), "expected routes.cardinal"),
            ({**base, "routes": "other_grid", "extra": 1}, ("--routes", "grid_astar"), "fields do not match"),
        )
        for received, args, error in cases:
            with self.subTest(received=received, args=args):
                original = json.dumps(received).encode("utf-8")
                self.parent.write_bytes(original)
                result = self.derive(*args)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn(error, result.stderr)
                self.assertFalse(self.output.exists())
                self.assertEqual(self.parent.read_bytes(), original)
        print("MIRA_COMPOSITION_REPAIR other_slot_refused=1 invalid_choice_refused=1 source_intact=1", flush=True)

    def test_list_shows_actual_route_choices(self):
        run = self.run_cli("list")
        self.assertEqual(run.returncode, 0, run.stderr)
        for provider in ("grid_astar", "external"):
            self.assertIn(f"{provider}: routes.cardinal contract 1 (installed)", run.stdout)
        self.assertIn("simple_fog: vision.tiles contract 1 (installed)", run.stdout)

    def test_derive_matches_shipped_alternate_and_can_restore_fog(self):
        run = self.derive("--routes", "external", "--fog", "none")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(self.parent.read_bytes(), self.source)
        child = self.output.read_bytes()
        self.assertEqual(json.loads(child), json.loads((DEMO / "composition-alt.json").read_bytes()))
        grandchild = self.work / "grandchild.json"
        run = self.derive("--fog", "simple_fog", output=grandchild, parent=self.output)
        self.assertEqual(run.returncode, 0, run.stderr)
        expected = json.loads(child)
        expected["fog"] = "simple_fog"
        self.assertEqual(json.loads(grandchild.read_bytes()), expected)
        self.assertEqual(self.output.read_bytes(), child)

    def test_terrain_uses_shipped_ids_and_does_not_accept_script_paths(self):
        parent = json.loads((DEMO / "composition.json").read_bytes())
        chosen = self.derive("--terrain", "canal_crossings")
        self.assertEqual(chosen.returncode, 0, chosen.stdout + chosen.stderr)
        self.assertEqual(json.loads(self.output.read_bytes()),
                         {**parent, "terrain": "canal_crossings"})
        refused = self.derive("--terrain", "canal_world.gd",
                              output=self.output.with_name("untrusted-map.json"))
        self.assertEqual(refused.returncode, 1)
        self.assertIn("unknown provider", refused.stderr)
        self.assertFalse(self.output.with_name("untrusted-map.json").exists())

    def test_explicit_fixed_relay_is_versioned_and_leaving_canal_reverts_to_v1(self):
        old = self.derive("--terrain", "canal_crossings")
        self.assertEqual(old.returncode, 0, old.stderr)
        original = self.output.read_bytes()
        self.assertEqual(json.loads(original)["schema"], 1)
        lower = self.output.with_name("lower.json")
        change = self.derive("--relay-site", "lower_relay", parent=self.output, output=lower)
        self.assertEqual(change.returncode, 0, change.stderr)
        v2 = {**json.loads(original), "schema": 2, "relay_site": "lower_relay"}
        self.assertEqual(json.loads(lower.read_bytes()), v2)
        east = lower.with_name("east.json")
        change = self.derive("--relay-site", "east_relay", parent=lower, output=east)
        self.assertEqual(change.returncode, 0, change.stderr)
        self.assertEqual(json.loads(east.read_bytes()), {**v2, "relay_site": "east_relay"})
        ridge = lower.with_name("ridge.json")
        change = self.derive("--terrain", "chunk_map", parent=lower, output=ridge)
        self.assertEqual(change.returncode, 0, change.stderr)
        self.assertEqual(json.loads(ridge.read_bytes()), {**json.loads(original), "terrain": "chunk_map"})
        self.assertEqual(self.output.read_bytes(), original)
        self.assertEqual(json.loads(lower.read_bytes()), v2)

    def test_relay_schema_rejects_extras_coordinates_wrong_map_and_unknown_id(self):
        canal = {**json.loads((DEMO / "composition.json").read_bytes()), "terrain": "canal_crossings"}
        parent = self.output.with_name("manual.json")
        for invalid in (
            {**canal, "relay_site": "lower_relay"},
            {**canal, "schema": 2},
            {**canal, "schema": 2, "relay_site": [25, 19]},
            {**canal, "schema": 2, "relay_site": "../canal_relay.gd"},
            {**canal, "schema": 2, "relay_site": "north_relay"},
            {**canal, "schema": 2, "terrain": "chunk_map", "relay_site": "east_relay"},
        ):
            with self.subTest(invalid=invalid):
                parent.write_text(json.dumps(invalid), encoding="utf-8")
                rejected = self.derive(parent=parent)
                self.assertEqual(rejected.returncode, 1)
                self.assertFalse(self.output.exists())

    def test_capability_mismatch_and_unknown_provider_are_actionable(self):
        for provider, expected in (
            ("simple_fog", "expected routes.cardinal contract 1"),
            ("not_installed", "unknown provider 'not_installed'"),
        ):
            with self.subTest(provider=provider):
                run = self.derive("--routes", provider)
                self.assertNotEqual(run.returncode, 0)
                self.assertIn(expected, run.stderr)
                self.assertIn("available routes.cardinal providers: external, grid_astar", run.stderr)
                self.assertFalse(self.output.exists())

    def test_duplicate_slot_cannot_be_validated_or_replaced(self):
        source = b'{"rou\\u0074es":"external",' + self.source[1:]
        self.parent.write_bytes(source)
        for result in (self.run_cli("validate", self.parent), self.derive("--routes", "external")):
            self.assertEqual(result.returncode, 1)
            self.assertIn("duplicate JSON field", result.stderr)
        self.assertFalse(self.output.exists())
        self.assertEqual(self.parent.read_bytes(), source)

    def test_list_rejects_duplicate_provider_and_nested_contract(self):
        catalog = self.work / "components.json"
        source = (DEMO / "components.json").read_text(encoding="utf-8")
        for key, first in (('"grid_astar"', '{}'), ('"contract"', '2')):
            with self.subTest(key=key):
                catalog.write_text(source.replace(key, f"{key}: {first}, {key}", 1), encoding="utf-8")
                result = self.run_cli("--catalog", catalog, "list")
                self.assertEqual(result.returncode, 1)
                self.assertIn("duplicate JSON field", result.stderr)
                self.assertEqual(result.stdout, "")

    def test_contract_mismatch_uses_real_catalog_with_altered_lock(self):
        src = json.loads((DEMO / "components.json").read_bytes())
        src["providers"]["external"]["contract"] = 2
        catalog = self.work / "components.json"
        catalog.write_text(json.dumps(src), encoding="utf-8")
        for spec in src["providers"].values():
            script = spec["script"]
            shutil.copyfile(DEMO / script, self.work / script)
        run = self.derive("--routes", "external", catalog=catalog)
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("declares routes.cardinal contract 2", run.stderr)
        self.assertIn("available routes.cardinal providers: grid_astar", run.stderr)
        self.assertFalse(self.output.exists())

    def test_refuses_overwriting_parent_or_other_output(self):
        self.output.write_bytes(b"do not overwrite")
        for output, before in ((self.output, b"do not overwrite"), (self.parent, self.source)):
            with self.subTest(output=output):
                run = self.derive("--fog", "none", output=output)
                self.assertNotEqual(run.returncode, 0)
                self.assertIn("output already exists", run.stderr)
                self.assertEqual(output.read_bytes(), before)


if __name__ == "__main__":
    unittest.main(verbosity=2)
