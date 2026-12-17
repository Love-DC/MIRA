import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from experiments.assembly.tools.adapter_candidate.check_adapter import check, main


class AdapterPreflightTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.candidate = self.root / "candidate"
        self.candidate.mkdir()
        self.manifest = self.candidate / "candidate.json"
        self.script = self.candidate / "adapter.gd"
        self.declare()
        self.script.write_text(
            "extends RefCounted\nfunc find_route(\n a: Vector2i, b: Vector2i, "
            "c: Vector2i, d: Dictionary\n) -> Array[Vector2i]:\n\treturn []\n"
        )

    def declare(self, **overrides):
        manifest = dict(id="example", capability="routes.cardinal", contract=1, script="adapter.gd")
        self.manifest.write_text(json.dumps(manifest | overrides))

    def test_route_and_vision_shape(self):
        self.assertEqual(check(self.candidate), ("example", "routes.cardinal"))
        self.declare(capability="vision.tiles")
        self.script.write_text("extends RefCounted\nfunc visible_tiles(a: Array[Vector2i], "
                               "b: Vector2i, c: Dictionary = {}) -> Dictionary:\n\treturn {}\n")
        self.assertEqual(check(self.candidate), ("example", "vision.tiles"))

    def test_extra_resources_rejected(self):
        (self.candidate / "data.png").touch()
        with self.assertRaisesRegex(ValueError, "only"):
            check(self.candidate)

    def test_manifest_cannot_point_outside(self):
        self.declare(script="../anything.gd")
        with self.assertRaisesRegex(ValueError, "script must"):
            check(self.candidate)

    def test_script_link_rejected(self):
        outside = self.root / "outside.gd"
        self.script.rename(outside)
        try:
            self.script.symlink_to(outside)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks unavailable")
        with self.assertRaisesRegex(ValueError, "not a link"):
            check(self.candidate)

    def test_duplicate_fields_and_boolean_contract_are_rejected(self):
        self.declare(contract=True)
        with self.assertRaisesRegex(ValueError, "contract 1"):
            check(self.candidate)
        self.manifest.write_text('{"id":"example","id":"another"}')
        with self.assertRaisesRegex(ValueError, "duplicate key"):
            check(self.candidate)

    def test_signature_mismatch_and_helpful_cli_error(self):
        self.script.write_text("extends RefCounted\n# func find_route():\n")
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            self.assertEqual(main([str(self.candidate)]), 1)
        self.assertIn("missing the typed function declaration", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
