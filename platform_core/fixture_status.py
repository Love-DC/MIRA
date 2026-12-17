"""Read the recorded Platform Check slots and verify their local bytes only."""
from pathlib import Path

from .fixture_install import _verified, fixture_prefix, read_fixture_state

_VERSIONS = {"A": "0.1.0", "B": "0.2.0"}


def fixture_version(slot: str) -> str:
    """Return the known version of a pinned Platform Check slot."""
    return _VERSIONS[slot]


def fixture_status(root):
    root = Path(root)
    current, previous = read_fixture_state(root)

    def describe(slot):
        if slot is None:
            return None
        try:
            _verified(root / f"{fixture_prefix()}-{slot}.bin", slot)
        except (OSError, ValueError):
            intact = False
        else:
            intact = True
        return {"slot": slot, "version": fixture_version(slot), "verified": intact}

    return {"app_id": "platform-check", "current": describe(current), "previous": describe(previous)}
