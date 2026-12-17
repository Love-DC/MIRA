"""Standalone, offline Assembly Field creator dialog; no game execution."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, ttk

import compose_demo as compose


NO_FOG = "关闭迷雾"
CATALOG = compose.DEMO / "components.json"
DEFAULT_PARENT = compose.DEMO / "composition.json"


def inspect(parent, catalog=CATALOG):
    value = compose._read_schema_1(parent)
    providers = compose._providers(catalog)
    compose._check(catalog.parent, providers, value)

    def options(slot):
        return tuple(sorted(
            name for name, info in providers.items()
            if info["capability"] == compose.SLOTS[slot]
            and info["contract"] == compose.CONTRACT
            and compose._available(catalog.parent, info)
        ))

    return value, options("routes"), (*options("fog"), NO_FOG)


def save_selection(parent, destination, routes, fog, catalog=CATALOG):
    """Use the same validator and exclusive file creation as the compose CLI."""
    error = StringIO()
    with redirect_stdout(StringIO()), redirect_stderr(error):
        code = compose.main([
            "--catalog", str(catalog), "derive", "--parent", str(parent),
            "--output", str(destination), "--routes", routes,
            "--fog", "none" if fog == NO_FOG else fog,
        ])
    return None if code == 0 else error.getvalue().strip().removeprefix("compose_demo: ")


class Composer(ttk.Frame):
    def __init__(self, master, parent=DEFAULT_PARENT):
        super().__init__(master, padding=16)
        self.grid(sticky="nsew")
        self.columnconfigure(1, weight=1)
        master.columnconfigure(0, weight=1)
        master.title("MIRA · 组装实验")
        self.parent_path = None
        self.parent_value = None
        self.parent_label = tk.StringVar()
        self.preview = tk.StringVar()
        self.status = tk.StringVar()

        ttk.Label(self, text="创建一个新的组合", font="TkHeadingFont").grid(
            row=0, columnspan=2, sticky="w")
        ttk.Label(self, text="只改变寻路和迷雾，其他组件继承父组合。").grid(
            row=1, columnspan=2, sticky="w", pady=(4, 12))
        ttk.Button(self, text="选择父组合…", command=self._open).grid(row=2, sticky="w")
        ttk.Label(self, textvariable=self.parent_label, wraplength=430).grid(
            row=2, column=1, sticky="w", padx=(10, 0))

        ttk.Label(self, text="寻路").grid(row=3, sticky="w", pady=8)
        ttk.Label(self, text="迷雾").grid(row=4, sticky="w")
        self.routes = ttk.Combobox(self, state="readonly")
        self.fog = ttk.Combobox(self, state="readonly")
        self.routes.grid(row=3, column=1, sticky="ew", padx=(10, 0))
        self.fog.grid(row=4, column=1, sticky="ew", padx=(10, 0))
        for control in (self.routes, self.fog):
            control.bind("<<ComboboxSelected>>", self._preview)
        ttk.Label(self, textvariable=self.preview, justify="left").grid(
            row=5, columnspan=2, sticky="w", pady=12)
        self.save_button = ttk.Button(self, text="另存为新组合…", command=self._save)
        self.save_button.grid(row=6, columnspan=2, sticky="e")
        ttk.Label(self, textvariable=self.status, wraplength=520, justify="left").grid(
            row=7, columnspan=2, sticky="w", pady=(8, 0))
        self.save_button.state(["disabled"])
        self._load(parent)

    def _open(self):
        path = filedialog.askopenfilename(parent=self, title="选择父组合",
                                          filetypes=[("组合 JSON", "*.json")])
        if path:
            self._load(Path(path))

    def _load(self, path):
        try:
            value, routes, fog = inspect(path)
        except (OSError, ValueError) as exc:
            self.status.set(f"未加载父组合：{exc}")
            return
        self.parent_path, self.parent_value = path, value
        self.parent_label.set(path.name)
        self.routes.configure(values=routes)
        self.fog.configure(values=fog)
        self.routes.set(value["routes"])
        self.fog.set(value["fog"] if value["fog"] is not None else NO_FOG)
        self._preview()
        self.status.set("")
        self.save_button.state(["!disabled"])

    def _preview(self, _event=None):
        value = self.parent_value
        if value is not None:
            self.preview.set(
                f"继承：地图 {value['terrain']}、指挥 {value['orders']}、快照 {value['snapshot']}\n"
                f"新组合：寻路 {self.routes.get()}、迷雾 {self.fog.get()}"
            )

    def _save(self):
        path = filedialog.asksaveasfilename(
            parent=self, title="另存新组合", initialfile="my-composition.json",
            defaultextension=".json", filetypes=[("组合 JSON", "*.json")], confirmoverwrite=False,
        )
        if not path:
            return
        try:
            if compose._read_schema_1(self.parent_path) != self.parent_value:
                self.status.set("父组合已变化。请重新选择它并确认预览后再保存。")
                return
        except (OSError, ValueError) as exc:
            self.status.set(f"父组合无法读取：{exc}")
            return
        error = save_selection(self.parent_path, Path(path), self.routes.get(), self.fog.get())
        if error:
            self.status.set(f"未保存：{error}")
        else:
            self.status.set(f"新组合已保存：{path}\n父组合未改变，未启动游戏。")


def main():
    root = tk.Tk()
    Composer(root)
    root.mainloop()


if __name__ == "__main__":
    main()
