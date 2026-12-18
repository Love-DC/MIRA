"""Try a data-only authored ASCII terrain in an isolated Assembly Player."""

import argparse
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory

EXAMPLE = Path(__file__).resolve().parent
ASSEMBLY = EXAMPLE.parents[1] / "experiments" / "assembly"
FIXTURE = EXAMPLE / "field.txt"


def _fixed_board_module():
    # Creator can load this runner by its checkout path without changing sys.path.
    location = EXAMPLE / "authored_board.py"
    if location.resolve() != location or not location.is_file():
        raise ImportError("The fixed authored-board module is missing or linked.")
    spec = spec_from_file_location("_mira_fixed_authored_board", location)
    board = module_from_spec(spec)
    spec.loader.exec_module(board)
    return board


_board = _fixed_board_module()
ROUTES, FOGS = _board.ROUTES, _board.FOGS
check_board, read_local_board = _board.check_board, _board.read_board


def read_board(path):
    # Keep source entry behavior: the fixed checkout validator guards each read.
    return read_local_board(path, local_path=_composition_validator()._local_manifest)


def run(godot, source, *, verify=False, verify_share=False, expected_sha256=None, emit_text=None,
        routes="grid_astar", fog="simple_fog"):
    if routes not in ROUTES or fog not in FOGS:
        raise ValueError("Choose a bundled routing and fog provider.")
    if verify and (routes, fog) != ("grid_astar", "simple_fog"):
        raise ValueError("The fixed fixture proof requires its default providers. Use --verify-share for variants.")
    if not godot.is_absolute() or godot.as_posix().startswith("//") or not godot.is_file():
        raise ValueError("Choose a trusted local Godot executable by absolute path.")
    if (verify and verify_share) or (not verify_share and emit_text is not None) or (verify and expected_sha256 is not None):
        raise ValueError("Text export is for --verify-share; expected hash is for shared verification or normal play.")
    data = read_board(source)
    digest = sha256(data).hexdigest()
    if expected_sha256 is not None and (not re.fullmatch("[0-9a-f]{64}", expected_sha256)
                                        or expected_sha256 != digest):
        raise ValueError("Expected SHA-256 does not match the normalized authored map.")
    if verify:
        if data != read_board(FIXTURE):
            raise ValueError("Proof mode requires the supplied example map.")
        for invalid in (data.replace(b"B", b"A"), data.replace(b"#", b"X", 1), data.split(b"\n", 1)[1]):
            try:
                check_board(invalid)
            except ValueError:
                continue
            raise RuntimeError("Invalid authored data was accepted.")
        print("MIRA_AUTHORED_FIELD_INPUT rejects=3/3", flush=True)

    with TemporaryDirectory(prefix="mira-authored-field-") as temp:
        work = Path(temp)
        project = work / "project"
        profile = work / "profile"
        profile.mkdir()
        shutil.copytree(ASSEMBLY, project, ignore=shutil.ignore_patterns(".godot", "__pycache__"))
        shutil.copyfile(EXAMPLE / "authored_field.gd", project / "authored_field.gd")
        (project / "authored-field.txt").write_bytes(data)
        catalog_file = project / "components.json"
        catalog = json.loads(catalog_file.read_text(encoding="utf-8"))
        if "authored_field" in catalog["providers"]:
            raise ValueError("Provider name conflicts with the local base project.")
        catalog["providers"]["authored_field"] = {
            "capability": "terrain.cells", "contract": 1, "script": "authored_field.gd",
        }
        catalog_file.write_text(json.dumps(catalog), encoding="utf-8")
        draft = work / "authored-selection.json"
        selected = json.loads((project / "composition.json").read_text(encoding="utf-8"))
        selected.update(terrain="authored_field", routes=routes, fog=None if fog == "none" else fog)
        draft.write_text(json.dumps(selected), encoding="utf-8")
        args = [str(godot), "--path", str(project)]
        if verify or verify_share:
            script = "verify_shareable_field.gd" if verify_share else "verify_authored_field.gd"
            shutil.copyfile(EXAMPLE / script, project / script)
            args += ["--headless", "--script", f"res://{script}"]
        args += ["--", "--draft-preview", "--composition", str(draft)]
        if verify_share:
            args += ["--board-sha256", digest]
        env = {**os.environ, "APPDATA": str(profile), "XDG_DATA_HOME": str(profile)}
        result = subprocess.run(args, cwd=work, env=env, check=False, timeout=30 if verify or verify_share else None)
        if result.returncode == 0 and emit_text is not None:
            with emit_text.open("xb") as destination:
                destination.write(data)
        return result.returncode


def _composition_validator():
    # Resolve the fixed checkout-only validator, never an import supplied by the author.
    location = ASSEMBLY / "tools" / "compose_demo.py"
    spec = spec_from_file_location("_mira_authored_compose_validator", location)
    validator = module_from_spec(spec)
    spec.loader.exec_module(validator)
    return validator


def composition_route_fog(source):
    """Read a complete local composition through the existing bundled validator."""
    validator = _composition_validator()
    recipe = validator._read_composition(validator._local_manifest(source))
    catalog = validator._local_manifest(ASSEMBLY / "components.json")
    validator._check(catalog.parent, validator._providers(catalog), recipe)
    routes, fog = recipe["routes"], "none" if recipe["fog"] is None else recipe["fog"]
    if routes not in ROUTES or fog not in FOGS:
        raise ValueError("Only bundled routes and fog can be taken from a composition.")
    return routes, fog


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--godot", type=Path, required=True)
    parser.add_argument("map", type=Path)
    parser.add_argument("--routes", choices=ROUTES, help="use a bundled route provider (default: grid_astar)")
    parser.add_argument("--fog", choices=FOGS, help="use a bundled fog provider or none (default: simple_fog)")
    parser.add_argument("--route-fog-from", type=Path,
                        help="read only the bundled routing/fog choices from a complete local composition JSON")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--verify", action="store_true", help="prove the included fixture without a window")
    mode.add_argument("--verify-share", action="store_true", help="verify an authored map before handing off its text")
    parser.add_argument("--expect-sha256", help="require this lowercase SHA-256 of the normalized map before play or shared verification (does not cover route or fog choices)")
    parser.add_argument("--emit-text", type=Path, help="new text file to write only after successful verification")
    args = parser.parse_args()
    if args.route_fog_from is not None:
        if args.routes is not None or args.fog is not None:
            parser.error("--route-fog-from cannot be combined with --routes or --fog")
        if args.verify:
            parser.error("Use --verify-share for composition choices, not the fixed --verify mode")
    try:
        routes, fog = args.routes or "grid_astar", args.fog or "simple_fog"
        if args.route_fog_from is not None:
            routes, fog = composition_route_fog(args.route_fog_from)
        return run(args.godot, args.map, verify=args.verify, verify_share=args.verify_share,
                   expected_sha256=args.expect_sha256, emit_text=args.emit_text, routes=routes, fog=fog)
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
        parser.exit(1, f"Authored Field did not open: {error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
