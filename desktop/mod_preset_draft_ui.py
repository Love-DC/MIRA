"""Configure activation flags in a new, local preset draft; never enable a game MOD."""
from mods import profile
from mods.library_profiles import plan_library_selection


def preset_from_states(records, enabled):
    profile.need(1 <= len(records) <= 32 and len(records) == len(enabled), "请选择 1–32 个本地 MOD 记录。")
    profile.need(len({row[0] for row in records}) == len(records), "同一个 MOD 只能选择一个版本或内容变体。")
    return {"schema": 1, "pins": {
        name: {"version": version, "sha256": digest, "enabled": flag}
        for (name, version, digest), flag in zip(records, enabled)
    }}


def choose_mod_preset_draft(parent, library, records, *, initial_states=None):
    import tkinter as tk
    from tkinter import simpledialog, ttk

    initial = [True] * len(records) if initial_states is None else list(initial_states)
    profile.need(all(type(state) is bool for state in initial), "初始启停状态无效")
    preset_from_states(records, initial)

    class Draft(simpledialog.Dialog):
        def body(self, master):
            self.states = initial[:]
            self.result = None
            ttk.Label(master, text="这里只设置新预设的试玩顺序，不启用游戏 MOD。停用的条目仍保留精确版本。",
                      wraplength=425, justify="left").pack(anchor="w", padx=10, pady=6)
            panel = ttk.Frame(master)
            panel.pack(fill="both", expand=True, padx=10)
            self.records = tk.Listbox(panel, name="draft_records", width=56, height=min(8, len(records)),
                                      exportselection=False)
            scrollbar = ttk.Scrollbar(panel, orient="vertical", command=self.records.yview)
            self.records.configure(yscrollcommand=scrollbar.set)
            self.records.pack(side="left", fill="both", expand=True)
            scrollbar.pack(side="right", fill="y")
            for i in range(len(records)):
                self.records.insert("end", self._label(i))
            self.records.bind("<space>", self.toggle)
            ttk.Button(master, text="切换选中条目", name="toggle_draft_record", command=self.toggle).pack(anchor="w", padx=10)
            self.notice = ttk.Label(master, name="draft_notice", wraplength=425, justify="left")
            self.notice.pack(anchor="w", padx=10, pady=6)
            return self.records

        def _label(self, index):
            name, version, digest = records[index]
            state = "加入试玩" if self.states[index] else "停用"
            return f"{state} · {name} · 版本 {version} · {digest[:12]}"

        def toggle(self, _event=None):
            choice = self.records.curselection()
            if not choice:
                self.notice.configure(text="先选中要切换的记录。")
                return "break"
            index = choice[0]
            self.states[index] = not self.states[index]
            self.records.delete(index)
            self.records.insert(index, self._label(index))
            self.records.selection_set(index)
            self.records.activate(index)
            self.notice.configure(text="")
            return "break"

        def buttonbox(self):
            actions = ttk.Frame(self)
            ttk.Button(actions, text="另存新预设…", command=self.ok).pack(side="left", padx=6, pady=5)
            ttk.Button(actions, text="取消", command=self.cancel).pack(side="left", padx=6, pady=5)
            actions.pack()
            self.bind("<Escape>", self.cancel)

        def validate(self):
            try:
                candidate = preset_from_states(records, self.states)
                plan_library_selection(library, candidate)
            except profile.DependencyNotSelected as error:
                self.notice.configure(text=f"需要 {error.dependency_id} 的版本 {error.version}。"
                                           "请手动加入该依赖，或停用需要它的条目。")
            except profile.DependencyVersionMismatch as error:
                self.notice.configure(text=f"需要 {error.dependency_id} 的版本 {error.required_version}，"
                                           f"现在选择了版本 {error.selected_version}。"
                                           "请换成所需版本，或停用需要它的条目。")
            except (OSError, ValueError, RecursionError):
                self.notice.configure(text="这些选项未通过精确清单或依赖校验；没有保存。")
            else:
                self._candidate = candidate
                return True
            return False

        def apply(self):
            self.result = self._candidate

    return Draft(parent, title="设置新预设的启停").result
