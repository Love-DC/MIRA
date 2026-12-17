"""Frozen entry point for the shipped standalone Assembly Field composer."""

import argparse
from pathlib import Path
import sys
import tkinter as tk

import compose_demo

# Resolve the allowlisted PyInstaller data before the Tk module captures defaults.
if getattr(sys, "frozen", False):
    compose_demo.DEMO = Path(__file__).resolve().parent / "assembly"

import composer_ui


def run_smoke(destination):
    """Exercise packaged resources and the same save/validation path as the GUI."""
    parent = compose_demo.DEMO / "composition.json"
    before = parent.read_bytes()
    value, routes, fog = composer_ui.inspect(parent)
    if set(routes) != {"external", "grid_astar"}:
        raise RuntimeError("The shipped route options are incomplete")
    if set(fog) != {"simple_fog", "shadow_fog", composer_ui.NO_FOG}:
        raise RuntimeError("The shipped fog options are incomplete")
    error = composer_ui.save_selection(parent, destination, "external", composer_ui.NO_FOG)
    if (error or composer_ui.inspect(destination)[0] != {
        **value, "routes": "external", "fog": None,
    } or parent.read_bytes() != before):
        raise RuntimeError(error or "The packaged composition was not saved as requested")


def main(argv=None):
    parser = argparse.ArgumentParser(description="MIRA Assembly Field Composer")
    parser.add_argument("--verify-save", type=Path, metavar="NEW_JSON",
                        help="verify the installed package without opening windows")
    args = parser.parse_args(argv)
    if args.verify_save is not None:
        run_smoke(args.verify_save)
        return
    root = tk.Tk()
    composer_ui.Composer(root, preview_available=False)
    root.mainloop()


if __name__ == "__main__":
    main()
