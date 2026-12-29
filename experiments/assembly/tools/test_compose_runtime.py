"""Run the real Assembly scene via Godot's command line."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


DEMO = Path(__file__).resolve().parents[1]
TOOL = Path(__file__).resolve().with_name("compose_demo.py")
GODOT = os.environ.get("GODOT_BIN") or shutil.which("godot") or shutil.which("godot4")


@unittest.skipUnless(GODOT, "Set GODOT_BIN to a Godot 4 executable")
class CompositionRuntimeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.scratch = Path(tmp.name)
        self.selection = self.scratch / "my version.json"
        self.base = json.loads((DEMO / "composition.json").read_bytes())

    def smoke(self, *options):
        return subprocess.run(
            [GODOT, "--headless", "--path", str(DEMO), "--", "--smoke", *map(str, options)],
            cwd=self.scratch, capture_output=True, text=True, encoding="utf-8", timeout=30,
        )

    def check_plays(self, result, provider, fog):
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertRegex(result.stdout, rf"MIRA_ASSEMBLY_SMOKE provider={provider} fog={fog} route=[1-9][0-9]*")

    def check_rejected(self, result, diagnostic):
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(diagnostic, result.stderr)
        self.assertNotIn("MIRA_ASSEMBLY_SMOKE provider=", result.stdout)

    def test_bundled_compositions_still_play(self):
        self.check_plays(self.smoke(), "grid_astar", "true")
        self.check_plays(self.smoke("--alternate"), "external", "false")

    def test_generated_selection_plays_actual_route(self):
        before = (DEMO / "composition.json").read_bytes()
        create = subprocess.run(
            [sys.executable, str(TOOL), "derive", "--fog", "none", "--routes", "external",
             "--output", str(self.selection)], cwd=self.scratch, capture_output=True,
            text=True, encoding="utf-8", timeout=10,
        )
        self.assertEqual(create.returncode, 0, create.stderr)
        self.check_plays(self.smoke("--composition", self.selection), "external", "false")
        hybrid = self.scratch / "hybrid.json"
        hybrid.write_text(json.dumps({**self.base, "routes": "external"}), encoding="utf-8")
        self.check_plays(self.smoke("--composition", hybrid), "external", "true")
        self.assertEqual((DEMO / "composition.json").read_bytes(), before)

    def test_recipient_plays_and_derives_using_only_received_json(self):
        # Both workspaces are children of this test's disposable temp directory.
        author = self.scratch / "A author workspace"
        recipient = self.scratch / "B recipient & workspace"
        author.mkdir()
        recipient.mkdir()
        author_parent = author / "private parent.json"
        author_parent.write_text(json.dumps(self.base), encoding="utf-8")

        def run(command, workspace, profile):
            env = {**os.environ, "APPDATA": str(profile), "XDG_DATA_HOME": str(profile),
                   "PYTHONUTF8": "1"}
            return subprocess.run(
                command, cwd=workspace, env=env, capture_output=True, text=True,
                encoding="utf-8", timeout=30,
            )

        def derive(workspace, profile, parent, output, *choices):
            return run(
                [sys.executable, str(TOOL), "derive", "--parent", str(parent), "--output",
                 str(output), *choices], workspace, profile,
            )

        author_profile = author / "profile"
        recipient_profile = recipient / "profile"
        shared = author / "first draft.json"
        sent = author_parent.read_bytes()
        create = derive(author, author_profile, author_parent, shared,
                        "--routes", "external", "--fog", "none")
        self.assertEqual(create.returncode, 0, create.stdout + create.stderr)
        self.assertEqual(author_parent.read_bytes(), sent)
        payload = shared.read_bytes()
        self.assertEqual(json.loads(payload), {**self.base, "routes": "external", "fog": None})
        inbox = recipient / "来自 A & 组合.json"
        shutil.copyfile(shared, inbox)
        self.assertEqual(list(recipient.iterdir()), [inbox])
        # This is not a user's checkout or save directory.
        shutil.rmtree(author)
        self.assertFalse(author.exists())

        def play(path, *, fog):
            result = run(
                [GODOT, "--headless", "--path", str(DEMO), "--", "--smoke",
                 "--composition", str(path)], recipient, recipient_profile,
            )
            self.check_plays(result, "external", fog)

        play(inbox, fog="false")
        fork = recipient / "B fork of received composition.json"
        result = derive(recipient, recipient_profile, inbox, fork, "--fog", "simple_fog")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(json.loads(fork.read_bytes()), {**json.loads(payload), "fog": "simple_fog"})
        play(fork, fog="true")
        self.assertEqual(inbox.read_bytes(), payload)
        play(inbox, fog="false")

    @unittest.skipUnless(sys.platform.startswith(("linux", "win")), "Requires an isolated Godot profile")
    def test_recipient_draft_preview_uses_components_without_touching_same_composition_checkpoint(self):
        profile = self.scratch / "mira-slots-draft-preview"
        env = {**os.environ, "XDG_DATA_HOME": str(profile), "APPDATA": str(profile)}

        def slot(phase, *more):
            result = subprocess.run(
                [GODOT, "--headless", "--path", str(DEMO), "--script", "res://verify_slots.gd",
                 "--", phase, "--composition", str(self.selection), *more],
                cwd=self.scratch, env=env, capture_output=True, text=True, encoding="utf-8", timeout=30,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            return result.stdout

        self.check_rejected(self.smoke("--draft-preview"), "Use --draft-preview once")
        for provider in ("grid_astar", "external"):
            self.selection.write_text(json.dumps({**self.base, "routes": provider, "fog": None}), encoding="utf-8")
            self.check_plays(self.smoke("--composition", self.selection, "--draft-preview"), provider, "false")
            marker = "MIRA_SLOT phase=write path="
            actual = slot("write").split(marker, 1)[1].splitlines()[0]
            self.assertTrue(actual.startswith("user://"))
            before = {file: file.read_bytes() for file in profile.rglob("selection-*.json")}
            self.assertIn(Path(actual).name, [file.name for file in before])
            self.assertIn(f"MIRA_DRAFT provider={provider} fog=false checkpoint=none", slot("draft", "--draft-preview"))
            self.assertEqual({file: file.read_bytes() for file in profile.rglob("selection-*.json")}, before)
            self.assertIn("MIRA_SLOT phase=read path=" + actual, slot("read"))
        self.selection.write_text(json.dumps({**self.base, "script": "untrusted.gd"}), encoding="utf-8")
        self.check_rejected(self.smoke("--composition", self.selection, "--draft-preview"), "unknown field")

    def test_invalid_manifest_never_boots_default_composition(self):
        trials = (
            ("{", "not a valid JSON object"),
            (json.dumps({**self.base, "script": "new.gd"}), "unknown field"),
            (json.dumps({**self.base, "routes": "none"}), "shipped provider ID"),
            (json.dumps({**self.base, "routes": 'a\\":b'}), "shipped provider ID"),
            (json.dumps({**self.base, "routes": "simple_fog"}), "incompatible provider"),
            (json.dumps({key: val for key, val in self.base.items() if key != "fog"}), "missing the 'fog'"),
        )
        for data, message in trials:
            with self.subTest(message=message):
                self.selection.write_text(data, encoding="utf-8")
                self.check_rejected(self.smoke("--composition", self.selection), message)

    def test_duplicate_selection_fields_never_start_play_or_preview(self):
        canal = {**self.base, "schema": 2, "terrain": "canal_crossings", "relay_site": "east_relay"}
        for first, selection, options in (
            ('"routes":"external"', self.base, ()),
            (r'"relay\u005fsite":"lower_relay"', canal, ("--draft-preview",)),
        ):
            with self.subTest(first=first):
                raw = "{" + first + "," + json.dumps(selection)[1:]
                self.selection.write_text(raw, encoding="utf-8")
                self.check_rejected(self.smoke("--composition", self.selection, *options),
                                    "duplicate")

    def test_runtime_accepts_only_known_versioned_relay_sites(self):
        canal = {**self.base, "terrain": "canal_crossings"}
        self.selection.write_text(json.dumps(canal), encoding="utf-8")
        original = self.smoke("--composition", self.selection)
        self.check_plays(original, "grid_astar", "true")
        self.assertNotIn("MIRA_ASSEMBLY_RELAY_SITE", original.stdout)
        for site, center in (("east_relay", "(25, 11)"), ("lower_relay", "(25, 19)")):
            self.selection.write_text(json.dumps({**canal, "schema": 2, "relay_site": site}), encoding="utf-8")
            played = self.smoke("--composition", self.selection)
            self.check_plays(played, "grid_astar", "true")
            self.assertIn(f"MIRA_ASSEMBLY_RELAY_SITE id={site} center={center}", played.stdout)
        self.selection.write_text(json.dumps({**canal, "schema": 2, "relay_site": "split_relay"}), encoding="utf-8")
        split = self.smoke("--composition", self.selection)
        self.check_plays(split, "grid_astar", "true")
        self.assertIn("MIRA_ASSEMBLY_RELAY_SITE id=split_relay centers=(25, 11),(25, 19)", split.stdout)
        for invalid, message in (
            ({**canal, "relay_site": "split_relay"}, "unknown field"),
            ({**self.base, "schema": 2, "relay_site": "split_relay"}, "fixed relay site"),
            ({**canal, "relay_site": "lower_relay"}, "unknown field"),
            ({**canal, "schema": 2}, "fixed relay site"),
            ({**canal, "schema": 2, "relay_site": {"x": 25, "y": 19}}, "fixed relay site"),
            ({**canal, "schema": 2, "relay_site": "../canal_relay.gd"}, "fixed relay site"),
            ({**canal, "schema": 2, "relay_site": "north_relay"}, "fixed relay site"),
            ({**self.base, "schema": 2, "relay_site": "east_relay"}, "fixed relay site"),
            ({**canal, "schema": True, "relay_site": "east_relay"}, "schema-1 or schema-2"),
            ({**canal, "schema": "2", "relay_site": "east_relay"}, "schema-1 or schema-2"),
            ({**canal, "schema": [2], "relay_site": "east_relay"}, "schema-1 or schema-2"),
        ):
            with self.subTest(invalid=invalid):
                self.selection.write_text(json.dumps(invalid), encoding="utf-8")
                self.check_rejected(self.smoke("--composition", self.selection), message)

    def test_name_attachment_does_not_change_scene_or_authorize_paths(self):
        self.selection.write_text(json.dumps(self.base), encoding="utf-8")
        original = self.selection.read_bytes()
        initial = self.smoke("--composition", self.selection)
        self.check_plays(initial, "grid_astar", "true")
        sidecar = self.selection.with_name(self.selection.name + ".names.json")
        sidecar.write_text(json.dumps({"scout_names": ["河风", "砾光"]}, ensure_ascii=False), encoding="utf-8")
        named = self.smoke("--composition", self.selection)
        self.check_plays(named, "grid_astar", "true")
        self.assertIn("MIRA_ASSEMBLY_SCOUT_NAMES count=2", named.stdout)

        def behavior(out):
            return next(line for line in out.stdout.splitlines() if "MIRA_ASSEMBLY_SMOKE provider=" in line)

        self.assertEqual(behavior(initial), behavior(named))
        for invalid in (
            {"scout_names": ["../secret", "砾光"]},
            {"scout_names": ["河风", "砾光"], "script": "res://whatever.gd"},
            {"scout_names": ["任" * 100, "砾光"]},
        ):
            with self.subTest(invalid=invalid):
                sidecar.write_text(json.dumps(invalid), encoding="utf-8")
                rejected = self.smoke("--composition", self.selection)
                self.check_plays(rejected, "grid_astar", "true")
                self.assertEqual(behavior(initial), behavior(rejected))
                self.assertNotIn("MIRA_ASSEMBLY_SCOUT_NAMES count=", rejected.stdout)
        self.assertEqual(self.selection.read_bytes(), original)

    def test_missing_directory_and_conflicting_argument_are_refused(self):
        self.check_rejected(self.smoke("--composition", self.selection), "file not found")
        self.selection.mkdir()
        self.check_rejected(self.smoke("--composition", self.selection), "file not found")
        self.check_rejected(self.smoke("--composition"), "Use --composition once")
        self.check_rejected(self.smoke("--alternate", "--composition", self.selection), "do not combine")

    @unittest.skipUnless(sys.platform.startswith("linux"), "Requires isolated Linux XDG paths")
    def test_composition_snapshots_are_isolated_across_processes(self):
        self.selection.write_text(json.dumps(self.base), encoding="utf-8")
        other = self.scratch / "other selection.json"
        other.write_text(json.dumps({**self.base, "fog": None}), encoding="utf-8")
        moved = self.scratch / "moved selection.json"
        moved.write_text(json.dumps(dict(reversed(list(self.base.items()))), indent=4), encoding="utf-8")
        profile = self.scratch / "mira-slots-test"
        env = {**os.environ, "XDG_DATA_HOME": str(profile)}
        old_slot = profile / "godot/app_userdata/MIRA Assembly Field/mira-assembly/demo.json"
        old_slot.parent.mkdir(parents=True)
        legacy = b'{"schema":1,"positions":[[8,4],[9,6]]}'
        old_slot.write_bytes(legacy)

        def check(phase, selection):
            result = subprocess.run(
                [GODOT, "--headless", "--path", str(DEMO), "--script", "res://verify_slots.gd",
                 "--", phase, "--composition", str(selection)],
                cwd=self.scratch, env=env, capture_output=True, text=True, encoding="utf-8", timeout=30,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            marker = f"MIRA_SLOT phase={phase} path="
            self.assertIn(marker, result.stdout)
            return result.stdout.split(marker, 1)[1].splitlines()[0]

        first_path = check("write", self.selection)
        self.assertNotEqual(first_path, check("miss", other))
        self.assertEqual(first_path, check("read", moved))
        self.assertEqual(old_slot.read_bytes(), legacy)


    @unittest.skipUnless(sys.platform.startswith(("linux", "win")), "Requires an isolated Godot profile")
    def test_exact_mod_presets_with_distinct_effects_keep_separate_checkpoints(self):
        """Same Assembly game, two exact MOD choices; slots follow effects, not pins."""
        repo = DEMO.parents[1]
        library = self.scratch / "library"
        library.mkdir(mode=0o700)
        parent = DEMO / "composition.json"
        source_before = parent.read_bytes()
        isolated = self.scratch / "mira-slots-mod-versions"
        isolated.mkdir()
        env = {**os.environ, "APPDATA": str(isolated), "XDG_DATA_HOME": str(isolated)}
        files = []

        def cli(module, *args):
            result = subprocess.run(
                [sys.executable, "-m", module, *map(str, args)],
                cwd=repo, env=env, capture_output=True, text=True, encoding="utf-8", timeout=30,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            return result.stdout

        mod_id = "studio.slot_mist"
        for version, routes, fog in ((1, "external", None), (2, "grid_astar", "simple_fog")):
            manifest = self.scratch / f"author-{version}.json"
            package = self.scratch / f"release-{version}.zip"
            preset = self.scratch / f"preset-{version}.json"
            work = self.scratch / f"world-{version}.json"
            data = json.loads(cli("tools.mod_creator", "template", mod_id))
            data.update(version=version, assembly_selection={"routes": routes, "fog": fog})
            manifest.write_text(json.dumps(data), encoding="utf-8")
            cli("tools.mod_creator", "pack", manifest, package)
            record = json.loads(cli("mods.import_package", package, library))
            self.assertEqual((record["id"], record["version"]), (mod_id, version))
            preset.write_text(json.dumps({"schema": 1, "pins": {
                mod_id: {"version": version, "sha256": record["sha256"], "enabled": True},
            }}), encoding="utf-8")
            cli("experiments.assembly.tools.assembly_mod_profile", library, preset, work, "--parent", parent)
            self.assertEqual(json.loads(work.read_bytes()), {**self.base, "routes": routes, "fog": fog})
            files.extend((package, preset, work))
        a, b = self.scratch / "world-1.json", self.scratch / "world-2.json"
        before = {path: path.read_bytes() for path in [parent, *files, *library.iterdir()]}

        def check(phase, selection, provider, fog):
            result = subprocess.run(
                [GODOT, "--headless", "--path", str(DEMO), "--script", "res://verify_slots.gd",
                 "--", phase, "--composition", str(selection)],
                cwd=self.scratch, env=env, capture_output=True, text=True, encoding="utf-8", timeout=30,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn(f"MIRA_SLOT_SELECTION provider={provider} fog={fog}", result.stdout)
            marker = f"MIRA_SLOT phase={phase} path="
            self.assertIn(marker, result.stdout)
            return result.stdout.split(marker, 1)[1].splitlines()[0]

        first = check("write", a, "external", "false")
        second = check("miss", b, "grid_astar", "true")
        self.assertNotEqual(first, second)
        self.assertEqual(second, check("write-alt", b, "grid_astar", "true"))
        self.assertEqual(first, check("read", a, "external", "false"))
        self.assertEqual(second, check("read-alt", b, "grid_astar", "true"))
        self.assertEqual(len(list(isolated.rglob("selection-*.json"))), 2)
        self.assertEqual(parent.read_bytes(), source_before)
        self.assertEqual({path: path.read_bytes() for path in before}, before)
