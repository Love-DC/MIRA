"""Short offline help for recipients, without changing the open Creator work."""

import tkinter as tk
from tkinter import ttk


def open_receiving_help(owner, *, preview_configured):
    existing = owner.children.get("receiving_help")
    if existing is not None and existing.winfo_exists():
        existing.lift()
        return existing

    window = tk.Toplevel(owner, name="receiving_help")
    window.title("接收和试玩作品")
    window.transient(owner)
    frame = ttk.Frame(window, padding=16)
    frame.pack(fill="both", expand=True)
    preview_line = (
        "打开后不会自动运行。要试玩朋友的原版，点「试玩已保存组合」。"
        if preview_configured else "这里可打开和编辑作品；当前没有配套播放器，不能直接试玩。"
    )
    sections = (
        ("work", "朋友发来 .mira-assembly.zip",
         "保留原包，不用解压。点「打开组合或作品包…」，选择这个文件。" + preview_line),
        ("mod", "朋友发来普通 MOD ZIP",
         "这不是完整作品。在支持本地 MOD 库的版本中用「导入本地 MOD ZIP…」；不会自动启用。"),
        ("play", "试玩时怎么操作",
         "左键点一人或拖框选人，右键点地图移动。「试玩草稿」和内置示例不读写进度；已保存作品的试玩可用 F5 保存、F9 读取。"),
        ("remix", "想修改或接着分享",
         "改动后点「另存作品包…」生成新文件，不覆盖朋友的包。把新的 .mira-assembly.zip 发给下一位；只发送文件名或路径没有用。"),
    )
    for row, (name, title, detail) in enumerate(sections):
        ttk.Label(frame, text=title, font="TkHeadingFont").grid(
            row=2 * row, column=0, sticky="w", pady=(6 if row else 0, 2))
        ttk.Label(frame, name=name, text=detail, wraplength=420, justify="left").grid(
            row=2 * row + 1, column=0, sticky="w")
    close = ttk.Button(frame, name="close", text="关闭", command=window.destroy)
    close.grid(row=8, column=0, sticky="e", pady=(12, 0))
    window.bind("<Escape>", lambda _event: window.destroy())
    close.focus_set()
    return window
