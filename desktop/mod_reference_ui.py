"""Locate an explicitly pasted exact reference in the already verified MOD list."""
import re
import stat

from mods import profile
from mods.library_profiles import private_library


def parse_reference(text):
    profile.need(len(text) <= 256, "请粘贴一条 MOD 版本标识：ID、版本和完整 SHA-256。")
    fields = {}
    for line in text.strip().splitlines():
        key, separator, value = line.partition("=")
        profile.need(separator and key.strip() in {"id", "version", "sha256"} and key.strip() not in fields,
                     "只接受一条包含 id、version、sha256 三个字段的版本标识。")
        fields[key.strip()] = value.strip()
    profile.need(set(fields) == {"id", "version", "sha256"}, "版本标识缺少 id、version 或 sha256。")
    name, raw_revision, digest = fields["id"], fields["version"], fields["sha256"].lower()
    profile.need(profile.identity(name) and re.fullmatch(r"[0-9]{1,10}", raw_revision)
                 and profile.DIGEST.fullmatch(digest), "ID、版本或完整 SHA-256 格式无效。")
    revision = int(raw_revision)
    profile.need(profile.version(revision), "版本必须是有效的正整数。")
    return name, revision, digest


def exact_visible_index(library, records, selected_indices, text):
    reference = parse_reference(text)
    name, revision, digest = reference
    index = next((i for i, record in enumerate(records) if record == reference), None)
    if index is None:
        if any(item[0] == name and item[1] == revision for item in records):
            raise profile.Invalid("本地有同 ID 同版本的 MOD，但指纹不同。未选择其他变体。")
        raise profile.Invalid("本地列表没有该精确版本。请先导入匹配的原 ZIP，再定位。")
    if any(records[i][0] == name and i != index for i in selected_indices):
        raise profile.Invalid("已选中同一个 MOD 的其他版本或变体。请先手动取消该选择。")
    try:
        source = private_library(library) / (digest + ".json")
        attrs = source.lstat()
        profile.need(stat.S_ISREG(attrs.st_mode)
                     and not getattr(attrs, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
                     "仅支持普通本地记录")
        manifest, actual = profile.read(source)
        profile.need(actual == digest and manifest.get("id") == name and manifest.get("version") == revision,
                     "精确记录已变化")
    except (OSError, ValueError, RecursionError):
        raise profile.Invalid("本地记录已改变或无法核验。请重新打开 MOD 库。") from None
    return index


def choose_exact_visible_index(parent, verify):
    """Accept manual entry or an explicit paste. Never read the clipboard itself."""
    import tkinter as tk
    from tkinter import simpledialog, ttk

    class Lookup(simpledialog.Dialog):
        def body(self, master):
            ttk.Label(master, text="粘贴作者提供的一条 MOD 版本标识：id、version、sha256。"
                                   "只定位并选中本地记录，不导入或启用。",
                      wraplength=390, justify="left").pack(anchor="w", padx=10, pady=6)
            self.entry = tk.Text(master, name="reference_text", height=5, width=50)
            self.entry.pack(fill="x", padx=10)
            self.error = ttk.Label(master, name="reference_error", wraplength=390)
            self.error.pack(anchor="w", padx=10, pady=6)
            return self.entry

        def buttonbox(self):
            actions = ttk.Frame(self)
            ttk.Button(actions, text="定位并选中", command=self.ok).pack(side="left", padx=6, pady=5)
            ttk.Button(actions, text="取消", command=self.cancel).pack(side="left", padx=6, pady=5)
            actions.pack()
            self.bind("<Escape>", self.cancel)

        def validate(self):
            try:
                self._index = verify(self.entry.get("1.0", "end-1c"))
            except ValueError as error:
                self.error.configure(text=str(error))
                return False
            return True

        def apply(self):
            self.result = self._index

    return Lookup(parent, title="按版本标识定位本地 MOD").result
