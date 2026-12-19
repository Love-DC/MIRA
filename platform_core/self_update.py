"""Plan a MIRA Windows preview update; never retain or run an installer."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

from tuf.api.exceptions import DownloadError, RepositoryError

from .https_transport import build_https_updater, tuf_cache_lock
from .signed_release import read_approved_release_info, stage_signed_release

APP_ID = "mira"


def approved_update_info(updater_factory, *, highest_sequence: int,
                         approved_sequence: int, approved_sha256: str):
    """Only signed metadata for the independently approved MIRA preview candidate.

    The caller owns the cache lock and trusted installed/accepted floor. The
    factory supplies a fresh trusted TUF Updater over the same protected cache
    for every check. This check never fetches the installer target.
    """
    if (type(highest_sequence) is not int or type(approved_sequence) is not int
            or not 1 <= highest_sequence < approved_sequence < 2**53):
        raise ValueError("an independently approved newer MIRA sequence is required")
    if type(approved_sha256) is not str or not re.fullmatch(r"[0-9a-f]{64}", approved_sha256):
        raise ValueError("an independently approved MIRA ZIP digest is required")
    return read_approved_release_info(
        updater_factory(), app_id=APP_ID, channel="preview", platform="windows", arch="x86_64",
        highest_sequence=highest_sequence, expected_candidate=(approved_sequence, approved_sha256),
    )


def preflight(updater, *, highest_sequence: int) -> dict:
    """The floor must come from trusted installed/previously accepted release state."""
    if type(highest_sequence) is not int or not 1 <= highest_sequence < 2**53:
        raise ValueError("a trusted positive MIRA release sequence is required")
    with stage_signed_release(updater, app_id=APP_ID, channel="preview", platform="windows",
                              arch="x86_64", highest_sequence=highest_sequence) as candidate:
        return {"app_id": APP_ID, "channel": "preview", "platform": "windows",
                "arch": "x86_64", "version": candidate.version, "sequence": candidate.sequence,
                "sha256": candidate.sha256, "size": candidate.path.stat().st_size,
                "activation": "not-performed"}


def https_plan(feed, *, root_file: Path, root_sha256: str, cache: Path, highest_sequence: int):
    if not re.fullmatch(r"[0-9a-f]{64}", root_sha256) or root_file.is_symlink() or not root_file.is_file():
        raise ValueError("an independent root file and pinned SHA-256 are required")
    with root_file.open("rb") as handle:
        root = handle.read(512 * 1024 + 1)
    if len(root) > 512 * 1024 or sha256(root).hexdigest() != root_sha256:
        raise ValueError("TUF root does not match the configured fingerprint")
    with tuf_cache_lock(cache):
        updater = build_https_updater(base_url=feed, bootstrap=root, cache_dir=cache)
        return preflight(updater, highest_sequence=highest_sequence)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--feed", required=True)
    parser.add_argument("--trusted-root", required=True, type=Path)
    parser.add_argument("--root-sha256", required=True, help="obtain independently, never from the release feed")
    parser.add_argument("--cache", required=True, type=Path, help="existing user-private TUF directory")
    parser.add_argument("--highest-sequence", required=True, type=int,
                        help="maximum of installed and previously accepted MIRA release sequence; not from the feed")
    args = parser.parse_args()
    try:
        plan = https_plan(args.feed, root_file=args.trusted_root, root_sha256=args.root_sha256,
                          cache=args.cache, highest_sequence=args.highest_sequence)
    except (OSError, ValueError, RepositoryError, DownloadError) as error:
        print(f"MIRA update preflight refused: {error}", file=sys.stderr)
        return 1
    print(json.dumps(plan, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
