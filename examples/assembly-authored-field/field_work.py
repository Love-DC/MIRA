"""Experimental one-file authored maps with explicit providers and direct parent IDs."""
import argparse
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from field_work_data import FieldWork, FieldWorkIO, LIMIT, SUFFIX, write_new
import run_authored_field as player


def _admit_local(path):
    return player._composition_validator()._local_manifest(path)


_io = FieldWorkIO(_admit_local)
read_work = _io.read_work
write_new_work = _io.write_new_work
derive_from_board = _io.derive_from_board


def create_work(board, destination, *, routes, fog):
    return write_new_work(player.read_board(board), destination, routes=routes, fog=fog)


def derive_work(source, destination, *, board=None, routes=None, fog=None, expected=None):
    data = player.read_board(board) if board is not None else None
    return derive_from_board(source, destination, board=data, routes=routes, fog=fog, expected=expected)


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
            write_new(args.destination, ".txt", work.board)
        else:
            return play_work(args.source, args.godot, expected=args.expect_sha256,
                             verify_share=args.verify_share)
    except (OSError, RuntimeError, ValueError, player.subprocess.TimeoutExpired) as error:
        parser.exit(1, f"Field work operation failed: {error}\n")
    print(f"MIRA_FIELD_WORK sha256={work.fingerprint} parent={work.direct_parent_sha256 or 'none'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
