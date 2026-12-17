"""Optional local desktop operation: import preview data without enabling it."""
import os
from pathlib import Path
import stat
from zipfile import BadZipFile

from mods import profile
from mods.import_package import import_package
from tools.mod_creator import validate

LIBRARY_NAME = "frontier-hub-mod-preview"
MAX_RECORDS = 512


def _private_parent(parent: Path):
    parent = Path(parent)
    attrs = parent.lstat()
    if (not stat.S_ISDIR(attrs.st_mode)
            or getattr(attrs, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError("请指定真实的专用目录。")
    if os.name == "posix" and (attrs.st_uid != os.geteuid() or attrs.st_mode & 0o077):
        raise ValueError("专用目录必须仅当前用户可访问。")
    return parent


def read_library(parent):
    """Read only the guarded preview library. Never enable or repair records."""
    library = _private_parent(parent) / LIBRARY_NAME
    try:
        _private_parent(library)
    except FileNotFoundError:
        return [], 0, False

    records, damaged, limited = [], 0, False
    with os.scandir(library) as entries:
        for index, entry in enumerate(entries):
            if index >= MAX_RECORDS:
                limited = True
                break
            if not entry.name.endswith(".json"):
                continue
            expected = entry.name[:-5]
            try:
                if not profile.DIGEST.fullmatch(expected):
                    raise ValueError("bad local library address")
                attrs = entry.stat(follow_symlinks=False)
                if (not stat.S_ISREG(attrs.st_mode)
                        or getattr(attrs, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                    raise ValueError("not a regular record")
                path = Path(entry.path)
                _, item = validate(path)
                _, actual = profile.read(path)
                if expected != actual or expected != item["sha256"]:
                    raise ValueError("local library digest mismatch")
            except (OSError, ValueError, RecursionError):
                damaged += 1
                continue
            records.append((item["id"], item["version"]))
    return sorted(records), damaged, limited


def show_library(root, parent):
    import tkinter as tk
    from tkinter import messagebox, ttk

    try:
        records, damaged, limited = read_library(parent)
    except (OSError, ValueError) as error:
        messagebox.showerror("无法读取本地 MOD 库", str(error), parent=root)
        return
    window = tk.Toplevel(root)
    window.title("本地 MOD 库（导入预览）")
    body = ttk.Frame(window, padding=12)
    body.pack(fill="both", expand=True)
    body.columnconfigure(0, weight=1)
    body.rowconfigure(1, weight=1)
    ttk.Label(body, text="只显示已验证的导入记录，不代表已启用。").grid(row=0, columnspan=2, sticky="w")
    listing = tk.Listbox(body, width=48, height=8)
    scrollbar = ttk.Scrollbar(body, command=listing.yview)
    listing.configure(yscrollcommand=scrollbar.set)
    listing.grid(row=1, column=0, sticky="nsew", pady=6)
    scrollbar.grid(row=1, column=1, sticky="ns", pady=6)
    for mod_id, version in records:
        listing.insert("end", f"{mod_id} · 版本 {version} · 已导入")
    summary = f"已验证 {len(records)} 项；无法验证 {damaged} 项（未列入）。"
    if limited:
        summary += " 目录较大，只检查了前 512 条。"
    ttk.Label(body, text=summary, wraplength=380).grid(row=2, columnspan=2, sticky="w")
    ttk.Button(body, text="关闭", command=window.destroy).grid(row=3, sticky="e", pady=(6, 0))


def choose_and_import(root, parent):
    from tkinter import filedialog, messagebox

    selected = filedialog.askopenfilename(parent=root, title="选择仅含数据的 MOD ZIP",
                                          filetypes=[("MOD ZIP", "*.zip")])
    if not selected:
        return
    try:
        library = _private_parent(parent) / LIBRARY_NAME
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

    ttk.Button(parent_widget, text="本地 MOD 库", name="local_mod_library",
               command=lambda: show_library(root, private_parent)).pack(side="left", padx=(0, 8))
    return ttk.Button(parent_widget, text="导入 MOD", name="import_mod",
                      command=lambda: choose_and_import(root, private_parent))
