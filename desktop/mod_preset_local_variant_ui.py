"""Create a new preset with one explicit local version swap; never activate MODs."""
import os
from pathlib import Path, PureWindowsPath
from string import ascii_letters
from zipfile import BadZipFile
import stat

from mods import profile
from mods.library_profiles import _validated_pins, plan_library_selection
from tools.mod_creator import canonical


def _local_windows_volume(anchor):
    import ctypes

    drive_type = ctypes.WinDLL("kernel32", use_last_error=True).GetDriveTypeW
    drive_type.argtypes = (ctypes.c_wchar_p,)
    drive_type.restype = ctypes.c_uint
    return drive_type(anchor) in (2, 3, 5, 6)  # removable, fixed, optical, RAM; never remote.


def checked_local_json(value, *, existing):
    return checked_local_file(value, existing=existing, suffix=".json")


def checked_local_file(value, *, existing, suffix):
    """Reject UNC/device aliases before filesystem I/O, then avoid redirected paths."""
    raw = os.fspath(value)
    windows_path = PureWindowsPath(raw)
    win_drive = windows_path.drive
    profile.need(not raw.startswith((chr(92), "//"))
                 and (not win_drive or (len(win_drive) == 2 and win_drive[0] in ascii_letters
                                        and win_drive[1] == ":")), "请选择本机文件")
    if win_drive or os.name == "nt":
        for part in windows_path.parts[1 if windows_path.anchor else 0:]:
            profile.need(":" not in part and not PureWindowsPath(part).is_reserved(),
                         "不接受备用数据流或设备名称")
    path = Path(raw)
    matches_suffix = path.suffix.lower() == suffix if suffix == ".json" else path.name.lower().endswith(suffix)
    profile.need(path.is_absolute() and matches_suffix and ".." not in path.parts,
                 "需要本机 JSON 文件的完整路径" if suffix == ".json" else "需要本机交接 ZIP 的完整路径")
    if os.name == "nt":
        profile.need(_local_windows_volume(path.anchor), "不接受网络或不可用的驱动器")
    for directory in reversed(path.parents):
        info = directory.lstat()
        profile.need(stat.S_ISDIR(info.st_mode)
                     and not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
                     "不接受重定向的目录")
    if existing:
        info = path.lstat()
        profile.need(stat.S_ISREG(info.st_mode)
                     and not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
                     "只接受普通本机文件")
    return path


def alternate_versions(missing, records):
    """Only a different version of the same sole missing MOD is eligible."""
    if len(missing) != 1:
        return ()
    wanted = missing[0]
    return tuple(sorted(row for row in records
                        if row[0] == wanted["id"] and row[1] != wanted["version"]))


def dependency_repair_choices(pins, issue, records):
    """Offer only explicit local choices for this one wrong enabled dependency."""
    if issue is None:
        return None
    name, required = issue["id"], issue["required_version"]
    wanted = pins.get(name)
    if not wanted or not wanted["enabled"] or wanted["version"] != issue["selected_version"]:
        return None
    available = set(records)
    if any((other, pin["version"], pin["sha256"]) not in available
           for other, pin in pins.items() if other != name):
        return None
    options = tuple(sorted(record for record in records if record[:2] == (name, required)))
    if not options:
        return None
    return {"id": name, "version": wanted["version"], "sha256": wanted["sha256"]}, options


def derive_preset(library, source, missing, replacement):
    name, version, digest = replacement
    pins = _validated_pins(source)
    wanted = pins.get(name)
    profile.need(wanted is not None and {"id": name, "version": wanted["version"], "sha256": wanted["sha256"]} == missing
                 and version != wanted["version"], "原始条目或替换版本已变化")
    candidate = {"schema": 1, "pins": dict(pins)}
    candidate["pins"][name] = {"version": version, "sha256": digest, "enabled": wanted["enabled"]}
    plan_library_selection(library, candidate)
    return candidate


