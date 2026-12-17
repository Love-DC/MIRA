"""Start one fixture server and two independent players without any hosting service."""
from contextlib import ExitStack
import json
from pathlib import Path
from secrets import token_hex
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "session_loopback.py"
BUILD = "board-0.1.0"


def start(stack, *args):
    proc = stack.enter_context(
        subprocess.Popen(
            [sys.executable, str(FIXTURE), *args],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
    )

    def stop():
        if proc.poll() is None:
            proc.kill()
        proc.wait(timeout=5)

    stack.callback(stop)
    return proc


class SessionLoopbackTest(unittest.TestCase):
    def test_exact_host_rejects_other_build_or_profile_and_shares_board(self):
        with TemporaryDirectory() as directory, ExitStack() as stack:
            ready = Path(directory) / "board.port"
            profile = Path(directory) / "rules.json"
            player_copy = Path(directory) / "copied-rules.json"
            other_rules = Path(directory) / "different-rules.json"
            profile.write_bytes(b'{"mark": "amber"}\n')
            player_copy.write_bytes(profile.read_bytes())
            other_rules.write_bytes(b'{"mark": "blue"}\n')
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

            def player(place, build=BUILD, profile_path=player_copy):
                return start(
                    stack, "join", "--port", port, "--place", place,
                    "--build", build, "--profile", str(profile_path),
                )

            def result(proc, expected_code):
                stdout, stderr = proc.communicate(timeout=12)
                self.assertEqual(proc.returncode, expected_code, stderr)
                return json.loads(stdout)

            self.assertEqual(
                result(player("left", build="board-0.2.0"), 2), {"error": "build_mismatch"}
            )
            self.assertEqual(
                result(player("right", profile_path=other_rules), 2), {"error": "profile_mismatch"}
            )
            left = player("left")
            right = player("right")
            self.assertEqual(len({host.pid, left.pid, right.pid}), 3)
            board = {"board": {"left": "amber", "right": "amber"}}
            self.assertEqual(result(left, 0), board)
            self.assertEqual(result(right, 0), board)


    def test_parallel_invited_rooms_reject_cross_invites_and_keep_results_separate(self):
        with TemporaryDirectory() as directory, ExitStack() as stack:
            def room(name, build, mark):
                home = Path(directory) / name
                home.mkdir()
                ready, profile, invite, output = (home / p for p in
                    ("board.port", "rules.json", "invitation.txt", "completed.json"))
                profile.write_text(json.dumps({"mark": mark}) + "\n", encoding="ascii")
                invite.write_text(token_hex(16), encoding="ascii")
                host = start(stack, "host", "--ready", str(ready), "--build", build,
                             "--profile", str(profile), "--invite-file", str(invite),
                             "--result-file", str(output))
                return dict(host=host, ready=ready, profile=profile, invite=invite, output=output,
                            build=build, mark=mark)

            amber = room("amber", BUILD, "amber")
            blue = room("blue", "board-0.2.0", "blue")
            deadline = time.monotonic() + 10
            for target in (amber, blue):
                while not target["ready"].exists():
                    host = target["host"]
                    if host.poll() is not None:
                        self.fail(f"host exited: {host.communicate()[1]}")
                    if time.monotonic() >= deadline:
                        self.fail("host never reported ready")
                    time.sleep(0.02)
                target["port"] = target["ready"].read_text(encoding="ascii")
            self.assertNotEqual(amber["port"], blue["port"])

            def client(target, cell, invite, *, build=None):
                args = ["join", "--port", target["port"], "--place", cell,
                        "--build", build or target["build"], "--profile", str(target["profile"])]
                if invite is not None:
                    args += ["--invite-file", str(invite)]
                return start(stack, *args)

            def result(proc, code):
                stdout, stderr = proc.communicate(timeout=12)
                self.assertEqual(proc.returncode, code, stderr)
                return json.loads(stdout)

            for target, other in [(amber, blue), (blue, amber)]:
                self.assertEqual(result(client(target, "left", None), 2), {"error": "invite_required"})
                self.assertEqual(result(client(target, "left", other["invite"]), 2),
                                 {"error": "invite_required"})
                self.assertEqual(result(client(target, "right", target["invite"], build=other["build"]), 2),
                                 {"error": "build_mismatch"})
                self.assertFalse(target["output"].exists())

            clients = [(target, client(target, cell, target["invite"]))
                       for cell in ("left", "right") for target in (amber, blue)]
            self.assertEqual(len({p.pid for _, p in clients} | {amber["host"].pid, blue["host"].pid}), 6)
            for target, proc in clients:
                expected = {"board": {"left": target["mark"], "right": target["mark"]}}
                self.assertEqual(result(proc, 0), expected)
                self.assertEqual(json.loads(target["output"].read_text(encoding="ascii")), expected)
            self.assertNotEqual(amber["output"].read_bytes(), blue["output"].read_bytes())


if __name__ == "__main__":
    unittest.main()
