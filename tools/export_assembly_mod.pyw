"""Standalone, data-only Assembly MOD exporter (Windows file association: .pyw)."""
import json
from pathlib import Path
import sys
import tempfile

# Running the .pyw by double-click only puts tools/ on sys.path.
if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from experiments.assembly.tools import compose_demo
from tools import mod_creator

ROUTES = {"原生 A*": "grid_astar", "外部 GridSearch": "external"}
FOG = {"普通迷雾": "simple_fog", "遮挡迷雾": "shadow_fog", "关闭迷雾": None}


def export_mod(destination, mod_id, version, route, fog):
    destination = Path(destination)
    if destination.suffix.lower() != ".zip" or destination.name.lower().endswith(".mira-assembly.zip"):
        raise ValueError("请选择普通 .zip 文件名，不是 .mira-assembly.zip 作品包。")
    if route not in ROUTES.values() or fog not in FOG.values():
        raise ValueError("请从下拉列表选择 Assembly 自带的寻路和迷雾。")
    catalog = compose_demo.DEMO / "components.json"
    choices = {"routes": route, "fog": fog}
    compose_demo._check(catalog.parent, compose_demo._providers(catalog),
                        {**compose_demo.new_selection(), **choices})
    manifest = {"schema": 1, "id": mod_id, "version": version, "provider": "content",
                "default_enabled": False, "requires": {}, "assembly_selection": choices}
    with tempfile.TemporaryDirectory(prefix="mira-mod-export-") as scratch:
        source = Path(scratch) / "mod.json"
        source.write_text(json.dumps(manifest), encoding="utf-8")
        payload, descriptor = mod_creator.validate(source)
    package = mod_creator.archive(payload, descriptor)
    with destination.open("xb") as output:
        output.write(package)
    return descriptor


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
        mod_id, version, route, fog = (field[1].get() for field in fields)
        path = filedialog.asksaveasfilename(parent=root, title="导出 MOD ZIP", defaultextension=".zip",
                                            initialfile="assembly-mod.zip", filetypes=[("MOD ZIP", "*.zip")])
        if not path:
            return
        try:
            export_mod(path, mod_id.strip(), int(version), ROUTES[route], FOG[fog])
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
