import json
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from experiments.assembly.tools import verify_upstream as pins


class ReceivedAdapterRecordTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.candidate = root / "candidate"
        self.candidate.mkdir()
        self.declaration = self.candidate / "candidate.json"
        self.adapter = self.candidate / "adapter.gd"
        self.receipt = root / "reviewed-inputs.json"
        self.declaration.write_text(json.dumps({
            "id": "friend_routes", "contract": 1, "capability": "routes.cardinal", "script": "adapter.gd",
        }), encoding="utf-8")
        self.adapter.write_text(
            "extends RefCounted\n"
            "func find_route(a: Vector2i, b: Vector2i, c: Vector2i, d: Dictionary) -> Array[Vector2i]:\n"
            "    assert(false, \"candidate must not run\")\n    return []\n", encoding="utf-8")
        self.record = {
            "schema": 1, "kind": "local-byte-match",
            "upstream": {
                "provider": "external", "revision": pins.COMMIT,
                "source_url": f"{pins.URL}/Code_Python/GridSearch.py",
                "source_sha256": pins.SOURCE_SHA256, "license_label": "MIT",
                "license_sha256": pins.LICENSE_SHA256,
            },
            "candidate": {
                "id": "friend_routes", "capability": "routes.cardinal",
                "manifest_sha256": sha256(self.declaration.read_bytes()).hexdigest(),
                "script_sha256": sha256(self.adapter.read_bytes()).hexdigest(),
            },
        }

    def check(self, *args):
        self.receipt.write_bytes((json.dumps(self.record, indent=2, sort_keys=True) + "\n").encode())
        command = [sys.executable, "-m", "experiments.assembly.tools.verify_upstream", "--candidate",
                   str(self.candidate), "--received-record", str(self.receipt), *args]
        return subprocess.run(command, capture_output=True, text=True, check=False, timeout=10)

    def test_received_record_checks_known_references_without_local_upstream_files(self):
        result = self.check()
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        self.assertIn("original upstream files were not rechecked", result.stdout)
        self.assertIn("does not replace checking original upstream", result.stdout)
        self.assertIn("does not prove authorship", result.stdout)
        self.assertIn("does not authorize installation or distribution", result.stdout)
        self.assertNotIn(str(self.candidate), result.stdout)

    def test_tampered_candidate_and_unrecognized_reference_are_refused(self):
        self.record["upstream"]["source_url"] = "https://example.invalid/a.py"
        wrong_source = self.check()
        self.assertEqual(wrong_source.returncode, 1)
        self.assertIn("record does not match", wrong_source.stderr)
        self.record["upstream"]["source_url"] = f"{pins.URL}/Code_Python/GridSearch.py"
        self.adapter.write_bytes(self.adapter.read_bytes() + b"# changed\n")
        changed = self.check()
        self.assertEqual(changed.returncode, 1)
        self.assertIn("record does not match", changed.stderr)

    def test_received_check_cannot_be_misrepresented_as_original_source_verification(self):
        mixed = self.check("--source", "anonymous.py", "--license", "LICENSE")
        self.assertEqual(mixed.returncode, 2)
        self.assertIn("separate from original upstream verification", mixed.stderr)
