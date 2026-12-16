"""独立平台桌面目录预览。此入口不安装或执行未获信任的制品。"""
import argparse
import json
from pathlib import Path

from platform_core.catalog import local_file, read_json, validate_catalog

DISPLAY = {
    "unbroken-frontier": ("Unbroken Frontier", "殖民地经营游戏。此条目不代表已有经平台认证的安装包。"),
    "platform-check": ("Platform Check", "用于验证非 Godot 应用可以接入的独立测试条目。"),
}


def load_catalog(root):
    if root is None:
        return []
    return validate_catalog(read_json(local_file(root, "catalog.json")))


def details(row):
    return DISPLAY.get(row["app_id"], (row["app_id"], "目录条目：制品尚未经平台认证。"))


def read_model(rows):
    return [{"app_id": r["app_id"], "channel": r["channel"], "title": details(r)[0],
             "installable": False, "launchable": False} for r in rows]


def make_window(rows):
    import tkinter as tk
    from tkinter import ttk

    root = tk.Tk()
    root.title("Frontier Hub · 应用库")
    root.geometry("780x440")
    root.minsize(545, 320)
    shell = ttk.Frame(root, padding=18)
    shell.pack(fill="both", expand=True)
    shell.columnconfigure(1, weight=1)
    shell.rowconfigure(1, weight=1)

    ttk.Label(shell, text="应用库", font=("TkDefaultFont", 12, "bold")).grid(row=0, column=0, sticky="w")
    listing = tk.Listbox(shell, width=27, exportselection=False, name="apps")
    listing.grid(row=1, column=0, sticky="ns", padx=(0, 18), pady=(10, 0))
    title = tk.StringVar(value="空应用库")
    body = tk.StringVar(value="平台可以独立打开。加载游戏目录后，这里将显示游戏详情。")
    ttk.Label(shell, textvariable=title, font=("TkDefaultFont", 16, "bold")).grid(row=0, column=1, sticky="w")
    ttk.Label(shell, textvariable=body, wraplength=380, justify="left").grid(row=1, column=1, sticky="nw", pady=12)
    buttons = ttk.Frame(shell)
    buttons.grid(row=2, column=1, sticky="w")
    actions = [ttk.Button(buttons, text=t, state="disabled", name=n)
               for n, t in [("install", "安装"), ("launch", "启动")]]
    for control in actions:
        control.pack(side="left", padx=(0, 10))
    ttk.Label(shell, text="离线目录预览 · 还未接入可信安装源").grid(row=3, column=0, columnspan=2, sticky="w", pady=(16, 0))

    def refresh(_=None):
        picked = listing.curselection()
        if picked:
            row = rows[picked[0]]
            name, info = details(row)
            title.set(name)
            channel = "测试渠道" if row["channel"] == "preview" else "稳定渠道"
            body.set(f"ID：{row['app_id']}\n渠道：{channel}\n\n{info}\n\n安装与启动暂不可用。")

    for row in rows:
        listing.insert("end", details(row)[0])
    listing.bind("<<ListboxSelect>>", refresh)
    if rows:
        listing.selection_set(0)
        refresh()
    return root, listing, title, actions


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path)
    parser.add_argument("--headless", action="store_true", help="输出应用库视图 JSON")
    args = parser.parse_args(argv)
    try:
        rows = load_catalog(args.catalog)
    except (OSError, ValueError, RecursionError) as error:
        parser.exit(2, f"无法读取应用目录：{error}\n")
    if args.headless:
        print(json.dumps(read_model(rows), ensure_ascii=False))
    else:
        root, *_ = make_window(rows)
        root.mainloop()


if __name__ == "__main__":
    main()
