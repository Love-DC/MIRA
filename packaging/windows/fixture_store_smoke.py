"""Exercise MIRA's app-owned fixture lifecycle using real fixture executables."""
import argparse
from pathlib import Path
import platform

from platform_core.fixture_install import FixtureStore


def verify(condition, message):
    if not condition:
        raise RuntimeError(message)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", required=True, type=Path)
    parser.add_argument("--work", required=True, type=Path)
    args = parser.parse_args()
    fixture = args.fixtures.resolve()
    work = args.work.resolve()
    store = work / "mira-fixture-store"
    saves = work / "mira-fixture-saves"
    saves.mkdir()
    marker = saves / "platform-check-fixture-v1.marker"
    name = "platform-check.exe" if platform.system() == "Windows" else "platform-check"
    a, b = (fixture / slot / name for slot in ("A", "B"))
    log = work / "fixture-store.log"

    def record(message):
        print(message, flush=True)
        with log.open("a", encoding="utf-8") as handle:
            print(message, file=handle)

    manager = FixtureStore(store)
    verify(manager.state() == (None, None), "Store not empty initially")
    manager.install("A", a)
    verify(manager.state() == ("A", None), "A not active")
    verify(manager.launch(action="write", state_dir=saves) == 0, "A launch/write failed")
    original = marker.read_bytes()
    record("A installed, launched, and wrote fixture save")

    manager.install("B", b)
    verify(FixtureStore(store).state() == ("B", "A"), "B/A state did not persist")
    verify(manager.launch(action="read", state_dir=saves) == 0, "B launch/read failed")
    verify(marker.read_bytes() == original, "B changed fixture save")
    record("B installed, persisted, and loaded A's save")

    try:
        manager.install("A", b)
    except (OSError, ValueError):
        pass
    else:
        raise RuntimeError("Wrong-version bytes bypassed the embedded digest pin")
    verify(manager.state() == ("B", "A"), "Rejected input changed active version")

    verify(manager.rollback() == "A", "Rollback did not select A")
    verify(FixtureStore(store).state()[0] == "A", "Rollback did not persist")
    verify(manager.launch(action="read", state_dir=saves) == 0, "Rolled-back A launch failed")
    verify(marker.read_bytes() == original, "Rollback changed fixture save")
    record("MIRA rejected wrong bytes, rolled back to A, and preserved fixture save")


if __name__ == "__main__":
    main()