def save_variant(window, library, source_path, missing, options, *, required_version=None, verify_source=None):
    import tkinter as tk
    from tkinter import filedialog, messagebox, simpledialog, ttk

    try:
        source_path = checked_local_json(source_path, existing=True)
        original, original_digest = profile.read(source_path)
    except (OSError, ValueError, RecursionError):
        messagebox.showerror("无法读取原预设", "请重新打开原预设。没有更改本地记录。", parent=window)
        return None

    class Variant(simpledialog.Dialog):
        def body(self, master):
            heading = (f"依赖需要 {missing['id']} 版本 {required_version}。"
                       "请按指纹明确选择一个本地版本，再另存派生预设。"
                       if required_version is not None else
                       f"原预设要求 {missing['id']} 版本 {missing['version']}。"
                       "请选择一个本地其他版本，再另存一份新预设。")
            ttk.Label(master, text=heading + "原预设和游戏不会改变。",
                      wraplength=460, justify="left").pack(anchor="w", padx=8, pady=6)
            panel = ttk.Frame(master)
            panel.pack(fill="both", expand=True, padx=8)
            self.versions = tk.Listbox(panel, name="variant_versions", width=90, height=min(len(options), 8),
                                       exportselection=False)
            scrollbar = ttk.Scrollbar(panel, orient="vertical", command=self.versions.yview)
            self.versions.configure(yscrollcommand=scrollbar.set)
            for _, version, digest in options:
                self.versions.insert("end", f"版本 {version} · 清单 SHA-256：{digest}")
            self.versions.pack(side="left", fill="both", expand=True)
            scrollbar.pack(side="right", fill="y")
            self.notice = ttk.Label(master, name="variant_notice", wraplength=460, justify="left")
            self.notice.pack(anchor="w", padx=8, pady=6)
            return self.versions

        def buttonbox(self):
            bar = ttk.Frame(self)
            ttk.Button(bar, text="另存新预设…", command=self.ok).pack(side="left", padx=5, pady=4)
            ttk.Button(bar, text="取消", command=self.cancel).pack(side="left", padx=5, pady=4)
            bar.pack()
            self.bind("<Escape>", self.cancel)

        def validate(self):
            indices = self.versions.curselection()
            if not indices:
                self.notice.configure(text="请明确选择一个本地版本。" if required_version is not None
                                      else "请明确选择一个其他版本。")
                return False
            self.selected = options[indices[0]]
            try:
                derive_preset(library, original, missing, self.selected)
            except profile.DependencyNotSelected as error:
                self.notice.configure(text=f"所选组合缺少 {error.dependency_id} 版本 {error.version}，未保存。")
            except profile.DependencyVersionMismatch as error:
                self.notice.configure(text=f"需要 {error.dependency_id} 版本 {error.required_version}，"
                                           f"当前组合使用版本 {error.selected_version}，未保存。")
            except (OSError, ValueError, RecursionError):
                self.notice.configure(text="本地记录或依赖未通过校验，未保存。")
            else:
                return True
            return False

        def apply(self):
            self.result = self.selected

    replacement = Variant(window, title="另存本地版本预设").result
    if not replacement:
        return None
    selected = filedialog.asksaveasfilename(parent=window, title="另存新 MOD 预设（不启用）",
                                           defaultextension=".json", filetypes=[("MOD 预设 JSON", "*.json")],
                                           confirmoverwrite=False)
    if not selected:
        return None
    try:
        if verify_source is not None:
            verify_source()
        target = checked_local_json(selected, existing=False)
        profile.need(not target.parent.resolve().is_relative_to(Path(library).resolve()), "请选择库外的新本地 JSON")
        _, current_digest = profile.read(checked_local_json(source_path, existing=True))
        profile.need(current_digest == original_digest, "原预设在另存期间变化")
        profile.need(required_version is None or replacement[1] == required_version, "选中的依赖版本不符")
        candidate = derive_preset(library, original, missing, replacement)
        with target.open("xb") as stream:
            stream.write(canonical(candidate))
    except (BadZipFile, OSError, ValueError, RuntimeError):
        messagebox.showerror("没有另存预设", "原预设或本地记录已变化，或目标不是新文件。没有覆盖原预设。", parent=window)
        return None
    return target
