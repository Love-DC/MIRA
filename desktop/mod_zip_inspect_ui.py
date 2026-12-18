"""Read-only inspection of one explicitly chosen local data MOD ZIP."""
import os
from pathlib import Path
import stat
from zipfile import BadZipFile

from mods import profile
from mods.import_package import verify_package


def inspect_local_mod_zip(path):
    candidate = Path(path)
    profile.need(candidate.suffix.lower() == ".zip", "请选择 MOD ZIP 文件")
    profile.need(not (os.name == "nt" and str(candidate).startswith("\\\\")), "请选择本机文件")
    attrs = candidate.lstat()
    profile.need(stat.S_ISREG(attrs.st_mode)
                 and not getattr(attrs, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
                 "请选择普通本地 ZIP")
    descriptor = verify_package(candidate)
    rows = [
        f"{descriptor['id']} · 版本 {descriptor['version']}\n清单 SHA-256：{descriptor['sha256']}",
    ]
    required = descriptor["requires"]
    rows.append("声明依赖：" + ("、".join(f"{key} 版本 {version}" for key, version in sorted(required.items()))
                                if required else "无"))
    return rows


def choose_local_mod_zip_preview(window, show_preview):
    from tkinter import filedialog, messagebox

    selected = filedialog.askopenfilename(parent=window, title="核对单个 MOD ZIP（只读）",
                                          filetypes=[("MOD ZIP", "*.zip")])
    if not selected:
        return
    try:
        rows = inspect_local_mod_zip(selected)
    except (BadZipFile, OSError, ValueError, RuntimeError, RecursionError):
        messagebox.showerror("无法核对 MOD ZIP", "该 ZIP 或其中的清单无法验证。没有导入任何文件。", parent=window)
        return
    show_preview(rows)
