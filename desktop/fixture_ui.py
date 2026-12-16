"""Opt-in controls for the integration-pinned desktop test fixture."""
from pathlib import Path
import platform
from queue import Empty, SimpleQueue
from threading import Thread

from platform_core.preview_launch import launch


def add_fixture_panel(parent, fixture_dir: Path):
    from tkinter import StringVar, ttk

    frame = ttk.LabelFrame(parent, text="Platform Check（仅测试）", padding=8)
    status = StringVar(master=frame, value="请选择要验证并启动的版本。")
    ttk.Label(frame, textvariable=status, wraplength=365).grid(row=1, column=0, columnspan=2, sticky="w")
    responses = SimpleQueue()
    controls = []
    name = "platform-check.exe" if platform.system() == "Windows" else "platform-check"

    def poll():
        try:
            message = responses.get_nowait()
        except Empty:
            frame.after(100, poll)
            return
        status.set(message)
        for button in controls:
            button.state(["!disabled"])

    def click(slot):
        for button in controls:
            button.state(["disabled"])
        status.set(f"正在验证并运行测试版本 {slot}…")

        def worker():
            try:
                result = launch(Path(fixture_dir) / slot / name, slot)
                message = f"测试版本 {slot} 已退出（状态 {result}）。"
            except (OSError, ValueError) as error:
                message = f"未能启动测试版本 {slot}：{error}"
            responses.put(message)

        try:
            Thread(target=worker, daemon=True).start()
        except RuntimeError:
            responses.put("未能启动测试任务。")
        frame.after(100, poll)

    for column, slot in enumerate(("A", "B")):
        button = ttk.Button(frame, text=f"启动测试版 {slot}", command=lambda v=slot: click(v), name=f"launch_{slot.lower()}")
        button.grid(row=0, column=column, padx=(0, 8), sticky="w")
        controls.append(button)
    return frame
