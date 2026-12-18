"""Frozen entry point for the shipped standalone Assembly Field composer."""

import argparse
import json
from pathlib import Path
import os
import subprocess
import tempfile
import sys
import tkinter as tk

import compose_demo

# Resolve the allowlisted PyInstaller data before the Tk module captures defaults.
PACKAGE_ROOT = Path(__file__).resolve().parent if getattr(sys, "frozen", False) else None
PAIRED_ROOT = PACKAGE_ROOT if os.name == "nt" else None
if PACKAGE_ROOT is not None:
    compose_demo.DEMO = PACKAGE_ROOT / "assembly"

import composer_ui
import share_assembly


def verify_local_mod_zip(work):
    """Exercise frozen imports before opening any Windows GUI."""
    import assembly_mod_profile
    archive = work / "mod.zip"
    descriptor = assembly_mod_profile.export_assembly_mod(archive, "studio.freeze", 1, {"fog": None})
    library = work / "library"
    library.mkdir(mode=0o700)
    result = assembly_mod_profile.import_assembly_mod(archive, library)
    cached = library / (descriptor["sha256"] + ".json")
    if (result.mod_id, result.version, result.sha256) != ("studio.freeze", 1, descriptor["sha256"]) \
            or json.loads(cached.read_bytes())["assembly_selection"] != {"fog": None}:
        raise RuntimeError("Frozen Composer did not import the verified ZIP")


def run_smoke(destination, *, verify_player=False):
    """Exercise packaged resources and the same save/validation path as the GUI."""
    value, routes, fog, terrain = composer_ui.inspect_selection(compose_demo.new_selection())
    if set(routes) != {"external", "grid_astar"}:
        raise RuntimeError("The shipped route options are incomplete")
    if set(fog) != {"simple_fog", "shadow_fog", composer_ui.NO_FOG}:
        raise RuntimeError("The shipped fog options are incomplete")
    if set(terrain) != {"chunk_map", "canal_crossings"}:
        raise RuntimeError("The shipped terrain options are incomplete")
    selection = compose_demo.derive_child(value, terrain="canal_crossings", routes="external",
                                          fog="none", relay_site="lower_relay")
    names = ("Ridge Finch", "Clay Wren")
    error = composer_ui.save_new_selection(destination, selection, names=names)
    if not error and composer_ui.load_display_names(destination) != (names, False):
        raise RuntimeError("The packaged composition's scout names were not saved as requested")
    if error or composer_ui.inspect(destination)[0] != selection:
        raise RuntimeError(error or "The packaged parentless composition was not saved as requested")
    with tempfile.TemporaryDirectory(prefix="mira-composer-share-") as work:
        work = Path(work)
        package = share_assembly.pack(destination, work / ("share" + share_assembly.SUFFIX))
        imported = share_assembly.unpack(package, work / "received")
        if composer_ui.inspect(imported)[0] != selection or composer_ui.load_display_names(imported) != (names, False):
            raise RuntimeError("The work package did not preserve the composition and names")
        if verify_player:
            if PAIRED_ROOT is None:
                raise RuntimeError("A frozen Windows package is required for paired smoke")
            verify_local_mod_zip(work)
            args = composer_ui.preview_args(None, imported, selection, paired_root=PAIRED_ROOT)
            log = destination.with_name(destination.name + ".player.log")
            if log.exists() or log.is_symlink():
                raise RuntimeError("Refusing to replace an existing paired smoke log")
            smoke = [args[0], "--headless", "--log-file", str(log), *args[1:], "--smoke"]
            subprocess.run(smoke, cwd=Path(args[0]).parent, shell=False,
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, check=True, timeout=20)
            marker = "MIRA_ASSEMBLY_SMOKE provider=external fog=false route=38"
            output = log.read_text(encoding="utf-8").splitlines()
            if (marker not in output
                    or "MIRA_ASSEMBLY_RELAY_SITE id=lower_relay center=(25, 19)" not in output
                    or "MIRA_ASSEMBLY_SCOUT_NAMES count=2 visible=true" not in output):
                raise RuntimeError("The paired player did not run the imported work")
            subprocess.run([args[0], "--headless", "--log-file", str(log), "--", "--sample", "--smoke"],
                           cwd=Path(args[0]).parent, shell=False, stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True, timeout=20)
            sample_output = log.read_text(encoding="utf-8").splitlines()
            if "MIRA_ASSEMBLY_SAMPLE terrain=canal_crossings save=disabled" not in sample_output:
                raise RuntimeError("The paired player did not run the fixed, non-saving sample")
            # Keep both exact process records for the CI report.
            log.write_text("\n".join(output + sample_output) + "\n", encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description="MIRA Assembly Field Composer")
    parser.add_argument("--verify-save", type=Path, metavar="NEW_JSON",
                        help="verify the installed package without opening windows")
    parser.add_argument("--verify-player", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.verify_player and args.verify_save is None:
        parser.error("--verify-player requires --verify-save with a new JSON path")
    if args.verify_save is not None:
        run_smoke(args.verify_save, verify_player=args.verify_player)
        return
    local_library_hint = None
    if PAIRED_ROOT is not None:
        from desktop.windows_private_mod_library import find_existing_private_vault
        local_library_hint = find_existing_private_vault
    root = tk.Tk()
    composer_ui.Composer(root, preview_available=PAIRED_ROOT is not None, paired_root=PAIRED_ROOT,
                         allow_library_choice=PAIRED_ROOT is not None, local_library_hint=local_library_hint)
    root.mainloop()


if __name__ == "__main__":
    main()
