"""Experimental one-file authored maps with explicit providers and direct parent IDs."""
import argparse
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

import run_authored_field as player

SUFFIX = ".mira-field.json"
LIMIT = 2048
_FIELDS = {"schema", "board", "routes", "fog", "direct_parent_sha256"}
_SHA = re.compile(r"[0-9a-f]{64}")


@dataclass(frozen=True)
class FieldWork:
    board: bytes
    routes: str
    fog: str
    direct_parent_sha256: str | None

    def payload(self):
        if self.routes not in player.ROUTES or self.fog not in player.FOGS:
            raise ValueError("Choose a bundled route and fog provider.")
        if self.direct_parent_sha256 is not None and (
            not isinstance(self.direct_parent_sha256, str) or not _SHA.fullmatch(self.direct_parent_sha256)
        ):
            raise ValueError("A direct parent must be one lowercase SHA-256.")
        board = player.check_board(self.board).decode("ascii")
        result = json.dumps({
            "schema": 1, "board": board, "routes": self.routes, "fog": self.fog,
            "direct_parent_sha256": self.direct_parent_sha256,
        }, separators=(",", ":"), sort_keys=True, ensure_ascii=True)
        return (result + "\n").encode("ascii")

    @property
    def fingerprint(self):
        return sha256(self.payload()).hexdigest()


def read_work(path, *, expected=None):
    path = Path(path)
    if not path.name.endswith(SUFFIX):
        raise ValueError(f"Choose a {SUFFIX} work.")
    path = player._composition_validator()._local_manifest(path)
    with path.open("rb") as input_file:
        raw = input_file.read(LIMIT + 1)
    if len(raw) > LIMIT:
        raise ValueError("Field work is larger than 2 KiB.")
    if expected is not None and (not _SHA.fullmatch(expected) or sha256(raw).hexdigest() != expected):
        raise ValueError("Field work does not match the expected SHA-256.")
    data = json.loads(raw.decode("ascii"))
    if (type(data) is not dict or set(data) != _FIELDS
            or type(data["schema"]) is not int or data["schema"] != 1
            or any(type(data[key]) is not str for key in ("board", "routes", "fog"))):
        raise ValueError("Unsupported experimental field work schema.")
    work = FieldWork(data["board"].encode("ascii"), data["routes"], data["fog"],
                     data["direct_parent_sha256"])
    if raw != work.payload():
        raise ValueError("Choose the original canonical field work bytes.")
    return work


def _write_new(path, suffix, data):
    path = Path(path).absolute()
    if not path.name.endswith(suffix) or path.as_posix().startswith("//"):
        raise ValueError(f"Choose a new local {suffix} destination.")
    with path.open("xb") as out:
        out.write(data)


def write_new_work(board, destination, *, routes, fog):
    work = FieldWork(player.check_board(board), routes, fog, None)
    _write_new(destination, SUFFIX, work.payload())
    return work


def create_work(board, destination, *, routes, fog):
    return write_new_work(player.read_board(board), destination, routes=routes, fog=fog)


def derive_work(source, destination, *, board=None, routes=None, fog=None, expected=None):
    parent = read_work(source, expected=expected)
    data = player.read_board(board) if board is not None else None
    return _derive(parent, destination, board=data, routes=routes, fog=fog)


def derive_from_board(source, destination, *, board, routes, fog, expected):
    parent = read_work(source, expected=expected)
    return _derive(parent, destination, board=board, routes=routes, fog=fog)


def _derive(parent, destination, *, board, routes, fog):
    next_board = player.check_board(board) if board is not None else parent.board
    next_routes, next_fog = routes if routes is not None else parent.routes, fog if fog is not None else parent.fog
    if (next_board, next_routes, next_fog) == (parent.board, parent.routes, parent.fog):
        raise ValueError("No changes to derive. Keep using the original work.")
    work = FieldWork(next_board, next_routes, next_fog, parent.fingerprint)
    _write_new(destination, SUFFIX, work.payload())
    return work


def play_work(source, godot, *, expected=None, verify_share=False):
    work = read_work(source, expected=expected)
    with TemporaryDirectory(prefix="mira-field-work-") as temp:
        map_path = Path(temp) / "authored.txt"
        map_path.write_bytes(work.board)
        return player.run(godot, map_path, verify_share=verify_share,
                          expected_sha256=sha256(work.board).hexdigest(), routes=work.routes, fog=work.fog)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    create = commands.add_parser("create", help="pack one local board into a new experimental work")
    create.add_argument("board", type=Path)
    create.add_argument("destination", type=Path)
    create.add_argument("--routes", choices=player.ROUTES, default="grid_astar")
    create.add_argument("--fog", choices=player.FOGS, default="simple_fog")
    derive = commands.add_parser("derive", help="make a separate child from an exact local parent")
    derive.add_argument("source", type=Path)
    derive.add_argument("destination", type=Path)
    derive.add_argument("--board", type=Path)
    derive.add_argument("--routes", choices=player.ROUTES)
    derive.add_argument("--fog", choices=player.FOGS)
    derive.add_argument("--expect-sha256", help="optional independently obtained SHA-256 of the parent file")
    extract = commands.add_parser("extract", help="write a new editable text copy without changing the work")
    extract.add_argument("source", type=Path)
    extract.add_argument("destination", type=Path)
    extract.add_argument("--expect-sha256")
    play = commands.add_parser("play", help="explicitly start the trusted local Godot Player")
    play.add_argument("source", type=Path)
    play.add_argument("--godot", type=Path, required=True)
    play.add_argument("--expect-sha256")
    play.add_argument("--verify-share", action="store_true", help="use the existing headless topology/player proof")
    args = parser.parse_args(argv)
    try:
        if args.action == "create":
            work = create_work(args.board, args.destination, routes=args.routes, fog=args.fog)
        elif args.action == "derive":
            work = derive_work(args.source, args.destination, board=args.board, routes=args.routes,
                               fog=args.fog, expected=args.expect_sha256)
        elif args.action == "extract":
            work = read_work(args.source, expected=args.expect_sha256)
            _write_new(args.destination, ".txt", work.board)
        else:
            return play_work(args.source, args.godot, expected=args.expect_sha256,
                             verify_share=args.verify_share)
    except (OSError, RuntimeError, ValueError, player.subprocess.TimeoutExpired) as error:
        parser.exit(1, f"Field work operation failed: {error}\n")
    print(f"MIRA_FIELD_WORK sha256={work.fingerprint} parent={work.direct_parent_sha256 or 'none'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
