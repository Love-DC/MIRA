"""Verify local, pinned upstream source and license inputs."""
import argparse
from hashlib import file_digest, sha256
import json
from pathlib import Path
import stat
import sys

if __package__:
    from .adapter_candidate import check_adapter
else:
    from adapter_candidate import check_adapter

COMMIT = "c399ce63f1ed4da8bdbf3e2bbed8173b048d1a5a"
URL = f"https://raw.githubusercontent.com/gabrielegilardi/GridSearch/{COMMIT}"
SOURCE_SHA256 = "3e80c82369585edb6b90be17dced8c4644c274f69d6bcb9588d93c74a99f5d92"
LICENSE_SHA256 = "5612e8761de39d8f5d52670c169f1e22d31333075bfe42e16e16e5ef160ebb78"
LOCAL_NOTICE = Path(__file__).resolve().parent.parent / "upstream" / "GridSearch-LICENSE.txt"
SHADOW_COMMIT = "691243e65969a377a0a69a0ebd53ea00205d36f3"
SHADOW_URL = f"https://raw.githubusercontent.com/370417/symmetric-shadowcasting/{SHADOW_COMMIT}"
SHADOW_SOURCE_SHA256 = "801ed5d474c077480eecd3e97e59f39fb53f5abb67a49ec6bbf675f6669521ce"
SHADOW_LICENSE_SHA256 = "a2010f343487d3f7618affe54f789f5487602331c0a8d03f49e9a7c547cf0499"
SHADOW_NOTICE = LOCAL_NOTICE.with_name("SymmetricShadowcasting-CC0.txt")


def verify_file(path, expected, label):
    if not path.is_file():
        raise ValueError(f"{label}: expected a local file: {path}")
    with path.open("rb") as handle:
        actual = file_digest(handle, "sha256").hexdigest()
    if actual != expected:
        raise ValueError(f"{label}: SHA-256 mismatch; expected {expected}, got {actual}")


def _candidate_digest(path):
    with path.open("rb") as file:
        data = file.read(check_adapter.LIMIT + 1)
    if len(data) > check_adapter.LIMIT:
        raise ValueError(f"{path.name} exceeds {check_adapter.LIMIT} bytes")
    return sha256(data).hexdigest()


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog=(
            f"Inputs, obtained separately: {URL}/Code_Python/GridSearch.py and {URL}/LICENSE. "
            f"For shadow_fog: {SHADOW_URL}/shadowcasting.py and {SHADOW_URL}/LICENSE.txt. "
            "No downloading, importing, or execution of upstream code."
        ),
    )
    parser.add_argument("--provider", choices=("external", "shadow_fog"), default="external",
                        help="adapter to verify (default: external, for GridSearch)")
    parser.add_argument("--source", type=Path, help="original upstream source file")
    parser.add_argument("--license", type=Path, help="original upstream license file")
    parser.add_argument("--candidate", type=Path,
                        help="emit a JSON byte-match record for a local adapter candidate")
    parser.add_argument("--check-record", type=Path,
                        help="check an existing JSON record rather than emit one (requires --candidate)")
    parser.add_argument("--received-record", type=Path,
                        help="check a received record and candidate against known pins, without upstream files")
    args = parser.parse_args(argv)
    receiving = args.received_record is not None
    if receiving:
        if args.candidate is None or args.source is not None or args.license is not None or args.check_record is not None:
            parser.error("--received-record requires --candidate and is separate from original upstream verification")
    elif args.source is None or args.license is None:
        parser.error("--source and --license are required for original upstream verification")
    if args.check_record is not None and args.candidate is None:
        parser.error("--check-record requires --candidate")
    if args.provider == "shadow_fog":
        name, revision, license_id = "Symmetric Shadowcasting", SHADOW_COMMIT, "CC0"
        source_url = f"{SHADOW_URL}/shadowcasting.py"
        capability = "vision.tiles"
        source_sha, license_sha, notice = SHADOW_SOURCE_SHA256, SHADOW_LICENSE_SHA256, SHADOW_NOTICE
    else:
        name, revision, license_id = "GridSearch", COMMIT, "MIT"
        source_url = f"{URL}/Code_Python/GridSearch.py"
        capability = "routes.cardinal"
        source_sha, license_sha, notice = SOURCE_SHA256, LICENSE_SHA256, LOCAL_NOTICE
    try:
        if not receiving:
            verify_file(args.source, source_sha, "Upstream source")
            verify_file(args.license, license_sha, f"Upstream {license_id} license")
        verify_file(notice, license_sha, f"MIRA's preserved {license_id} notice")
        if args.candidate is not None:
            provider_id, candidate_capability = check_adapter.check(args.candidate)
            if candidate_capability != capability:
                raise ValueError(f"candidate capability must be {capability} for {args.provider}")
            record = {
                "schema": 1,
                "kind": "local-byte-match",
                "upstream": {
                    "provider": args.provider, "revision": revision, "source_url": source_url,
                    "source_sha256": source_sha, "license_label": license_id, "license_sha256": license_sha,
                },
                "candidate": {
                    "id": provider_id, "capability": candidate_capability,
                    "manifest_sha256": _candidate_digest(args.candidate / "candidate.json"),
                    "script_sha256": _candidate_digest(args.candidate / "adapter.gd"),
                },
            }
            expected = json.dumps(record, indent=2, sort_keys=True) + "\n"
            record_path = args.received_record if receiving else args.check_record
            if record_path is not None:
                if receiving:
                    attrs = record_path.lstat()
                    if (not stat.S_ISREG(attrs.st_mode)
                            or getattr(attrs, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                        raise ValueError("expected a regular received record, not a link")
                actual = check_adapter.read_text(record_path).replace("\r\n", "\n")
                if actual != expected:
                    match_target = "references" if receiving else "files"
                    raise ValueError(f"record does not match the current candidate and pinned {match_target}")
                if receiving:
                    print("Received candidate bytes match the record and known references; original upstream files were not rechecked.")
                    print("This does not replace checking original upstream source and license bytes.")
                    print("This unsigned record does not prove authorship, derivation, safety or license compatibility,")
                    print("and does not authorize installation or distribution.")
                else:
                    print("Verified local byte-match record (not a provenance or license certification).")
            else:
                print(expected, end="")
            return 0
    except (OSError, ValueError, RecursionError) as error:
        print(f"{name} verification failed: {error}", file=sys.stderr)
        return 1
    print(f"Verified {name} {revision}: exact source and byte-identical {license_id} notice.")
    print("This checks upstream inputs only; it does not execute upstream code or test the adapter.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
