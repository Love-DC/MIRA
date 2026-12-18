"""Inspect one local Assembly work package before passing it to a recipient."""

import argparse
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from zipfile import BadZipFile

from experiments.assembly.tools import compose_demo, share_assembly


def describe_work(package, *, expected_parent=None):
    """Return only validated package identity and supported gameplay choices."""
    if expected_parent is not None and not re.fullmatch("[0-9a-f]{64}", expected_parent):
        raise ValueError("expected parent must be a complete lowercase SHA-256")
    with TemporaryDirectory(prefix="mira-inspect-work-") as folder:
        work = share_assembly.open_work(package, Path(folder) / "work")
        if expected_parent is not None and expected_parent != work.declared_upstream:
            raise ValueError("declared parent SHA-256 does not match")
        recipe = compose_demo._read_composition(work.composition)
        return {
            "work_sha256": work.fingerprint,
            "declared_parent_sha256": work.declared_upstream,
            "play_options": {key: recipe[key] for key in ("terrain", "routes", "fog", "relay_site") if key in recipe},
        }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    parser.add_argument("--expect-parent-sha256", help="Compare the declaration only, not authorship or a signature")
    args = parser.parse_args(argv)
    try:
        result = describe_work(args.package, expected_parent=args.expect_parent_sha256)
    except (BadZipFile, OSError, ValueError, RuntimeError, RecursionError):
        parser.exit(1, "Unable to verify work package or its expected parent.\n")
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
