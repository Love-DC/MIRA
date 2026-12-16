"""Explicit local install controls for the integration-pinned test fixture."""
import os
from pathlib import Path
import platform
from queue import Empty, SimpleQueue
from threading import Thread

from platform_core.fixture_install import FixtureStore


def default_store() -> Path:
    if platform.system() == "Windows":
        base = os.environ.get("LOCALAPPDATA")
        home = Path(base) if base and Path(base).is_absolute() else Path.home() / "AppData" / "Local"
    else:
        home = Path.home() / ".local" / "share"
    return home / "MIRA" / "platform-check"


def add_fixture_panel(parent, fixture_dir: Path):
    from tkinter import StringVar, messagebox, ttk

    frame = ttk.LabelFrame(parent, text="Platform Check（仅测试）", padding=8)
    status = StringVar(master=frame)
    ttk.Label(frame, textvariable=status, wraplength=425).grid(row=3, column=0, columnspan=2, sticky="w")
    responses = SimpleQueue()
    controls = {}
    name = "platform-check.exe" if platform.system() == "Windows" else "platform-check"
    root = default_store()
    retry_uninstall = False

    def refresh(message=""):
        try:
            active, previous = FixtureStore(root).state()
            info = f"当前：{active or '未安装'}；可回退：{previous or '无'}"
        except (OSError, ValueError) as error:
            active = previous = None
            info = f"无法读取安装状态：{error}"
        status.set(f"{message}\n{info}" if message else info)
        for action, button in controls.items():
            enabled = action != active and (action != "launch" or active is not None)
            enabled = enabled and (action != "rollback" or previous is not None)
            enabled = enabled and (action != "uninstall" or active is not None or retry_uninstall)
            button.state(["!disabled" if enabled else "disabled"])

    def poll():
        nonlocal retry_uninstall
        try:
            message, retry = responses.get_nowait()
        except Empty:
            frame.after(100, poll)
            return
        if retry is not None:
            retry_uninstall = retry
        refresh(message)

    def click(action):
        if action == "uninstall" and not messagebox.askyesno(
            "卸载测试应用",
            "移除已安装的 Platform Check 版本？此操作会保留测试存档，不影响 MIRA 或其他游戏。",
            parent=frame,
        ):
            return
        for button in controls.values():
            button.state(["disabled"])
        status.set("正在处理测试应用…")

        def worker():
            try:
                store = FixtureStore(root)
                if action == "launch":
                    message = f"测试应用已退出（状态 {store.launch()}）。"
                elif action == "rollback":
                    message = f"已回退到测试版本 {store.rollback()}。"
                elif action == "uninstall":
                    store.uninstall()
                    message = "已卸载测试应用，保留测试存档。"
                else:
                    store.install(action, fixture_dir / action / name)
                    message = f"已安装测试版本 {action}。"
            except (OSError, ValueError) as error:
                message = f"操作未完成：{error}"
                responses.put((message, True if action == "uninstall" else None))
            else:
                responses.put((message, False if action == "uninstall" else None))

        try:
            Thread(target=worker, daemon=True).start()
        except RuntimeError:
            responses.put(("未能启动测试任务。", None))
        frame.after(100, poll)

    for i, (action, label, widget) in enumerate((
        ("A", "安装 / 切换 A", "install_a"), ("B", "安装 / 切换 B", "install_b"),
        ("launch", "启动已安装版本", "launch_installed"), ("rollback", "回退上个版本", "rollback"),
        ("uninstall", "卸载测试应用", "uninstall"),
    )):
        button = ttk.Button(frame, text=label, command=lambda v=action: click(v), name=widget)
        button.grid(row=i // 2, column=i % 2, padx=(0, 8), sticky="w")
        controls[action] = button
    refresh()
    return frame
