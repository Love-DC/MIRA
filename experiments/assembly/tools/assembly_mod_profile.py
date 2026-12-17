"""Experimental bridge from a verified local MOD profile to Assembly JSON."""
import argparse
from pathlib import Path
import sys

from mods import profile
from mods.library_profiles import plan_library
from . import compose_demo


def apply(library: Path, pins: Path, parent: Path, output: Path) -> str | None:
    """Produce an ordinary standalone composition, never run or mutate a game."""
    catalog = compose_demo.DEMO / "components.json"
    providers = compose_demo._providers(catalog)
    base = compose_demo._read_composition(parent)
    compose_demo._check(catalog.parent, providers, base)
    plan = plan_library(library, pins)
    selected = None
    values = {}
    for item in plan["ordered"]:
        # Re-read only by the validated content address and verify the original bytes.
        manifest, digest = profile.read(library / (item["sha256"] + ".json"))
        profile.need(digest == item["sha256"], "enabled MOD changed after planning")
        if "assembly_selection" not in manifest:
            continue
        profile.need(selected is None, "enable at most one Assembly selection MOD")
        values = manifest["assembly_selection"]
        profile.need(values and set(values) <= {"routes", "fog"},
                     "Assembly selection must contain routes and/or fog only")
        if "routes" in values:
            profile.need(isinstance(values["routes"], str), "Assembly routes must be a bundled ID")
        if "fog" in values:
            profile.need(values["fog"] is None or isinstance(values["fog"], str),
                         "Assembly fog must be a bundled ID or null")
        selected = item["id"]

    # Use the same bundled provider checks as the unmodified composition CLI.
    child = {**base, **values}
    compose_demo._check(catalog.parent, providers, child)
    compose_demo._write_selection(output, child)
    return selected


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("library", type=Path)
    parser.add_argument("pins", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--parent", type=Path, default=compose_demo.DEMO / "composition.json")
    args = parser.parse_args(argv)
    try:
        selected = apply(args.library, args.pins, args.parent, args.output)
    except (OSError, ValueError, RecursionError) as exc:
        print(f"Cannot prepare Assembly composition: {exc}", file=sys.stderr)
        return 1
    print(f"Assembly composition prepared (MOD: {selected or 'none'}); the game was not started.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
