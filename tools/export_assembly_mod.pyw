"""Standalone, data-only Assembly MOD exporter (Windows file association: .pyw)."""
from pathlib import Path
import sys

# Running the .pyw by double-click only puts tools/ on sys.path.
if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from experiments.assembly.tools.assembly_mod_profile import export_assembly_mod
from mods import profile

ROUTES = {"原生 A*": "grid_astar", "外部 GridSearch": "external"}
FOG = {"普通迷雾": "simple_fog", "遮挡迷雾": "shadow_fog", "关闭迷雾": None}


def export_mod(destination, mod_id, version, route, fog):
    return export_assembly_mod(destination, mod_id, version, {"routes": route, "fog": fog})


def export_fields(mod_id, version, route_label, fog_label):
    mod_id = mod_id.strip()
    if not profile.identity(mod_id):
        raise ValueError("请填写有效 MOD ID（例如 studio.clear_route）；uf. 前缀为游戏保留。")
    try:
        version = int(version)
    except ValueError:
        raise ValueError("请填写 1–2147483647 之间的整数版本。") from None
    if not profile.version(version):
        raise ValueError("请填写 1–2147483647 之间的整数版本。")
    if route_label not in ROUTES or fog_label not in FOG:
        raise ValueError("请从列表选择寻路和迷雾。")
    return mod_id, version, ROUTES[route_label], FOG[fog_label]


def main():
    import tkinter as tk
    from tkinter import filedialog, ttk

    root = tk.Tk()
    root.title("Assembly · 导出数据 MOD")
    frame = ttk.Frame(root, padding=16)
    frame.grid(sticky="nsew")
    fields = [
        ("MOD ID（作者.名称）", tk.StringVar(value="studio.clear_route"), None),
        ("版本（正整数）", tk.StringVar(value="1"), None),
        ("寻路", tk.StringVar(value="外部 GridSearch"), ROUTES),
        ("迷雾", tk.StringVar(value="关闭迷雾"), FOG),
    ]
    for i, (label, value, options) in enumerate(fields):
        ttk.Label(frame, text=label).grid(row=i, column=0, sticky="w", padx=(0, 12), pady=4)
        control = (ttk.Entry(frame, textvariable=value, width=30) if options is None
                   else ttk.Combobox(frame, textvariable=value, state="readonly", values=tuple(options), width=27))
        control.grid(row=i, column=1, sticky="ew")
    status = tk.StringVar(value="只导出数据 MOD ZIP，不是作品包。不运行游戏，不联网。")

    def save():
        try:
            mod_id, version, route, fog = export_fields(*(field[1].get() for field in fields))
        except ValueError as error:
            status.set(str(error))
            return
        path = filedialog.asksaveasfilename(
            parent=root, title="导出 MOD ZIP", defaultextension=".zip",
            initialfile=f"assembly-{mod_id}-v{version}.zip",
            filetypes=[("MOD ZIP", "*.zip")], confirmoverwrite=False,
        )
        if not path:
            return
        try:
            export_mod(path, mod_id, version, route, fog)
        except FileExistsError:
            status.set("文件已存在，未覆盖。请换一个文件名。")
        except (OSError, ValueError, KeyError) as error:
            status.set(f"未导出：{error}")
        else:
            status.set(f"已导出 MOD：{Path(path).name}。包仅含数据，尚未启用或发布。")

    ttk.Button(frame, text="导出 MOD ZIP…", command=save).grid(row=4, columnspan=2, sticky="w", pady=(10, 0))
    ttk.Label(frame, textvariable=status, wraplength=380, justify="left").grid(
        row=5, columnspan=2, sticky="w", pady=(8, 0))
    root.mainloop()


if __name__ == "__main__":
    main()
