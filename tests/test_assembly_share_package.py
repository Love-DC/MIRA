"""Single-file Assembly sharing preserves data, never extracts arbitrary members."""

from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import warnings
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from experiments.assembly.tools import compose_demo, scout_names, share_assembly


ROOT = Path(__file__).resolve().parents[1]
GODOT = os.environ.get("GODOT_BIN")


def _custom_zip(entries, *, compression=0):
    buffer = BytesIO()
    with warnings.catch_warnings(), ZipFile(buffer, "w", compression=compression) as archive:
        warnings.simplefilter("ignore", UserWarning)
        for name, value in entries:
            archive.writestr(name, value)
    return buffer.getvalue()


class AssemblySharePackageTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.recipe = self.root / "A original.json"
        self.package = self.root / f"work{share_assembly.SUFFIX}"
        self.dest = self.root / "B received"
        self.default = compose_demo.new_selection()
        self.v2 = compose_demo.derive_child(self.default, terrain="canal_crossings", relay_site="lower_relay")

    def test_named_v2_and_unnamed_v1_keep_the_original_bytes(self):
        for original, names in ((self.default, ()), (self.v2, ("河风", "砾光"))):
            with self.subTest(schema=original["schema"]):
                folder = self.root / f"source {original['schema']}"
                folder.mkdir()
                recipe = folder / self.recipe.name
                scout_names.write_pair(recipe, original, names)
                output = folder / self.package.name
                share_assembly.pack(recipe, output)
                imported = share_assembly.unpack(output, folder / self.dest.name)
                self.assertEqual(imported.name, share_assembly.RECIPE)
                self.assertEqual(imported.read_bytes(), recipe.read_bytes())
                self.assertEqual(scout_names.read_optional(imported), names)
                expected = [share_assembly.RECIPE, share_assembly.NAMES] if names else [share_assembly.RECIPE]
                self.assertEqual(sorted(p.name for p in imported.parent.iterdir()), sorted(expected))

    def test_existing_package_or_import_directory_stays_unchanged(self):
        scout_names.write_pair(self.recipe, self.default)
        self.package.write_bytes(b"keep an existing package")
        with self.assertRaises(FileExistsError):
            share_assembly.pack(self.recipe, self.package)
        self.assertEqual(self.package.read_bytes(), b"keep an existing package")
        self.package.unlink()
        share_assembly.pack(self.recipe, self.package)
        self.dest.mkdir()
        existing = self.dest / share_assembly.RECIPE
        existing.write_bytes(b"keep an existing composition")
        with self.assertRaises(FileExistsError):
            share_assembly.unpack(self.package, self.dest)
        self.assertEqual(existing.read_bytes(), b"keep an existing composition")

    def test_invalid_or_hidden_zip_content_is_rejected_before_writing(self):
        self.recipe.write_text(json.dumps(self.default), encoding="utf-8")
        share_assembly.pack(self.recipe, self.package)
        valid = self.package.read_bytes()
        payload = self.recipe.read_bytes()
        link = ZipInfo(share_assembly.RECIPE)
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        cases = {
            "extra executable": _custom_zip([(share_assembly.RECIPE, payload), ("launch.exe", b"MZ")]),
            "extra save": _custom_zip([(share_assembly.RECIPE, payload), ("checkpoint.json", b"{}")]),
            "directory": _custom_zip([(share_assembly.RECIPE, payload), ("resources/", b"")]),
            "traversal": _custom_zip([("../composition.json", payload)]),
            "duplicate": _custom_zip([(share_assembly.RECIPE, payload)] * 2),
            "link": _custom_zip([(link, payload)]),
            "compressed": _custom_zip([(share_assembly.RECIPE, payload)], compression=ZIP_DEFLATED),
            "self extracting prefix": b"MZ" + valid,
            "hidden suffix": valid + b"hidden data",
            "archive too large": valid + bytes(share_assembly.PACKAGE_LIMIT),
            "oversized names": share_assembly._archive({share_assembly.RECIPE: payload,
                                                         share_assembly.NAMES: b"x" * 257}),
        }
        for case, invalid in cases.items():
            with self.subTest(case=case):
                self.package.write_bytes(invalid)
                with self.assertRaises((ValueError, OSError)):
                    share_assembly.unpack(self.package, self.dest)
                self.assertFalse(self.dest.exists())

    def test_only_bounded_digest_is_accepted_as_optional_lineage(self):
        self.recipe.write_text(json.dumps(self.default), encoding="utf-8")
        valid = b'{"upstream_sha256":"' + b"1" * 64 + b'"}'
        for invalid in (
            b"[]", b"123", b'{"upstream_sha256":1}', b'{"upstream_sha256":"file:///path"}',
            b'{"upstream_sha256":"' + b"A" * 64 + b'"}', valid.replace(b"}", b',"path":"private"}'),
            b'{"upstream_sha256":"' + b"1" * 64 + b'","upstream_sha256":"duplicate"}',
            b" " * 129,
        ):
            with self.subTest(invalid=invalid):
                self.package.write_bytes(share_assembly._archive({
                    share_assembly.RECIPE: self.recipe.read_bytes(),
                    share_assembly.LINEAGE: invalid,
                }))
                with self.assertRaises(ValueError):
                    share_assembly.unpack(self.package, self.dest)
                self.assertFalse(self.dest.exists())
        with self.assertRaises(ValueError):
            share_assembly.pack(self.recipe, self.package.with_name("invalid.mira-assembly.zip"),
                                direct_upstream="private/path")

    def test_invalid_data_cannot_be_packed_or_imported(self):
        for invalid in (
            {**self.default, "script": "res://unknown.gd"},
            {**self.v2, "relay_site": "../../arbitrary"},
            {**self.default, "schema": 3},
        ):
            with self.subTest(invalid=invalid):
                self.recipe.write_text(json.dumps(invalid), encoding="utf-8")
                with self.assertRaises(ValueError):
                    share_assembly.pack(self.recipe, self.package)
                self.assertFalse(self.package.exists())
                self.package.write_bytes(share_assembly._archive({share_assembly.RECIPE: self.recipe.read_bytes()}))
                with self.assertRaises(ValueError):
                    share_assembly.unpack(self.package, self.dest)
                self.assertFalse(self.dest.exists())
                self.package.unlink()
        self.package.write_bytes(share_assembly._archive({
            share_assembly.RECIPE: json.dumps(self.default).encode(),
            share_assembly.NAMES: b'{"scout_names":["A","../../path"],"script":"res://bad.gd"}',
        }))
        with self.assertRaises(ValueError):
            share_assembly.unpack(self.package, self.dest)
        self.assertFalse(self.dest.exists())

    def test_partial_import_cleans_only_its_new_output(self):
        scout_names.write_pair(self.recipe, self.default, ("河风", "砾光"))
        share_assembly.pack(self.recipe, self.package)
        original = self.package.read_bytes()
        open_file = Path.open

        def interrupted(path, *args, **kwargs):
            if path == self.dest / share_assembly.NAMES and args == ("xb",):
                raise OSError("fixture interrupted before writing second file")
            return open_file(path, *args, **kwargs)

        with patch.object(Path, "open", interrupted):
            with self.assertRaisesRegex(OSError, "fixture interrupted"):
                share_assembly.unpack(self.package, self.dest)
        self.assertFalse(self.dest.exists())
        self.assertEqual(self.package.read_bytes(), original)

    @unittest.skipUnless(GODOT, "Set GODOT_BIN to execute the real A-to-B proof")
    def test_recipient_plays_and_remixes_with_only_one_transferred_package(self):
        # The source/frozen Tk entry imports its adjacent modules as standalone scripts.
        tools = str(ROOT / "experiments/assembly/tools")
        sys.path.insert(0, tools)
        try:
            from composer_ui import inspect, load_display_names, save_new_selection
        finally:
            sys.path.remove(tools)
        author, recipient = self.root / "isolated A", self.root / "isolated B"
        author.mkdir()
        recipient.mkdir()
        name_pair = ("河风", "砾光")
        choice = compose_demo.derive_child(self.v2, routes="external", fog="none")
        source = author / "仅作者可见 & 原件.json"
        self.assertIsNone(save_new_selection(source, choice, names=name_pair))
        sent = author / f"sent work{share_assembly.SUFFIX}"
        share_assembly.pack(source, sent)
        transferred = recipient / f"转交 & 单文件{share_assembly.SUFFIX}"
        shutil.copyfile(sent, transferred)
        self.assertEqual(list(recipient.iterdir()), [transferred])
        shutil.rmtree(author)
        self.assertFalse(author.exists())

        incoming = share_assembly.unpack(transferred, recipient / "received")
        names, invalid = load_display_names(incoming)
        self.assertFalse(invalid)
        self.assertEqual(names, name_pair)
        self.assertEqual(inspect(incoming)[0], choice)
        protected = {p: p.read_bytes() for p in (
            transferred, incoming, scout_names.attachment_for(incoming),
        )}

        def play(selection, fog):
            profile = recipient / "profile"
            result = subprocess.run(
                [GODOT, "--headless", "--path", str(ROOT / "experiments/assembly"), "--",
                 "--smoke", "--composition", str(selection)], cwd=recipient,
                env={**os.environ, "APPDATA": str(profile), "XDG_DATA_HOME": str(profile)},
                capture_output=True, text=True, encoding="utf-8", timeout=25,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn(f"MIRA_ASSEMBLY_SMOKE provider=external fog={fog} route=38", result.stdout)
            self.assertIn("MIRA_ASSEMBLY_RELAY_SITE id=lower_relay center=(25, 19)", result.stdout)
            self.assertIn("MIRA_ASSEMBLY_SCOUT_NAMES count=2", result.stdout)

        play(incoming, "false")
        remixed = recipient / "B remix.json"
        changed = compose_demo.derive_child(inspect(incoming)[0], fog="shadow_fog")
        self.assertIsNone(save_new_selection(remixed, changed, names=names))
        play(remixed, "true")
        play(incoming, "false")
        self.assertEqual({p: p.read_bytes() for p in protected}, protected)
        print("MIRA_ASSEMBLY_SHARE one_package=true author_workspace=absent "
              "received_play=verified remix_play=verified originals=unchanged")


if __name__ == "__main__":
    unittest.main()
