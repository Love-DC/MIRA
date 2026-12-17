"""Prove two offline-derived editions can actually be distinguished in play."""
from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest

from mods.profile import plan
from test_profile_derivation_experiment import build_fixture, derive_fixture, snapshot
from test_session_loopback import BUILD, start


def materialize_board_rules(edition, output):
    # This is the toy game's interpretation of its validated MIRA plan, not a
    # platform rule or public compatibility contract.
    locked_plan = plan(edition)
    cooking = any(row["id"] == "demo.cooking" for row in locked_plan["ordered"])
    lock = json.dumps(locked_plan, sort_keys=True, separators=(",", ":")).encode()
    rules = {"mark": "blue" if cooking else "amber", "edition": sha256(lock).hexdigest()}
    output.write_text(json.dumps(rules, sort_keys=True) + "\n", encoding="ascii")


class DerivedSessionIntegration(unittest.TestCase):
    def play(self, temp, profile, expected_mark, rejects=()):
        with ExitStack() as stack:
            ready = temp / (profile.stem + ".port")
            host = start(
                stack, "host", "--ready", str(ready), "--build", BUILD, "--profile", str(profile)
            )
            deadline = time.monotonic() + 10
            while not ready.exists():
                if host.poll() is not None:
                    self.fail(f"host exited: {host.communicate()[1]}")
                if time.monotonic() >= deadline:
                    self.fail("host never reported ready")
                time.sleep(0.02)
            port = ready.read_text(encoding="ascii")

            def player(place, rules):
                return start(
                    stack, "join", "--port", port, "--place", place,
                    "--build", BUILD, "--profile", str(rules),
                )

            def result(proc, expected_code):
                stdout, stderr = proc.communicate(timeout=12)
                self.assertEqual(proc.returncode, expected_code, stderr)
                return json.loads(stdout)

            for rejected in rejects:
                with self.subTest(rejected=rejected.stem):
                    self.assertEqual(result(player("left", rejected), 2), {"error": "profile_mismatch"})

            copy = temp / (profile.stem + "-copy.json")
            copy.write_bytes(profile.read_bytes())
            left, right = player("left", profile), player("right", copy)
            self.assertEqual(len({host.pid, left.pid, right.pid}), 3)
            expected = {"board": {"left": expected_mark, "right": expected_mark}}
            self.assertEqual(result(left, 0), expected)
            self.assertEqual(result(right, 0), expected)

    def test_a_to_b_to_c_changes_play_without_mutating_any_ancestor(self):
        with TemporaryDirectory() as directory:
            temp = Path(directory)
            a, b, c = (temp / edition for edition in "ABC")
            build_fixture(a)
            original_a = snapshot(a)
            pa = plan(a)
            pb = derive_fixture(a, b, [{"op": "disable", "id": "demo.weather"}])
            original_b = snapshot(b)
            pc = derive_fixture(b, c, [{"op": "disable", "id": "demo.cooking"}])
            self.assertEqual(pc["ordered"], [row for row in pa["ordered"] if row["id"] == "demo.rules"])
            self.assertEqual(pb["disabled"], ["demo.weather"])
            self.assertEqual(pc["disabled"], ["demo.cooking", "demo.weather"])

            a_rules, b_rules, c_rules = (temp / (edition + ".json") for edition in "ABC")
            for edition, profile in ((a, a_rules), (b, b_rules), (c, c_rules)):
                materialize_board_rules(edition, profile)
            # B changes no board color but must not match A's exact edition.
            self.play(temp, a_rules, "blue", rejects=(b_rules,))
            self.play(temp, c_rules, "amber", rejects=(a_rules, b_rules))
            self.assertEqual(snapshot(a), original_a)
            self.assertEqual(snapshot(b), original_b)


if __name__ == "__main__":
    unittest.main()
