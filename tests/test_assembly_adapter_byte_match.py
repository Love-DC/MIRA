import contextlib
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from experiments.assembly.tools import verify_upstream as verifier


class AdapterByteMatchTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        example = Path(verifier.__file__).parent / "adapter_candidate" / "example"
        self.candidate = root / "candidate"
        shutil.copytree(example, self.candidate)
        self.record = root / "record.json"
        self.source = root / "shadowcasting.py"
        self.source.write_bytes(b'raise RuntimeError("must never execute")\n')
        self.license = root / "LICENSE.txt"
        shutil.copyfile(verifier.SHADOW_NOTICE, self.license)
        override = patch.object(verifier, "SHADOW_SOURCE_SHA256", sha256(self.source.read_bytes()).hexdigest())
        override.start()
        self.addCleanup(override.stop)

    def run_verifier(self, *extra):
        stdout, stderr = StringIO(), StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = verifier.main(["--provider", "shadow_fog", "--source", str(self.source),
                                  "--license", str(self.license), "--candidate", str(self.candidate), *extra])
        return code, stdout.getvalue(), stderr.getvalue()

    def make_record(self):
        code, text, stderr = self.run_verifier()
        self.assertEqual((code, stderr), (0, ""))
        self.record.write_text(text, encoding="utf-8")
        return text

    def test_independent_example_round_trip_and_reproducible_bytes(self):
        text = self.make_record()
        self.assertEqual(self.make_record(), text)
        record = json.loads(text)
        self.assertEqual(record["kind"], "local-byte-match")
        self.assertEqual(record["upstream"]["revision"], verifier.SHADOW_COMMIT)
        self.assertEqual(record["candidate"]["id"], "example_vision")
        script = (self.candidate / "adapter.gd").read_bytes()
        self.assertEqual(record["candidate"]["script_sha256"], sha256(script).hexdigest())
        self.assertEqual(self.run_verifier("--check-record", str(self.record))[0], 0)

    def test_changed_candidate_bytes_invalidate_record(self):
        self.make_record()
        script = self.candidate / "adapter.gd"
        script.write_bytes(script.read_bytes() + b"# updated locally\n")
        code, _, stderr = self.run_verifier("--check-record", str(self.record))
        self.assertEqual(code, 1)
        self.assertIn("record does not match", stderr)

    def test_reject_wrong_capability_or_altered_upstream_license(self):
        manifest = self.candidate / "candidate.json"
        manifest.write_text(manifest.read_text().replace("vision.tiles", "routes.cardinal"))
        script = self.candidate / "adapter.gd"
        script.write_text("extends RefCounted\nfunc find_route(a: Vector2i, b: Vector2i, "
                          "c: Vector2i, d: Dictionary) -> Array[Vector2i]:\n\treturn []\n")
        code, _, stderr = self.run_verifier()
        self.assertEqual(code, 1)
        self.assertIn("candidate capability must be vision.tiles", stderr)
        self.license.write_bytes(self.license.read_bytes() + b"edited")
        code, _, stderr = self.run_verifier()
        self.assertEqual(code, 1)
        self.assertIn("license: SHA-256 mismatch", stderr)
