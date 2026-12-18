"""Explicit Windows-only removal of one verified MOD cache record."""
from contextlib import contextmanager
import ctypes
from ctypes import wintypes as W
import hashlib
import json
import os

from mods import profile
from mods.library_profiles import private_library


class _FileInfo(ctypes.Structure):
    _fields_ = [(key, kind) for key, kind in (
        ("attributes", W.DWORD), ("created", W.FILETIME), ("accessed", W.FILETIME),
        ("written", W.FILETIME), ("volume", W.DWORD), ("size_hi", W.DWORD),
        ("size_lo", W.DWORD), ("links", W.DWORD), ("index_hi", W.DWORD), ("index_lo", W.DWORD),
    )]


class _WindowsRecord:
    """Open leaf objects without following reparse points or sharing deletion."""

    def __init__(self):
        kernel = self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateFileW.argtypes = (W.LPCWSTR, W.DWORD, W.DWORD, W.LPVOID, W.DWORD, W.DWORD, W.HANDLE)
        kernel.CreateFileW.restype = W.HANDLE
        kernel.GetFileInformationByHandle.argtypes = (W.HANDLE, ctypes.POINTER(_FileInfo))
        kernel.ReadFile.argtypes = (W.HANDLE, W.LPVOID, W.DWORD, ctypes.POINTER(W.DWORD), W.LPVOID)
        kernel.SetFileInformationByHandle.argtypes = (W.HANDLE, ctypes.c_int, W.LPVOID, W.DWORD)
        kernel.CloseHandle.argtypes = (W.HANDLE,)

    @contextmanager
    def open(self, path, *, directory):
        read_attributes, read_and_delete = 0x80, 0x80010000
        share_read, share_write = 1, 2
        open_existing = 3
        open_reparse_point, backup_semantics = 0x00200000, 0x02000000
        handle = self.kernel.CreateFileW(
            str(path), read_attributes if directory else read_and_delete,
            share_read | share_write if directory else share_read,
            None, open_existing, open_reparse_point | (backup_semantics if directory else 0), None,
        )
        if handle is None or handle == ctypes.c_void_p(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            info = _FileInfo()
            if not self.kernel.GetFileInformationByHandle(handle, ctypes.byref(info)):
                raise ctypes.WinError(ctypes.get_last_error())
            profile.need(not info.attributes & 0x400 and bool(info.attributes & 0x10) == directory,
                         "须为没有链接的本地目录或普通记录")
            yield handle, (info.volume, info.index_hi, info.index_lo)
        finally:
            self.kernel.CloseHandle(handle)

    def read(self, handle):
        data = ctypes.create_string_buffer(profile.MAX + 1)
        count = W.DWORD()
        if not self.kernel.ReadFile(handle, data, len(data), ctypes.byref(count), None):
            raise ctypes.WinError(ctypes.get_last_error())
        profile.need(count.value <= profile.MAX, "MOD 记录过大")
        return data.raw[:count.value]

    def remove(self, handle):
        # FileDispositionInfo affects the vetted open object, not a re-resolved path.
        delete = ctypes.c_ubyte(1)  # FILE_DISPOSITION_INFO uses a one-byte BOOLEAN
        if not self.kernel.SetFileInformationByHandle(handle, 4, ctypes.byref(delete), ctypes.sizeof(delete)):
            raise ctypes.WinError(ctypes.get_last_error())


@contextmanager
def pinned_record_removal(library, record):
    """Yield a one-record removal operation while both vault and record are pinned."""
    if os.name != "nt":
        raise OSError("仅支持 Windows 本地 MOD 记录")
    name, version, digest = record
    profile.need(profile.identity(name) and profile.version(version)
                 and isinstance(digest, str) and profile.DIGEST.fullmatch(digest), "无效的 MOD 记录")
    library = private_library(library)
    profile.need(library.is_absolute() and not str(library).startswith("\\\\"), "须为本机 MOD 库")
    ops = _WindowsRecord()
    with ops.open(library, directory=True) as (_, original_directory):
        with ops.open(library / (digest + ".json"), directory=False) as (handle, _):
            payload = ops.read(handle)
            profile.need(hashlib.sha256(payload).hexdigest() == digest, "MOD 缓存记录已改变")
            manifest = json.loads(payload, object_pairs_hook=profile.no_duplicates, parse_constant=profile.reject_constant)
            profile.need(isinstance(manifest, dict) and manifest.get("id") == name
                         and manifest.get("version") == version and manifest.get("default_enabled") is False,
                         "MOD 缓存记录身份已改变")

            def remove():
                with ops.open(library, directory=True) as (_, current_directory):
                    profile.need(current_directory == original_directory, "当前本地库已经改变")
                    ops.remove(handle)

            yield remove


def confirm_remove_local_record(window, library, record):
    from tkinter import messagebox

    name, version, _ = record
    try:
        with pinned_record_removal(library, record) as remove:
            if not messagebox.askyesno(
                "移除本地 MOD 记录？",
                f"移除 {name} · 版本 {version} 的这份精确记录？\n"
                "引用它的预设会显示缺少此 MOD；不会改动预设、原始 ZIP 或游戏存档。",
                default=messagebox.NO, parent=window,
            ):
                return False
            remove()
    except (OSError, ValueError, RecursionError):
        messagebox.showerror("未移除本地 MOD 记录", "记录或本地库无法安全核对。请重新打开本地 MOD 库。", parent=window)
        return False
    return True
