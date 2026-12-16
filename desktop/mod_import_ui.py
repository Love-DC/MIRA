"""Optional local desktop operation: import preview data without enabling it."""
import os
from pathlib import Path
import stat
from zipfile import BadZipFile

from mods.import_package import import_package


def _private_parent(parent: Path):
    parent = Path(parent)
    attrs = parent.lstat()
    if (not stat.S_ISDIR(attrs.st_mode)
            or getattr(attrs, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError("请指定真实的专用目录。")
    if os.name == "posix" and (attrs.st_uid != os.geteuid() or attrs.st_mode & 0o077):
        raise ValueError("专用目录必须仅当前用户可访问。")
    return parent


def choose_and_import(root, parent):
    from tkinter import filedialog, messagebox

    selected = filedialog.askopenfilename(parent=root, title="选择仅含数据的 MOD ZIP",
                                          filetypes=[("MOD ZIP", "*.zip")])
    if not selected:
        return
    try:
        library = _private_parent(parent) / "frontier-hub-mod-preview"
        library.mkdir(mode=0o700, exist_ok=True)
        _private_parent(library)
        result = import_package(Path(selected), library)
    except (BadZipFile, OSError, ValueError, RecursionError, NotImplementedError) as error:
        messagebox.showerror("未能导入 MOD", str(error), parent=root)
        return
    messagebox.showinfo("MOD 已导入预览库",
                        f"{result['id']} · 版本 {result['version']}\n未启用，未写入游戏。", parent=root)


def add_mod_import_button(parent_widget, root, private_parent):
    """Add an opt-in button; a Windows caller must supply a user-private ACL."""
    from tkinter import ttk

    return ttk.Button(parent_widget, text="导入 MOD", name="import_mod",
                      command=lambda: choose_and_import(root, private_parent))
