"""Two-player shared-board fixture. Loopback only; not a production host."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
from secrets import compare_digest
import socket
from socketserver import StreamRequestHandler, ThreadingTCPServer
from threading import Condition

LOOPBACK = "127.0.0.1"
TIMEOUT = 8
CELLS = {"left", "right"}


def read_message(reader):
    raw = reader.readline(1025)
    if not raw.endswith(b"\n") or len(raw) > 1024:
        raise ValueError("invalid message size")
    msg = json.loads(raw)
    if not isinstance(msg, dict):
        raise ValueError("expected an object")
    return msg


def send_message(writer, message):
    writer.write(json.dumps(message, sort_keys=True).encode("ascii") + b"\n")
    writer.flush()


class BoardServer(ThreadingTCPServer):
    daemon_threads = True

    def __init__(self, identity, mark, result_file=None):
        self.identity = identity
        self.mark = mark
        self.result_file = result_file
        self.board = {}
        self.changed = Condition()
        super().__init__((LOOPBACK, 0), BoardHandler)


class BoardHandler(StreamRequestHandler):
    def handle(self):
        self.request.settimeout(TIMEOUT)
        server = self.server
        try:
            hello = read_message(self.rfile)
            if hello.get("build") != server.identity["build"]:
                send_message(self.wfile, {"error": "build_mismatch"})
                return
            if hello.get("profile") != server.identity["profile"]:
                send_message(self.wfile, {"error": "profile_mismatch"})
                return
            expected_invite = server.identity.get("invite")
            provided_invite = hello.get("invite")
            if expected_invite is not None and (
                not isinstance(provided_invite, str)
                or not provided_invite.isascii()
                or not compare_digest(provided_invite, expected_invite)
            ):
                send_message(self.wfile, {"error": "invite_required"})
                return
            send_message(self.wfile, {"joined": True})
            move = read_message(self.rfile).get("place")
            if not isinstance(move, str) or move not in CELLS:
                raise ValueError("unknown cell")
            with server.changed:
                if move in server.board:
                    raise ValueError("cell already occupied")
                updated = server.board | {move: server.mark}
                if set(updated) == CELLS and server.result_file is not None:
                    with server.result_file.open("x", encoding="ascii") as result_file:
                        result_file.write(json.dumps({"board": updated}, sort_keys=True) + "\n")
                server.board = updated
                server.changed.notify_all()
                ready = server.changed.wait_for(
                    lambda: set(server.board) == CELLS, timeout=TIMEOUT
                )
                result = {"board": server.board.copy()} if ready else {"error": "missing_peer"}
            send_message(self.wfile, result)
        except (OSError, ValueError):
            # End only this connection; the listener and other clients stay alive.
            pass


def join(port, identity, place):
    with socket.create_connection((LOOPBACK, port), timeout=TIMEOUT + 2) as conn:
        with conn.makefile("rb") as reader, conn.makefile("wb") as writer:
            send_message(writer, identity)
            reply = read_message(reader)
            if not reply.get("joined"):
                print(json.dumps(reply))
                return 2
            send_message(writer, {"place": place})
            reply = read_message(reader)
            print(json.dumps(reply, sort_keys=True))
            return 0 if "board" in reply else 3


def load_profile(path):
    with path.open("rb") as handle:
        raw = handle.read(4097)
    if len(raw) > 4096:
        raise ValueError("profile is too large")
    rules = json.loads(raw)
    if (
        not isinstance(rules, dict)
        or set(rules) not in ({"mark"}, {"mark", "edition"})
        or not isinstance(rules["mark"], str)
        or rules["mark"] not in {"blue", "amber"}
    ):
        raise ValueError("expected a single mark rule: blue or amber")
    if "edition" in rules and (
        not isinstance(rules["edition"], str)
        or not re.fullmatch("[a-f0-9]{64}", rules["edition"])
    ):
        raise ValueError("edition must be an exact lock digest")
    return sha256(raw).hexdigest(), rules["mark"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    host = modes.add_parser("host")
    host.add_argument("--ready", required=True, type=Path)
    host.add_argument("--result-file", type=Path, help="write this completed board to a fresh test result file")
    client = modes.add_parser("join")
    client.add_argument("--port", required=True, type=int)
    client.add_argument("--place", required=True, choices=sorted(CELLS))
    for mode in (host, client):
        mode.add_argument("--build", required=True)
        mode.add_argument("--profile", type=Path, required=True)
        mode.add_argument("--invite-file", type=Path, help="local file containing a disposable 32-hex token")
    args = parser.parse_args()
    if not re.fullmatch("[a-zA-Z0-9._-]{1,64}", args.build):
        parser.error("expected a build identifier")
    try:
        digest, mark = load_profile(args.profile)
    except (OSError, ValueError) as exc:
        parser.error(f"invalid local profile: {exc}")
    identity = {"build": args.build, "profile": digest}
    if args.invite_file is not None:
        try:
            with args.invite_file.open("rb") as invite_file:
                token = invite_file.read(34)
            if not re.fullmatch(b"[a-f0-9]{32}\n?", token):
                raise ValueError("expected a 32-hex invitation")
        except (OSError, ValueError) as exc:
            parser.error(f"invalid local invitation: {exc}")
        identity["invite"] = token.rstrip(b"\n").decode("ascii")
    if args.mode == "join":
        return join(args.port, identity, args.place)
    with BoardServer(identity, mark, args.result_file) as server:
        # The caller owns a disposable directory; publish the bound port only
        # after listening. Atomic rename keeps a polling client from reading it halfway.
        pending = args.ready.with_suffix(".pending")
        with pending.open("x", encoding="ascii") as handle:
            handle.write(str(server.server_address[1]))
        pending.replace(args.ready)
        server.serve_forever()


if __name__ == "__main__":
    raise SystemExit(main())
