# SPDX-License-Identifier: MIT
"""Verify or explicitly play the fixed reviewed example in disposable Assembly."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


HERE = Path(__file__).resolve().parent
ASSEMBLY = HERE.parents[1] / "experiments" / "assembly"
EXAMPLE_ID = "reviewed_relaxation"
PROVIDER = "path_reviewed_relaxation.gd"
VERIFIER = "verify_reviewed_route.gd"


def run(godot: str, *, play: bool = False) -> int:
    command = shutil.which(godot)
    if command is None:
        raise ValueError("Godot was not found; pass --godot with your trusted local Godot executable.")
    executable = str(Path(command).resolve())
    with tempfile.TemporaryDirectory(prefix="mira-reviewed-route-") as folder:
        workspace = Path(folder)
        project = workspace / "assembly"
        shutil.copytree(
            ASSEMBLY, project,
            ignore=shutil.ignore_patterns(".godot", "__pycache__"),
        )
        for name in (PROVIDER, VERIFIER):
            shutil.copy2(HERE / name, project / name)

        catalog_path = project / "components.json"
        catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
        if EXAMPLE_ID in catalog["providers"]:
            raise ValueError("The example must not already be in the Assembly registry.")
        catalog["providers"][EXAMPLE_ID] = {
            "capability": "routes.cardinal", "contract": 1, "script": PROVIDER,
        }
        catalog_path.write_text(json.dumps(catalog, indent=2), encoding="utf-8")

        draft = json.loads((project / "composition.json").read_text(encoding="utf-8"))
        draft["routes"] = EXAMPLE_ID
        selection = workspace / "reviewed-composition.json"
        selection.write_text(json.dumps(draft, indent=2), encoding="utf-8")

        profile = workspace / "profile"
        profile.mkdir()
        env = os.environ.copy()
        for name in ("APPDATA", "LOCALAPPDATA", "HOME", "XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME"):
            env[name] = str(profile)
        args = [executable, "--path", str(project)]
        if not play:
            args += ["--headless", "--audio-driver", "Dummy", "--script", f"res://{VERIFIER}"]
        args += ["--", "--draft-preview", "--composition", str(selection)]
        result = subprocess.run(args, cwd=workspace, env=env, timeout=None if play else 60, check=False)
        return result.returncode


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--godot", default="godot", help="trusted local Godot command (default: godot on PATH)")
    parser.add_argument("--play", action="store_true",
                        help="explicitly open this fixed example in a no-checkpoint Player")
    args = parser.parse_args()
    try:
        return run(args.godot, play=args.play)
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        parser.exit(2, f"Reviewed Route: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
