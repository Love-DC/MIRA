"""Open only the same installer’s optional frozen Assembly companion."""

import os
import stat
import subprocess
import sys
from functools import partial
from hashlib import file_digest
from pathlib import Path

ENTRY = "MIRA-Composer.exe"


def _normal(info):
    # On NT a junction can redirect without being an ordinary symlink.
    return not (stat.S_ISLNK(info.st_mode) or
                getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _verified(root, expected):
    directory = root / "creator"
    if not root.is_absolute() or root.resolve(strict=True) != root:
        raise ValueError("Noncanonical bundle root")
    if not expected or ENTRY not in expected:
        raise ValueError("No paired origin")
    if not _normal(directory.lstat()):
        raise ValueError("Redirected companion")
    seen = set()
    for current, dirs, files in os.walk(directory, followlinks=False):
        base = Path(current)
        for child in dirs:
            if not _normal((base / child).lstat()):
                raise ValueError("Redirected directory")
        for child in files:
            path = base / child
            info = path.lstat()
            if not _normal(info) or not stat.S_ISREG(info.st_mode):
                raise ValueError("Nonregular companion file")
            relative = path.relative_to(directory).as_posix()
            if relative not in expected:
                raise ValueError("Unexpected companion file")
            with path.open("rb") as stream:
                if file_digest(stream, "sha256").hexdigest() != expected[relative]:
                    raise ValueError("Changed companion file")
            seen.add(relative)
    if seen != set(expected):
        raise ValueError("Incomplete companion directory")
    return directory / ENTRY


def _open(root, expected):
    executable = _verified(root, expected)
    args = [str(executable)]
    if os.name == "nt" and getattr(sys, "frozen", False):
        import ctypes
        from ctypes import wintypes
        set_directory = ctypes.WinDLL("kernel32", use_last_error=True).SetDllDirectoryW
        set_directory.argtypes = (wintypes.LPCWSTR,)
        set_directory.restype = wintypes.BOOL
        # Do not pass the launcher’s PyInstaller runtime directory to Composer.
        if not set_directory(None):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            env = {**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}
            return subprocess.Popen(args, cwd=executable.parent, shell=False, env=env)
        finally:
            set_directory(str(root))
    return subprocess.Popen(args, cwd=executable.parent, shell=False)


def creator_action(root, expected):
    try:
        # Presence only here. Check the complete installed package at explicit click.
        if not expected or not (root / "creator" / ENTRY).is_file():
            return None
    except OSError:
        return None
    return partial(_open, root, expected)
