"""Interpret the editor's bounded, data-only play parameters (not shell input)."""
import re

from run_authored_field import FOGS, ROUTES


def read_play_args(text):
    """Return a map digest and two bundled provider IDs, without executing anything."""
    if not isinstance(text, str) or len(text) > 160 or not text.isascii():
        raise ValueError("Unsupported play parameters.")
    tokens = text.split()
    if (len(tokens) != 6 or tokens[::2] != ["--expect-sha256", "--routes", "--fog"]
            or re.fullmatch(r"[0-9a-f]{64}", tokens[1]) is None
            or tokens[3] not in ROUTES or tokens[5] not in FOGS):
        raise ValueError("Unsupported play parameters.")
    return tokens[1], tokens[3], tokens[5]
