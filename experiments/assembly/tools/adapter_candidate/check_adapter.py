#!/usr/bin/env python3
"""Offline shape check for a single candidate; does not parse or run GDScript."""
import argparse
import json
from pathlib import Path
import re
import sys

SIGNATURES = {
    "routes.cardinal": r"find_route\(\w+:Vector2i,\w+:Vector2i,\w+:Vector2i,\w+:Dictionary\)->Array\[Vector2i\]:",
    "vision.tiles": r"visible_tiles\(\w+:Array\[Vector2i\],\w+:Vector2i,\w+:Dictionary(?:=\{\})?\)->Dictionary:",
}
LIMIT = 64 * 1024


def distinct_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate key: {key}")
        result[key] = value
    return result


def read_text(path):
    with path.open("rb") as file:
        data = file.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise ValueError(f"{path.name} exceeds {LIMIT} bytes")
    return data.decode("utf-8")


def check(directory):
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError("candidate must be a real directory")
    entries = {entry.name: entry for entry in directory.iterdir()}
    if set(entries) != {"candidate.json", "adapter.gd"}:
        raise ValueError("candidate directory must contain only candidate.json and adapter.gd")
    for path in entries.values():
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"{path.name} must be a regular file, not a link")

    declaration = json.loads(read_text(entries["candidate.json"]), object_pairs_hook=distinct_keys)
    if not isinstance(declaration, dict) or set(declaration) != {"id", "capability", "contract", "script"}:
        raise ValueError("declaration must name exactly id, capability, contract and script")
    provider_id = declaration["id"]
    if not isinstance(provider_id, str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,47}", provider_id):
        raise ValueError("id must be 1–48 lowercase letters, digits and underscores, starting with a letter")
    capability = declaration["capability"]
    if not isinstance(capability, str) or capability not in SIGNATURES:
        raise ValueError("capability must be routes.cardinal or vision.tiles")
    if type(declaration["contract"]) is not int or declaration["contract"] != 1:
        raise ValueError("candidate must declare contract 1")
    if declaration["script"] != "adapter.gd":
        raise ValueError("script must be adapter.gd")

    source = read_text(entries["adapter.gd"])
    if not re.search(r"^extends[ \t]+RefCounted[ \t]*(?:#[^\r\n]*)?\r?$", source, re.M):
        raise ValueError("expected a top-level extends RefCounted")
    signatures = re.findall(r"^func[ \t]+(\w+\([^)]*\)\s*->[^:\n]+:)", source, re.M)
    if not any(re.fullmatch(SIGNATURES[capability], re.sub(r"\s+", "", sig))
               for sig in signatures):
        raise ValueError(f"missing the typed function declaration for {capability}")
    return provider_id, capability


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args(argv)
    try:
        provider, capability = check(args.directory)
    except (OSError, ValueError, RecursionError) as error:
        print(f"Adapter preflight rejected: {error}", file=sys.stderr)
        return 1
    print(f"Adapter shape checked: {provider} ({capability} v1); not executed or certified")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
