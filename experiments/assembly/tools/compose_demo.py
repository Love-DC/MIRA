"""Inspect and derive local MIRA Assembly Field compositions (experiment only)."""

import argparse
import json
from pathlib import Path
import sys


DEMO = Path(__file__).resolve().parents[1]
SLOTS = {
    "terrain": "terrain.cells",
    "orders": "units.orders",
    "routes": "routes.cardinal",
    "fog": "vision.tiles",
    "snapshot": "snapshot.unit_tiles",
}
CONTRACT = 1


def _read_schema_1(path):
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict) or type(value.get("schema")) is not int or value["schema"] != 1:
        raise ValueError(f"{path}: expected an assembly schema-1 object")
    return value


def _providers(path):
    providers = _read_schema_1(path).get("providers")
    if not isinstance(providers, dict):
        raise ValueError(f"{path}: expected a providers object")
    for provider_id, info in providers.items():
        if (not provider_id or not isinstance(info, dict)
                or not isinstance(info.get("capability"), str) or not info["capability"]
                or type(info.get("contract")) is not int
                or not isinstance(info.get("script"), str)):
            raise ValueError(f"{path}: malformed provider {provider_id!r}")
    return providers


def _available(root, info):
    script = info["script"]
    if (not script.endswith(".gd") or "/" in script or "\\" in script or ":" in script):
        return False
    path = root / script
    return not path.is_symlink() and path.is_file()


def _alternatives(root, providers, capability):
    return ", ".join(sorted(
        name for name, info in providers.items()
        if info["capability"] == capability and info["contract"] == CONTRACT and _available(root, info)
    )) or "(none installed)"


def _check(root, providers, composition):
    if set(composition) != {"schema", *SLOTS}:
        raise ValueError("parent must contain schema, terrain, orders, routes, fog and snapshot only")
    for slot, capability in SLOTS.items():
        provider_id = composition[slot]
        if slot == "fog" and provider_id is None:
            continue
        suggestion = f"available {capability} providers: {_alternatives(root, providers, capability)}"
        if not isinstance(provider_id, str) or provider_id not in providers:
            raise ValueError(f"{slot}: unknown provider {provider_id!r}; {suggestion}")
        info = providers[provider_id]
        if (info["capability"], info["contract"]) != (capability, CONTRACT):
            raise ValueError(
                f"{slot}: {provider_id!r} declares {info['capability']} contract {info['contract']}; "
                f"expected {capability} contract {CONTRACT}; {suggestion}"
            )
        if not _available(root, info):
            raise ValueError(f"{slot}: {provider_id!r} has no local demo script; {suggestion}")


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Inspect local demo providers or write a new composition; never loads game code.",
    )
    parser.add_argument("--catalog", type=Path, default=DEMO / "components.json",
                        help="demo-local components.json (default: bundled catalog)")
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("list", help="show providers, compatibility and local script availability")
    derive = sub.add_parser("derive", help="write a new composition without changing its parent")
    derive.add_argument("--parent", type=Path, default=DEMO / "composition.json",
                        help="parent composition (default: bundled composition.json)")
    derive.add_argument("--terrain", help="choose an installed terrain provider ID")
    derive.add_argument("--routes", help="choose a compatible routes provider")
    derive.add_argument("--fog", help="choose a compatible vision provider, or 'none'")
    derive.add_argument("--output", type=Path, required=True, help="new file; existing paths are refused")
    args = parser.parse_args(argv)
    try:
        root = args.catalog.parent
        providers = _providers(args.catalog)
        if args.action == "list":
            for name, info in sorted(providers.items()):
                compatible = info["capability"] in SLOTS.values() and info["contract"] == CONTRACT
                status = ("incompatible" if not compatible else
                          "installed" if _available(root, info) else "missing local script")
                print(f"{name}: {info['capability']} contract {info['contract']} ({status})")
            return 0

        parent = _read_schema_1(args.parent)
        _check(root, providers, parent)
        child = dict(parent)
        if args.terrain is not None:
            child["terrain"] = args.terrain
        if args.routes is not None:
            child["routes"] = args.routes
        if args.fog is not None:
            child["fog"] = None if args.fog.casefold() == "none" else args.fog
        _check(root, providers, child)
        payload = json.dumps(child, indent=2, ensure_ascii=False) + "\n"
        with args.output.open("x", encoding="utf-8", newline="\n") as file:
            file.write(payload)
        print(f"Wrote {args.output}. The parent is unchanged; no game was launched.")
        return 0
    except FileExistsError:
        print(f"compose_demo: output already exists: {args.output}; choose a new file", file=sys.stderr)
    except (OSError, ValueError) as exc:
        print(f"compose_demo: {exc}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
