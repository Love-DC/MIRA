"""Compare the current declarations in two explicitly chosen local MOD presets."""
import os
from pathlib import Path
import stat

from mods import profile
from mods.library_profiles import _validated_pins


def _local_pins(path):
    path = Path(path)
    profile.need(path.suffix.lower() == ".json" and not (os.name == "nt" and str(path).startswith("\\\\")),
                 "请选择本机 MOD 预设 JSON")
    attrs = path.lstat()
    profile.need(stat.S_ISREG(attrs.st_mode)
                 and not getattr(attrs, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
                 "请选择普通本地预设文件")
    selection, _ = profile.read(path)
    return _validated_pins(selection)


def describe_preset_difference(current, other):
    """Return path-free reference differences, without reading any vault manifests."""
    before, after = _local_pins(current), _local_pins(other)

    def describe(pin):
        state = "加入预览" if pin["enabled"] else "停用"
        return f"版本 {pin['version']} · {state}\n清单 SHA-256：{pin['sha256']}"

    rows = []
    for name in sorted(before.keys() | after.keys()):
        left, right = before.get(name), after.get(name)
        if left == right:
            continue
        if left is None:
            rows.append(f"新增：{name}\n另一份：{describe(right)}")
        elif right is None:
            rows.append(f"移除：{name}\n当前：{describe(left)}")
        else:
            changes = []
            if left["version"] != right["version"]:
                changes.append("版本变化")
            if left["sha256"] != right["sha256"]:
                changes.append("同版本指纹不同" if left["version"] == right["version"] else "指纹变化")
            if left["enabled"] != right["enabled"]:
                changes.append("启停变化")
            rows.append(f"变更：{name}（{'、'.join(changes)}）\n"
                        f"当前：{describe(left)}\n另一份：{describe(right)}")
    return rows


def choose_preset_comparison(parent, current, show):
    from tkinter import filedialog, messagebox

    selected = filedialog.askopenfilename(parent=parent, title="选择另一份本地 MOD 预设",
                                          filetypes=[("MOD 预设 JSON", "*.json")])
    if not selected:
        return
    try:
        rows = describe_preset_difference(current, selected)
    except (OSError, ValueError, RecursionError):
        messagebox.showerror("无法比较预设", "两份预设都需要是有效的本地 JSON。未改动任何文件。", parent=parent)
        return
    show(rows or ["两份预设的精确记录和启停选项相同。"])
