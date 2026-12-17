"""Open a data-only Assembly MOD locally and explicitly save a new configuration."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from experiments.assembly.tools import assembly_mod_profile, compose_demo
from mods.import_package import import_package


def inspect_zip(package):
    """Validate one ZIP in a disposable library; return its proposed configuration."""
    package = Path(package)
    if package.suffix.lower() != ".zip" or package.name.lower().endswith(".mira-assembly.zip"):
        raise ValueError("请选择 Assembly MOD ZIP，不是 Composer 作品包。")
    with TemporaryDirectory(prefix="mira-mod-review-") as folder:
        work = Path(folder)
        library = work / "library"
        library.mkdir(mode=0o700)
        try:
            mod = import_package(package, library)
        except (ValueError, BadZipFile) as error:
            raise ValueError(f"不是有效的 MOD ZIP（作品包请用 Composer 打开）：{error}") from error
        pins = work / "pins.json"
        pins.write_text(json.dumps({"schema": 1, "pins": {mod["id"]: {
            "version": mod["version"], "sha256": mod["sha256"], "enabled": True,
        }}}), encoding="utf-8")
        result = work / "selection.json"
        if assembly_mod_profile.apply(library, pins, compose_demo.DEMO / "composition.json", result) is None:
            raise ValueError("此包没有 Assembly 寻路或迷雾设置。")
        return mod, compose_demo._read_composition(result)


def save_choice(output, choice):
    output = Path(output)
    if output.suffix.lower() != ".json":
        raise ValueError("请选择一个新的 .json 文件。")
    compose_demo._write_selection(output, choice)


def main():
    import tkinter as tk
    from tkinter import filedialog, ttk

    root = tk.Tk()
    root.title("Assembly · 检查数据 MOD")
    frame = ttk.Frame(root, padding=16)
    frame.pack()
    current = None
    status = tk.StringVar(value="选择本地 MOD ZIP 查看改变。不会安装、运行或联网。")

    def select():
        nonlocal current
        path = filedialog.askopenfilename(parent=root, title="选择本地 MOD ZIP",
                                          filetypes=[("MOD ZIP", "*.zip")])
        if not path:
            return
        current = None
        save_button.state(["disabled"])
        try:
            mod, current = inspect_zip(path)
        except (OSError, ValueError, RecursionError, BadZipFile, NotImplementedError) as error:
            status.set(f"未通过检查：{error}")
            return
        fog = current["fog"] if current["fog"] is not None else "关闭"
        status.set(f"{mod['id']} · 版本 {mod['version']}\n新配置：寻路 {current['routes']}，迷雾 {fog}\n尚未保存或启动。")
        save_button.state(["!disabled"])

    def save():
        if current is None:
            return
        path = filedialog.asksaveasfilename(parent=root, title="保存新配置", defaultextension=".json",
                                            filetypes=[("Assembly 配置", "*.json")])
        if not path:
            return
        try:
            save_choice(path, current)
        except FileExistsError:
            status.set("文件已存在，未覆盖。请换一个文件名。")
        except (OSError, ValueError) as error:
            status.set(f"未保存：{error}")
        else:
            status.set("已保存新配置；原包未改。可在 Composer 打开该配置并自行试玩。")

    ttk.Button(frame, text="选择 MOD ZIP…", command=select).pack(anchor="w")
    save_button = ttk.Button(frame, text="另存为新配置…", command=save, state="disabled")
    save_button.pack(anchor="w", pady=6)
    ttk.Label(frame, textvariable=status, justify="left", wraplength=430).pack(anchor="w")
    root.mainloop()


if __name__ == "__main__":
    main()
