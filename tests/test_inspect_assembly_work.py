import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from experiments.assembly.tools import compose_demo, scout_names, share_assembly
from tools.inspect_assembly_work import describe_work


class InspectAssemblyWorkTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.recipe = self.folder / "private-recipe-name.json"
        recipe = {**compose_demo.new_selection(), "routes": "external", "fog": None}
        scout_names.write_pair(self.recipe, recipe, ("河风", "砾光"))
        self.package = self.folder / ("private-package-name" + share_assembly.SUFFIX)
        self.declared = "1" * 64
        share_assembly.pack(self.recipe, self.package, direct_upstream=self.declared)

    def test_description_is_stable_after_rename_and_exposes_only_bounded_metadata(self):
        from hashlib import sha256

        before = {item.name: item.read_bytes() for item in self.folder.iterdir()}
        described = describe_work(self.package, expected_parent=self.declared)
        self.assertEqual(described["work_sha256"], sha256(self.package.read_bytes()).hexdigest())
        self.assertEqual(described["declared_parent_sha256"], self.declared)
        self.assertEqual(described["play_options"], {"terrain": "chunk_map", "routes": "external", "fog": None})
        self.assertEqual(set(described), {"work_sha256", "declared_parent_sha256", "play_options"})
        self.assertEqual({item.name: item.read_bytes() for item in self.folder.iterdir()}, before)
        renamed = self.package.with_name("received" + share_assembly.SUFFIX)
        self.package.rename(renamed)
        self.assertEqual(describe_work(renamed), described)

    def test_cli_refuses_wrong_parent_and_prints_valid_identity_without_filenames(self):
        cli = [sys.executable, "-m", "tools.inspect_assembly_work", str(self.package)]
        accepted = subprocess.run([*cli, "--expect-parent-sha256", self.declared],
                                  capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(accepted.stdout), describe_work(self.package))
        self.assertNotIn("private-", accepted.stdout + accepted.stderr)
        rejected = subprocess.run([*cli, "--expect-parent-sha256", "2" * 64],
                                  capture_output=True, text=True, check=False)
        self.assertEqual(rejected.returncode, 1)
        self.assertEqual(rejected.stdout, "")
        self.assertNotIn("private-", rejected.stderr)
