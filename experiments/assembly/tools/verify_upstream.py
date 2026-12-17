"""Verify only the two local, pinned GridSearch upstream input files."""
import argparse
from hashlib import file_digest
from pathlib import Path
import sys

COMMIT = "c399ce63f1ed4da8bdbf3e2bbed8173b048d1a5a"
URL = f"https://raw.githubusercontent.com/gabrielegilardi/GridSearch/{COMMIT}"
SOURCE_SHA256 = "3e80c82369585edb6b90be17dced8c4644c274f69d6bcb9588d93c74a99f5d92"
LICENSE_SHA256 = "5612e8761de39d8f5d52670c169f1e22d31333075bfe42e16e16e5ef160ebb78"
LOCAL_NOTICE = Path(__file__).resolve().parent.parent / "upstream" / "GridSearch-LICENSE.txt"


def verify_file(path, expected, label):
    if not path.is_file():
        raise ValueError(f"{label}: expected a local file: {path}")
    with path.open("rb") as handle:
        actual = file_digest(handle, "sha256").hexdigest()
    if actual != expected:
        raise ValueError(f"{label}: SHA-256 mismatch; expected {expected}, got {actual}")


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog=(
            f"Inputs, obtained separately: {URL}/Code_Python/GridSearch.py and {URL}/LICENSE. "
            "No downloading, importing, or execution of upstream code."
        ),
    )
    parser.add_argument("--source", type=Path, required=True, help="original GridSearch.py")
    parser.add_argument("--license", type=Path, required=True, help="original upstream LICENSE")
    args = parser.parse_args(argv)
    try:
        verify_file(args.source, SOURCE_SHA256, "Upstream source")
        verify_file(args.license, LICENSE_SHA256, "Upstream MIT license")
        verify_file(LOCAL_NOTICE, LICENSE_SHA256, "MIRA's preserved MIT notice")
    except (OSError, ValueError) as error:
        print(f"GridSearch verification failed: {error}", file=sys.stderr)
        return 1
    print(f"Verified GridSearch {COMMIT}: exact source and byte-identical MIT notice.")
    print("This checks upstream inputs only; it does not execute upstream code or test the adapter.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
