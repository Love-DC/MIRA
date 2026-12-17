"""Explicit local install controls for the integration-pinned test fixture."""
import os
from pathlib import Path
import platform
from queue import Empty, SimpleQueue
from threading import Thread

from platform_core.fixture_install import FixtureStore
from platform_core.fixture_status import fixture_status


def _slot_label(slot, empty):
    if slot is None:
        return empty
    status = "" if slot["verified"] else "（缺失或校验失败）"
    return f"{slot['slot']}（{slot['version']}）{status}"


def default_store() -> Path:
    if platform.system() == "Windows":
        base = os.environ.get("LOCALAPPDATA")
        home = Path(base) if base and Path(base).is_absolute() else Path.home() / "AppData" / "Local"
    else:
        home = Path.home() / ".local" / "share"
    return home / "MIRA" / "platform-check"


def add_fixture_panel(parent, fixture_dir: Path | None, *, download=None):
    from tkinter import StringVar, messagebox, ttk

    frame = ttk.LabelFrame(parent, text="Platform Check（仅测试）", padding=8)
    status = StringVar(master=frame)
    ttk.Label(frame, textvariable=status, wraplength=425, name="fixture_status").grid(
        row=4 if download is not None else 3, column=0, columnspan=2, sticky="w"
    )
    responses = SimpleQueue()
    controls = {}
    name = "platform-check.exe" if platform.system() == "Windows" else "platform-check"
    root = default_store()
    retry_uninstall = False
    busy = False

    def refresh(message=""):
        try:
            view = fixture_status(root)
            active, previous = view["current"], view["previous"]
            previous_label = _slot_label(previous, "无")
            if previous is not None and not previous["verified"]:
                previous_label = f"无；上个版本 {previous_label}"
            info = f"当前：{_slot_label(active, '未安装')}；可回退：{previous_label}"
        except (OSError, ValueError) as error:
            active = previous = None
            info = f"无法读取安装状态：{error}"
        status.set(f"{message}\n{info}" if message else info)
        for action, button in controls.items():
            active_ok = active is not None and active["verified"]
            previous_ok = previous is not None and previous["verified"]
            if action == "launch":
                enabled = active_ok
            elif action == "rollback":
                enabled = previous_ok
            elif action == "uninstall":
                enabled = active is not None or retry_uninstall
            else:
                enabled = not active_ok or action.removeprefix("download-") != active["slot"]
            button.state(["!disabled" if enabled else "disabled"])

    def poll():
        nonlocal retry_uninstall, busy
        try:
            message, retry = responses.get_nowait()
        except Empty:
            frame.after(100, poll)
            return
        if retry is not None:
            retry_uninstall = retry
        busy = False
        refresh(message)

    def click(action):
        nonlocal busy
        if busy:
            return
        if action.startswith("download-") and not messagebox.askyesno(
            "从可信源下载并安装测试版",
            f"仅安装 Platform Check 测试版本 {action[-1]}（需匹配签名目录和内置摘要）。不会启动应用。",
            parent=frame,
        ):
            return
        if action == "uninstall" and not messagebox.askyesno(
            "卸载测试应用",
            "移除已安装的 Platform Check 版本？此操作会保留测试存档，不影响 MIRA 或其他游戏。",
            default=messagebox.NO, parent=frame,
        ):
            return
        busy = True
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
                elif action.startswith("download-"):
                    download(store, action[-1])
                    message = f"已验证并安装测试版本 {action[-1]}；未启动。"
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

    buttons = []
    if fixture_dir is not None:
        buttons += [("A", "安装 / 切换 A", "install_a"), ("B", "安装 / 切换 B", "install_b")]
    if download is not None:
        buttons += [("download-A", "可信源：下载并安装 A", "download_a"),
                    ("download-B", "可信源：下载并安装 B", "download_b")]
    buttons += [
        ("launch", "启动已安装版本", "launch_installed"), ("rollback", "回退上个版本", "rollback"),
        ("uninstall", "卸载测试应用", "uninstall"),
    ]
    for i, (action, label, widget) in enumerate(buttons):
        button = ttk.Button(frame, text=label, command=lambda v=action: click(v), name=widget)
        button.grid(row=i // 2, column=i % 2, padx=(0, 8), sticky="w")
        controls[action] = button
    refresh()
    return frame
