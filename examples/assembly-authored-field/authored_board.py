"""Bounded authored-board data shared without importing the source player runner."""

import stat


ROUTES = ("grid_astar", "external")
FOGS = ("simple_fog", "shadow_fog", "none")


def check_board(payload):
    text = payload.decode("ascii").replace("\r\n", "\n")
    rows = text.removesuffix("\n").split("\n")
    if len(rows) != 24 or any(len(row) != 32 or set(row) - set(".#AB") for row in rows):
        raise ValueError("Map must have 24 rows of 32 cells with only . # A B.")
    if text.count("A") != 1 or text.count("B") != 1:
        raise ValueError("Place exactly one A and one B on the map.")
    return ("\n".join(rows) + "\n").encode("ascii")


def read_board(path, *, local_path):
    """Validate local intent before I/O, then normalize a bounded plain board."""
    path = local_path(path)
    meta = path.lstat()
    if not stat.S_ISREG(meta.st_mode) or getattr(meta, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError("Choose a regular map text file, not a link.")
    with path.open("rb") as stream:
        data = stream.read(1025)
    if len(data) > 1024:
        raise ValueError("Map data exceeds 1 KiB.")
    return check_board(data)
