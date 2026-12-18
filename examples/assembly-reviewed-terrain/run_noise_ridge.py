# SPDX-License-Identifier: MIT
"""Verify or play the fixed terrain example in a disposable Assembly project."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory


HERE = Path(__file__).resolve().parent
ASSEMBLY = HERE.parents[1] / "experiments" / "assembly"
NAME = "reviewed_noise_ridge"


def read_creator_selection(path, defaults):
    """Read a small data-only copy of the Noise Ridge starter composition."""
    with path.open("rb") as stream:
        raw = stream.read(16_385)
    if len(raw) > 16_384:
        raise ValueError("Starter composition exceeds 16 KiB.")
    selection = json.loads(raw.decode("utf-8"))
    fixed = ("schema", "terrain", "orders", "snapshot")
    if (not isinstance(selection, dict) or set(selection) != set(defaults)
            or type(selection.get("schema")) is not int
            or any(selection[key] != defaults[key] for key in fixed)):
        raise ValueError("Keep the starter schema, terrain, orders and checkpoint provider unchanged.")
    if selection["routes"] not in ("grid_astar", "external"):
        raise ValueError("Choose the bundled A* (grid_astar) or BFS (external) route provider.")
    if selection["fog"] not in ("simple_fog", "shadow_fog", None):
        raise ValueError("Choose simple_fog, shadow_fog or null for fog.")
    return selection


def run(godot, *, play=False, selection=None):
    if selection is not None and not play:
        raise ValueError("--selection is only for interactive --play.")
    composition = json.loads((ASSEMBLY / "composition.json").read_text(encoding="utf-8"))
    composition["terrain"] = NAME
    if selection is not None:
        composition = read_creator_selection(selection, composition)
    executable = shutil.which(godot)
    if executable is None:
        raise ValueError("Pass the path to your trusted Godot 4.7.2 console executable.")
    executable = str(Path(executable).resolve())
    with TemporaryDirectory(prefix="mira-reviewed-terrain-") as folder:
        work = Path(folder)
        project = work / "assembly"
        shutil.copytree(ASSEMBLY, project, ignore=shutil.ignore_patterns(".godot", "__pycache__"))
        for filename in ("noise_ridge.gd", "verify_noise_ridge.gd"):
            shutil.copy2(HERE / filename, project / filename)
        catalog = project / "components.json"
        registry = json.loads(catalog.read_text(encoding="utf-8"))
        if NAME in registry["providers"]:
            raise ValueError("The developer example must not already be registered.")
        registry["providers"][NAME] = {"capability": "terrain.cells", "contract": 1, "script": "noise_ridge.gd"}
        catalog.write_text(json.dumps(registry), encoding="utf-8")
        draft = work / "noise-composition.json"
        draft.write_text(json.dumps(composition), encoding="utf-8")

        profile = work / "profile"
        profile.mkdir()
        env = os.environ.copy()
        for key in ("APPDATA", "LOCALAPPDATA", "HOME", "XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME"):
            env[key] = str(profile)
        if play:
            settings = project / "project.godot"
            text = settings.read_text(encoding="utf-8")
            name = 'config/name="MIRA Assembly Field"'
            if text.count(name) != 1:
                raise ValueError("Could not identify the scratch Assembly project name.")
            settings.write_text(text.replace(name, 'config/name="MIRA Noise Ridge Preview"'), encoding="utf-8")
            print("Playing Noise Ridge in an isolated draft. Close its window to clean up.", flush=True)
            # An ordinary Godot window. Existing draft mode refuses F5/F9 checkpoints.
            result = subprocess.run(
                [executable, "--path", str(project), "--", "--draft-preview", "--composition", str(draft)],
                env=env, cwd=work, check=False,
            )
            return result.returncode
        command = [executable, "--headless", "--audio-driver", "Dummy", "--path", str(project),
                   "--script", "res://verify_noise_ridge.gd", "--"]

        def phase(*args):
            result = subprocess.run(command + list(args), env=env, cwd=work, timeout=45,
                                    capture_output=True, text=True, encoding="utf-8", errors="replace")
            print(result.stdout, end="")
            if result.stderr:
                print(result.stderr, end="")
            if result.returncode != 0:
                raise ValueError(f"Godot verification phase failed: {result.returncode}")
            return result.stdout

        def snapshots():
            return {path: path.read_bytes() for path in profile.rglob("selection-v1-*.json")}

        if "MIRA_NOISE_BASELINE saved=1" not in phase("--noise-baseline"):
            raise ValueError("The unchanged terrain did not save a control checkpoint.")
        baseline = snapshots()
        if len(baseline) != 1:
            raise ValueError("Expected exactly one control checkpoint.")
        wrote = phase("--composition", str(draft))
        after = snapshots()
        if len(after) != 2 or any(after.get(path) != data for path, data in baseline.items()):
            raise ValueError("The custom terrain did not preserve an independent control checkpoint.")
        read = phase("--composition", str(draft), "--noise-read")
        identity = re.search(r"^MIRA_NOISE_WRITE fingerprint=([0-9a-f]{64}) steps=25 saved=1$", wrote, re.M)
        if (identity is None or f"MIRA_NOISE_READ fingerprint={identity[1]} restored=1" not in read
                or snapshots() != after):
            raise ValueError("The cold start did not retain terrain identity and independent checkpoints.")
    print("MIRA_NOISE_TERRAIN deterministic=1 walked=1 saved=1 cold=1 isolated=1")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--godot", default="godot")
    parser.add_argument("--play", action="store_true", help="open the actual game window without checkpoints")
    parser.add_argument("--selection", type=Path, help="local starter composition JSON; use with --play")
    args = parser.parse_args()
    try:
        return run(args.godot, play=args.play, selection=args.selection)
    except (OSError, ValueError, RecursionError, subprocess.TimeoutExpired) as error:
        parser.exit(1, f"Reviewed terrain: {error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
