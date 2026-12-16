"""Inspect a private artifact cache without changing it or claiming installation."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path

from platform_core.version_store import VersionStore


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("store", type=Path)
    parser.add_argument("app_id")
    parser.add_argument("channel")
    args = parser.parse_args(argv)
    try:
        state = VersionStore(args.store, args.app_id, args.channel, create=False).verified_state()
    except (OSError, ValueError, RecursionError) as error:
        parser.exit(1, f"无法验证版本缓存：{error}\n")
    print(json.dumps({
        "scope": "artifact-cache-only",
        "app_id": args.app_id,
        "channel": args.channel,
        "cached_current": asdict(state["current"]) if state["current"] else None,
        "cached_previous": asdict(state["previous"]) if state["previous"] else None,
        "highest_sequence": state["highest"],
        "current_verified": state["current"] is not None,
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
