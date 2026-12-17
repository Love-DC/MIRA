"""Data-only ZIP -> verified local MOD selection -> standalone Assembly JSON."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

from experiments.assembly.tools import compose_demo


class AssemblyModBridgeTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.tmp = Path(scratch.name)
        self.library = self.tmp / "private-library"
        self.library.mkdir(mode=0o700)
        self.parent = self.tmp / "selection-base.json"
        self.parent.write_bytes((compose_demo.DEMO / "composition.json").read_bytes())
        self.initial = self.parent.read_bytes()

    def run_cli(self, module, *args, success=True):
        run = subprocess.run([sys.executable, "-m", module, *map(str, args)],
                             capture_output=True, text=True, encoding="utf-8", timeout=8)
        self.assertEqual(run.returncode, 0 if success else 1, run.stderr)
        return run.stdout if success else run.stderr

    def package(self, mod_id, data):
        source = self.tmp / (mod_id + ".json")
        spec = json.loads(self.run_cli("tools.mod_creator", "template", mod_id))
        source.write_text(json.dumps({**spec, "assembly_selection": data}))
        output = self.tmp / (mod_id + ".zip")
        self.run_cli("tools.mod_creator", "pack", source, output)
        with ZipFile(output) as package:
            self.assertCountEqual(package.namelist(), ["catalog.json", mod_id + ".json"])
        return json.loads(self.run_cli("mods.import_package", output, self.library))

    def bridge(self, filename, mods, *, success=True):
        pins = self.tmp / "pins.json"
        pins.write_text(json.dumps({"schema": 1, "pins": {
            mod["id"]: {"version": mod["version"], "sha256": mod["sha256"], "enabled": enabled}
            for mod, enabled in mods}}))
        output = self.tmp / filename
        result = self.run_cli("experiments.assembly.tools.assembly_mod_profile",
                              self.library, pins, output, "--parent", self.parent, success=success)
        self.assertEqual(self.parent.read_bytes(), self.initial)
        if not success:
            self.assertFalse(output.exists())
            return result
        return json.loads(output.read_bytes())

    def test_enabled_then_disabled_produces_real_reusable_choices(self):
        mod = self.package("studio.route_less", {"routes": "external", "fog": None})
        original = json.loads(self.initial)
        self.assertEqual(self.bridge("enabled.json", [(mod, True)]),
                         {**original, "routes": "external", "fog": None})
        self.assertEqual(self.bridge("disabled.json", [(mod, False)]), original)
        self.assertEqual(len(list(self.library.iterdir())), 1)

    def test_reject_unbundled_paths_and_multiple_overlays(self):
        unbundled = self.package("studio.unknown", {"routes": "../path_external.gd"})
        self.assertIn("unknown provider", self.bridge("unknown.json", [(unbundled, True)], success=False))
        extra = self.package("studio.extra", {"routes": "external", "command": "ignored"})
        self.assertIn("routes and/or fog only", self.bridge("extra.json", [(extra, True)], success=False))
        first = self.package("studio.first", {"routes": "external"})
        second = self.package("studio.second", {"fog": None})
        self.assertIn("at most one", self.bridge("multiple.json", [(first, True), (second, True)],
                                                success=False))

    def test_tampered_library_cannot_produce_a_composition(self):
        mod = self.package("studio.tampered", {"routes": "external"})
        data = self.library / (mod["sha256"] + ".json")
        data.write_bytes(data.read_bytes() + b" ")
        self.assertIn("mismatch", self.bridge("wrong-pin.json", [(mod, True)], success=False))
