"""Create a new preset with one explicit local version swap; never activate MODs."""
from pathlib import Path

from mods import profile
from mods.library_profiles import _validated_pins, plan_library_selection
from tools.mod_creator import canonical


def alternate_versions(missing, records):
    """Only a different version of the same sole missing MOD is eligible."""
    if len(missing) != 1:
        return ()
    wanted = missing[0]
    return tuple(sorted(row for row in records
                        if row[0] == wanted["id"] and row[1] != wanted["version"]))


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


def save_variant(window, library, source_path, missing, options):
    import tkinter as tk
    from tkinter import filedialog, messagebox, simpledialog, ttk

    source_path = Path(source_path)
    try:
        profile.need(not str(source_path).startswith("\\\\\\\\"), "请选择本机预设")
        original, original_digest = profile.read(source_path)
    except (OSError, ValueError, RecursionError):
        messagebox.showerror("无法读取原预设", "请重新打开原预设。没有更改本地记录。", parent=window)
        return None

    class Variant(simpledialog.Dialog):
        def body(self, master):
            ttk.Label(master, text=f"原预设要求 {missing['id']} 版本 {missing['version']}。"
                                  "请选择一个本地其他版本，再另存一份新预设。原预设和游戏不会改变。",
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
                self.notice.configure(text="请明确选择一个其他版本。")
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
        target = Path(selected)
        profile.need(not str(target).startswith("\\\\\\\\") and target.suffix.lower() == ".json"
                     and not target.parent.resolve().is_relative_to(Path(library).resolve()), "请选择库外的新本地 JSON")
        _, current_digest = profile.read(source_path)
        profile.need(current_digest == original_digest, "原预设在另存期间变化")
        candidate = derive_preset(library, original, missing, replacement)
        with target.open("xb") as stream:
            stream.write(canonical(candidate))
    except (OSError, ValueError, RecursionError):
        messagebox.showerror("没有另存预设", "原预设或本地记录已变化，或目标不是新文件。没有覆盖原预设。", parent=window)
        return None
    return target
