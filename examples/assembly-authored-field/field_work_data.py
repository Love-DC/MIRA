"""Canonical field-work data and local file I/O; no player or CLI dependency."""
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import re

from authored_board import FOGS, ROUTES, check_board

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
        if self.routes not in ROUTES or self.fog not in FOGS:
            raise ValueError("Choose a bundled route and fog provider.")
        if self.direct_parent_sha256 is not None and (
            not isinstance(self.direct_parent_sha256, str) or not _SHA.fullmatch(self.direct_parent_sha256)
        ):
            raise ValueError("A direct parent must be one lowercase SHA-256.")
        board = check_board(self.board).decode("ascii")
        result = json.dumps({
            "schema": 1, "board": board, "routes": self.routes, "fog": self.fog,
            "direct_parent_sha256": self.direct_parent_sha256,
        }, separators=(",", ":"), sort_keys=True, ensure_ascii=True)
        return (result + "\n").encode("ascii")

    @property
    def fingerprint(self):
        return sha256(self.payload()).hexdigest()


def read_work(path, *, admit_local_path, expected=None):
    path = Path(path)
    if not path.name.endswith(SUFFIX):
        raise ValueError(f"Choose a {SUFFIX} work.")
    path = admit_local_path(path)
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


def write_new(path, suffix, data, *, admit_new_path=None):
    path = Path(path).absolute()
    if not path.name.endswith(suffix) or path.as_posix().startswith("//"):
        raise ValueError(f"Choose a new local {suffix} destination.")
    if admit_new_path is not None:
        path = admit_new_path(path)
    with path.open("xb") as out:
        out.write(data)


class FieldWorkIO:
    """Bind the same canonical field data to the caller's local file admission."""

    SUFFIX = SUFFIX

    def __init__(self, admit_local_path, *, admit_new_path=None):
        self._admit_local = admit_local_path
        self._admit_new = admit_new_path

    def read_work(self, path, *, expected=None):
        return read_work(path, admit_local_path=self._admit_local, expected=expected)

    def write_new_work(self, board, destination, *, routes, fog):
        work = FieldWork(check_board(board), routes, fog, None)
        write_new(destination, SUFFIX, work.payload(), admit_new_path=self._admit_new)
        return work

    def derive_from_board(self, source, destination, *, board, routes, fog, expected=None):
        parent = self.read_work(source, expected=expected)
        next_board = check_board(board) if board is not None else parent.board
        next_routes = routes if routes is not None else parent.routes
        next_fog = fog if fog is not None else parent.fog
        if (next_board, next_routes, next_fog) == (parent.board, parent.routes, parent.fog):
            raise ValueError("No changes to derive. Keep using the original work.")
        work = FieldWork(next_board, next_routes, next_fog, parent.fingerprint)
        write_new(destination, SUFFIX, work.payload(), admit_new_path=self._admit_new)
        return work
