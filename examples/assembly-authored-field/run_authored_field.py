"""Try a data-only authored ASCII terrain in an isolated Assembly Player."""

import argparse
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
from tempfile import TemporaryDirectory

EXAMPLE = Path(__file__).resolve().parent
ASSEMBLY = EXAMPLE.parents[1] / "experiments" / "assembly"
FIXTURE = EXAMPLE / "field.txt"


def check_board(payload):
    text = payload.decode("ascii").replace("\r\n", "\n")
    rows = text.removesuffix("\n").split("\n")
    if len(rows) != 24 or any(len(row) != 32 or set(row) - set(".#AB") for row in rows):
        raise ValueError("Map must have 24 rows of 32 cells with only . # A B.")
    if text.count("A") != 1 or text.count("B") != 1:
        raise ValueError("Place exactly one A and one B on the map.")
    return ("\n".join(rows) + "\n").encode("ascii")


def read_board(path):
    meta = path.lstat()
    if not stat.S_ISREG(meta.st_mode) or getattr(meta, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError("Choose a regular map text file, not a link.")
    with path.open("rb") as stream:
        data = stream.read(1025)
    if len(data) > 1024:
        raise ValueError("Map data exceeds 1 KiB.")
    return check_board(data)


def run(godot, source, *, verify=False):
    if not godot.is_absolute() or godot.as_posix().startswith("//") or not godot.is_file():
        raise ValueError("Choose a trusted local Godot executable by absolute path.")
    data = read_board(source)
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
        selected.update(terrain="authored_field", routes="grid_astar")
        draft.write_text(json.dumps(selected), encoding="utf-8")
        args = [str(godot), "--path", str(project)]
        if verify:
            shutil.copyfile(EXAMPLE / "verify_authored_field.gd", project / "verify_authored_field.gd")
            args += ["--headless", "--script", "res://verify_authored_field.gd"]
        args += ["--", "--draft-preview", "--composition", str(draft)]
        env = {**os.environ, "APPDATA": str(profile), "XDG_DATA_HOME": str(profile)}
        result = subprocess.run(args, cwd=work, env=env, check=False, timeout=30 if verify else None)
        return result.returncode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--godot", type=Path, required=True)
    parser.add_argument("map", type=Path)
    parser.add_argument("--verify", action="store_true", help="prove the included fixture without a window")
    args = parser.parse_args()
    try:
        return run(args.godot, args.map, verify=args.verify)
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
        parser.exit(1, f"Authored Field did not open: {error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
