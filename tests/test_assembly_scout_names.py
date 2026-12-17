"""Safe display attachments do not write over recipes or old name data."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from experiments.assembly.tools import scout_names


class ScoutNamesTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.choice = Path(folder.name) / "my choice & draft.json"
        self.attachment = scout_names.attachment_for(self.choice)
        self.value = {"schema": 1, "terrain": "chunk_map", "orders": "rts_units",
                      "routes": "grid_astar", "fog": "simple_fog", "snapshot": "local_json"}

    def test_names_are_a_distinct_two_text_file_and_recipe_bytes_do_not_change(self):
        original = self.choice.with_name("original.json")
        scout_names.write_pair(original, self.value)
        scout_names.write_pair(self.choice, self.value, ("河风", "砾光"))
        self.assertEqual(original.read_bytes(), self.choice.read_bytes())
        self.assertEqual(self.attachment.name, self.choice.name + ".names.json")
        self.assertEqual(scout_names.read_optional(self.choice), ("河风", "砾光"))
        self.assertEqual(scout_names.read_optional(original), ())
        self.assertEqual(json.loads(self.attachment.read_bytes()), {"scout_names": ["河风", "砾光"]})

    def test_neither_existing_member_of_pair_is_overwritten(self):
        for occupied in (self.choice, self.attachment):
            with self.subTest(occupied=occupied):
                occupied.write_bytes(b"existing")
                with self.assertRaises(FileExistsError):
                    scout_names.write_pair(self.choice, self.value, ("河风", "砾光"))
                self.assertEqual(occupied.read_bytes(), b"existing")
                other = self.choice if occupied == self.attachment else self.attachment
                self.assertFalse(other.exists())
                occupied.unlink()

    def test_interrupted_write_cleans_only_its_new_files(self):
        untouched = self.choice.with_name("unrelated.json")
        untouched.write_bytes(b"keep")
        create = scout_names._create

        def interrupted(path, data, owned):
            create(path, data, owned)
            if path == self.choice:
                raise OSError("interrupted recipe write")

        with patch.object(scout_names, "_create", side_effect=interrupted):
            with self.assertRaisesRegex(OSError, "interrupted"):
                scout_names.write_pair(self.choice, self.value, ("河风", "砾光"))
        self.assertFalse(self.choice.exists())
        self.assertFalse(self.attachment.exists())
        self.assertEqual(untouched.read_bytes(), b"keep")

    def test_rejects_non_names_size_and_links(self):
        for value in [
            {"scout_names": ["../path", "B"]}, {"scout_names": ["A", "B"], "script": "test.gd"},
            {"scout_names": ["A", "‮B"]}, {"scout_names": ["A", "B", "C"]},
            {"scout_names": ["A", 1]}, {"scout_names": ["A", "河" * 200]},
        ]:
            with self.subTest(value=value):
                self.attachment.write_text(json.dumps(value), encoding="utf-8")
                with self.assertRaises(ValueError):
                    scout_names.read_optional(self.choice)
        self.attachment.unlink()
        original = self.choice.with_name("outside.json")
        original.write_text('{"scout_names":["Real","Names"]}', encoding="utf-8")
        try:
            self.attachment.symlink_to(original)
        except OSError:
            self.skipTest("symlinks unavailable on this host")
        with self.assertRaisesRegex(ValueError, "不能是链接"):
            scout_names.read_optional(self.choice)
        self.assertEqual(original.read_text(encoding="utf-8"), '{"scout_names":["Real","Names"]}')
