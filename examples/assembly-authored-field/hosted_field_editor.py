"""Open the existing editor in a host-owned child window, with no source runner."""

from pathlib import Path
import sys
import tkinter as tk

from authored_board import FOGS, ROUTES, read_board
from edit_authored_field import FieldEditor
from field_work_data import FieldWorkIO
from compose_demo import _ordinary_local_path


def read_bundled_field():
    """Read the exact fixed resource that the hosted canvas opens."""
    if getattr(sys, "frozen", False):
        fixture = Path(sys._MEIPASS) / "authored-field" / "field.txt"
    else:
        fixture = Path(__file__).resolve().with_name("field.txt")

    def admit_bundle_file(path):
        if path.resolve(strict=True) != path:
            raise ValueError("The bundled map must be an ordinary file.")
        return path

    return read_board(fixture, local_path=admit_bundle_file)


def open_hosted_field_editor(parent, *, admit_local_path, play_verified_board, initial_options=None):
    """Return the editor in its own Toplevel with a one-time options snapshot."""
    if initial_options is not None:
        routes, fog = initial_options
        if routes not in ROUTES or fog not in FOGS:
            raise ValueError("The hosted editor only supports bundled route and fog options.")
    initial = read_bundled_field()
    child = tk.Toplevel(parent)
    try:
        editor = FieldEditor(child, initial_board=initial,
                             board_reader=lambda path: read_board(path, local_path=admit_local_path),
                             play_verified_board=play_verified_board,
                             work_io=FieldWorkIO(admit_local_path, admit_new_path=_admit_new_work))
        if initial_options is not None:
            editor.routes.set(routes)
            editor.fog.set(fog)
        return editor
    except (OSError, ValueError, RuntimeError, tk.TclError):
        child.destroy()
        raise


def _admit_new_work(path):
    return _ordinary_local_path(path, new_file=True)
