"""Reveal the directory of the explicit share output, not any input package."""

from pathlib import Path
import os
import stat


def reveal_shared_folder(package, original_stat):
    """Open one real local Windows folder after checking the saved output still exists."""
    if os.name != "nt":
        raise OSError("requires Windows Explorer")
    from ctypes import WinDLL, c_uint, c_wchar_p

    package = Path(package)
    if not package.is_absolute() or package.as_posix().startswith("//") or ".." in package.parts:
        raise ValueError("expected a local file path")
    drive_type = WinDLL("kernel32", use_last_error=True).GetDriveTypeW
    drive_type.argtypes = (c_wchar_p,)
    drive_type.restype = c_uint
    if drive_type(package.anchor) not in (2, 3, 5, 6):
        raise ValueError("expected a local drive")
    for path in reversed(package.parents):
        attrs = path.lstat()
        if (not stat.S_ISDIR(attrs.st_mode)
                or getattr(attrs, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise ValueError("expected an ordinary local folder")
    now = package.lstat()
    if (not stat.S_ISREG(now.st_mode)
            or getattr(now, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or not os.path.samestat(now, original_stat)):
        raise ValueError("share output no longer exists at the original location")
    os.startfile(str(package.parent), "open")
