"""Create an editable standalone author template, never a local MOD record."""
from tkinter import StringVar, Toplevel, filedialog, ttk

from desktop.mod_preset_local_variant_ui import checked_local_json
from tools.mod_creator import template_payload


KINDS = {"物品": "items", "建筑": "buildings"}


def show_mod_template(root, library, *, on_saved):
    window = Toplevel(root)
    window.title("新建 MOD 数据模板")
    window.transient(root)
    body = ttk.Frame(window, padding=12, name="mod_template")
    body.pack(fill="both", expand=True)
    body.columnconfigure(1, weight=1)
    ttk.Label(body, text="从空白模板开始。只另存可编辑 JSON，不会打包、导入或启用。游戏决定字段及其效果。",
              wraplength=330).grid(row=0, columnspan=2, sticky="w", pady=(0, 8))
    ttk.Label(body, text="内容类型").grid(row=1, column=0, sticky="w", padx=(0, 8))
    category = ttk.Combobox(body, name="kind", values=tuple(KINDS), state="readonly")
    category.grid(row=1, column=1, sticky="ew")
    category.current(0)
    ttk.Label(body, text="MOD ID").grid(row=2, column=0, sticky="w", padx=(0, 8), pady=6)
    identity = ttk.Entry(body, name="mod_id")
    identity.grid(row=2, column=1, sticky="ew")
    ttk.Label(body, text="格式：作者名.模组名（如 studio.example）", wraplength=330).grid(
        row=3, columnspan=2, sticky="w")
    problem = StringVar(master=window)
    ttk.Label(body, name="problem", textvariable=problem, wraplength=330).grid(
        row=4, columnspan=2, sticky="w", pady=(6, 0))

    def save():
        mod_id = identity.get().strip()
        try:
            payload = template_payload(mod_id, KINDS[category.get()])
        except (ValueError, KeyError) as error:
            problem.set(str(error))
            return
        problem.set("")
        selected = filedialog.asksaveasfilename(parent=window, title="另存 MOD 数据模板",
                                                initialfile=mod_id + ".json", defaultextension=".json",
                                                filetypes=[("可编辑 JSON", "*.json")], confirmoverwrite=False)
        if not selected:
            return
        try:
            destination = checked_local_json(selected, existing=False)
            if destination.is_relative_to(library.resolve()):
                raise ValueError("请选择本地 MOD 库以外的目录。")
            with destination.open("xb") as output:
                output.write(payload)
        except FileExistsError:
            problem.set("此文件已存在，未覆盖。请另选文件名。")
            return
        except (OSError, ValueError):
            problem.set("未能另存模板。请使用本地 MOD 库以外的新 JSON 文件。")
            return
        window.destroy()
        on_saved()

    ttk.Button(body, text="另存 JSON…", name="save_template", command=save).grid(row=5, column=1, sticky="e", pady=(8, 0))
    ttk.Button(body, text="取消", name="cancel_template", command=window.destroy).grid(row=5, column=0, pady=(8, 0))
    window.bind("<Escape>", lambda _event: window.destroy())
    identity.focus_set()
