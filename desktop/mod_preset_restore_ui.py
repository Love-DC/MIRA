"""Restore exactly one already-declared, missing local MOD record on Windows."""
from hashlib import sha256
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile

from mods import profile
from mods.import_package import MAX_ZIP, _verified_archive
from mods.library_profiles import private_library, review_library_preset
from mods.preset_handoff import _small_file


def _snapshot_path(path, suffix):
    path = Path(path)
    profile.need(path.suffix.lower() == suffix and not str(path).startswith("\\\\"),
                 "请选择本机文件")
    return path


def _verify_preset_snapshot(preset, library, missing, scratch):
    source = _small_file(_snapshot_path(preset, ".json"), profile.MAX)
    review_copy = scratch / "reviewed.json"
    review_copy.write_bytes(source)
    review = review_library_preset(library, review_copy)
    profile.need(review["missing"] == missing, "预设或本地缺项已变化")
    return sha256(source).hexdigest()


def _verify_zip_snapshot(package, missing, scratch):
    original = _small_file(_snapshot_path(package, ".zip"), MAX_ZIP)
    zip_copy = scratch / "input.zip"
    zip_copy.write_bytes(original)
    _, payload, descriptor = _verified_archive(zip_copy, scratch, require_content=None)
    pin = {key: descriptor[key] for key in ("id", "version", "sha256")}
    profile.need(pin in missing, "原始 ZIP 与任何缺失的精确记录都不匹配")
    return pin, sha256(original).hexdigest(), payload


def _directory_identity(directory):
    try:
        info = private_library(directory).lstat()
    except FileNotFoundError:
        return None
    return info.st_dev, info.st_ino


def _publish(library, data, digest, scratch):
    """Only publish a fully verified exact record; Windows rename never replaces a directory."""
    ready = scratch / "ready"
    ready.mkdir(mode=0o700)
    source = ready / (digest + ".json")
    source.write_bytes(data)
    try:
        private_library(library)
    except FileNotFoundError:
        # Only Windows has the no-replace semantics this initial directory move requires.
        ready.rename(library)
    else:
        os.link(source, library / source.name)  # No replacement of another process's record.


def restore_missing_zip(window, preset, library, missing):
    """Return the restored public reference only after explicit local approval."""
    from tkinter import filedialog, messagebox

    if os.name != "nt":
        return None
    library = Path(library)
    if library.name != "frontier-hub-mod-preview":
        return None
    selected = filedialog.askopenfilename(parent=window, title="选择缺失 MOD 的原始 ZIP",
                                          filetypes=[("MOD ZIP", "*.zip")])
    if not selected:
        return None
    try:
        parent = private_library(library.parent)
        expected_dirs = _directory_identity(parent), _directory_identity(library)
        with TemporaryDirectory(prefix="mira-mod-restore-review-") as scratch:
            scratch = Path(scratch)
            before = _verify_preset_snapshot(preset, library, missing, scratch)
            expected, archive_digest, _ = _verify_zip_snapshot(selected, missing, scratch)
    except (BadZipFile, OSError, ValueError, RecursionError, NotImplementedError):
        messagebox.showerror("无法补回缺失 MOD",
                             "ZIP 不匹配任何缺失的精确记录，或预设/本地库已变化。未导入。",
                             parent=window)
        return None

    if not messagebox.askyesno(
        "补回这一个精确 MOD？",
        f"{expected['id']} · 版本 {expected['version']}\n"
        f"清单 SHA-256：{expected['sha256']}\n"
        "只补回这条本地记录；不会改变预设、启用 MOD 或修改游戏。",
        parent=window, default=messagebox.NO,
    ):
        return None
    try:
        profile.need((_directory_identity(parent), _directory_identity(library)) == expected_dirs,
                     "本地目录在确认期间变化")
        with TemporaryDirectory(prefix=".mira-exact-mod-restore-", dir=parent) as scratch:
            scratch = Path(scratch)
            profile.need(_verify_preset_snapshot(preset, library, missing, scratch) == before,
                         "预设在确认期间变化")
            found, current_archive_digest, payload = _verify_zip_snapshot(selected, missing, scratch)
            profile.need(found == expected and current_archive_digest == archive_digest,
                         "ZIP 在确认期间变化")
            profile.need((_directory_identity(parent), _directory_identity(library)) == expected_dirs,
                         "本地目录在核验期间变化")
            _publish(library, payload, expected["sha256"], scratch)
    except (BadZipFile, OSError, ValueError, RecursionError, NotImplementedError):
        messagebox.showerror("未补回缺失 MOD", "ZIP、预设或本地库已变化。没有修改预设或启用 MOD。", parent=window)
        return None
    return expected
