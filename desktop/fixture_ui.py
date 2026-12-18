"""Explicit local install controls for the integration-pinned test fixture."""
import os
from pathlib import Path
import platform
from queue import Empty, SimpleQueue
from threading import Thread

from platform_core.fixture_install import FixtureBusyError, FixtureSelectionChanged, FixtureStore
from platform_core.fixture_status import fixture_status, fixture_version


def _slot_label(slot, empty):
    if slot is None:
        return empty
    status = "" if slot["verified"] else "（缺失或校验失败）"
    return f"{slot['slot']}（{slot['version']}）{status}"


_SWITCH_LABELS = {"A": "安装 / 切换 A", "B": "安装 / 切换 B",
                  "download-A": "可信源：下载并安装 A", "download-B": "可信源：下载并安装 B"}


def _can_switch(active, action):
    return active is None or not active["verified"] or action.removeprefix("download-") != active["slot"]


def _next_action(active, previous, *, bundled, online, failed_switch=None):
    def install_label(slot):
        return _SWITCH_LABELS[slot] if bundled else _SWITCH_LABELS[f"download-{slot}"] if online else None

    retry = None
    if failed_switch in _SWITCH_LABELS and _can_switch(active, failed_switch):
        source_is_available = online if failed_switch.startswith("download-") else bundled
        if source_is_available:
            retry = f"处理失败原因后，点「{_SWITCH_LABELS[failed_switch]}」手动重试。"

    def with_retry(hint):
        return f"{hint}\n{retry}" if retry else hint

    can_rollback = previous is not None and previous["verified"]
    if active is None:
        label = install_label("A")
        return retry or (f"从这里开始：点「{label}」。" if label
                         else "没有可用测试安装包。需试装时，请重新安装完整预览。")
    if not active["verified"]:
        label = install_label(active["slot"])
        if label:
            return with_retry(f"点「{label}」修复当前版本。")
        if can_rollback:
            return with_retry("点「回退上个版本」恢复可用版本。")
        return with_retry("此面板无法修复当前版本。请重新安装完整预览。")
    if failed_switch is not None:
        hint = f"可继续使用 {_slot_label(active, '未安装')}。点「启动已安装版本」打开。"
        if can_rollback:
            hint += f"也可点「回退上个版本」返回 {previous['slot']}。"
        return with_retry(hint)
    if active["slot"] == "A" and (label := install_label("B")):
        return f"想试版本切换？点「{label}」。"
    if active["slot"] == "B" and can_rollback:
        return "点「回退上个版本」返回 A。"
    return "点「启动已安装版本」打开测试应用。"


def default_store() -> Path:
    if platform.system() == "Windows":
        base = os.environ.get("LOCALAPPDATA")
        home = Path(base) if base and Path(base).is_absolute() else Path.home() / "AppData" / "Local"
    else:
        home = Path.home() / ".local" / "share"
    return home / "MIRA" / "platform-check"


def add_fixture_panel(parent, fixture_dir: Path | None, *, download=None, on_busy_changed=None):
    from tkinter import StringVar, messagebox, ttk

    frame = ttk.LabelFrame(parent, text="Platform Check（仅测试）", padding=8)
    status = StringVar(master=frame)
    ttk.Label(frame, textvariable=status, wraplength=425, name="fixture_status").grid(
        row=4 if download is not None else 3, column=0, columnspan=2, sticky="w"
    )
    responses = SimpleQueue()
    controls = {}
    windows_fixture = platform.system() == "Windows"
    name = "platform-check.exe" if windows_fixture else "platform-check"
    root = default_store()
    shown_slot = None
    shown_rollback = None
    shown_state = None
    retry_uninstall = False
    busy = False

    def refresh(message="", *, failed_switch=None, lock_busy=False):
        nonlocal shown_slot, shown_rollback, shown_state
        shown_state = None
        try:
            view = fixture_status(root)
            active, previous = view["current"], view["previous"]
            shown_state = tuple(record["slot"] if record is not None else None
                                    for record in (active, previous))
            previous_label = _slot_label(previous, "无")
            if previous is not None and not previous["verified"]:
                previous_label = f"无；上个版本 {previous_label}"
            info = f"当前：{_slot_label(active, '未安装')}；可回退：{previous_label}"
            if not lock_busy:
                info += "\n" + _next_action(active, previous, bundled=fixture_dir is not None,
                                             online=download is not None, failed_switch=failed_switch)
        except (OSError, ValueError):
            active = previous = None
            info = "无法读取测试应用安装状态。已暂停测试版本操作；请关闭并重新打开 MIRA 后核对。"
        status.set(f"{message}\n{info}" if message else info)
        active_ok = active is not None and active["verified"]
        previous_ok = previous is not None and previous["verified"]
        shown_slot = active["slot"] if active_ok else None
        shown_rollback = (active["slot"], previous["slot"]) if active is not None and previous_ok else None
        for action, button in controls.items():
            if shown_state is None:
                enabled = False
            elif action in ("launch", "open-folder"):
                enabled = active_ok
            elif action == "rollback":
                enabled = previous_ok
            elif action == "uninstall":
                enabled = active is not None or retry_uninstall
            else:
                enabled = _can_switch(active, action)
            button.state(["!disabled" if enabled else "disabled"])

    def poll():
        nonlocal retry_uninstall, busy
        try:
            message, retry, failed_switch, lock_busy = responses.get_nowait()
        except Empty:
            frame.after(100, poll)
            return
        if retry is not None:
            retry_uninstall = retry
        busy = False
        if on_busy_changed is not None:
            on_busy_changed(False)
        refresh(message, failed_switch=failed_switch, lock_busy=lock_busy)

    def click(action):
        nonlocal busy
        if busy or shown_state is None:
            return
        expected_slot = shown_slot
        if action in ("launch", "open-folder") and expected_slot is None:
            return
        expected_rollback = shown_rollback
        if action == "rollback":
            if expected_rollback is None:
                return
            current, target = expected_rollback
            if windows_fixture and not messagebox.askyesno(
                "确认回退测试版本",
                f"当前：{current}（{fixture_version(current)}）\n"
                f"回退到：{target}（{fixture_version(target)}）\n\n"
                "验证通过后才会切换；不会自动启动或删除存档。",
                default=messagebox.NO, parent=frame,
            ):
                return
            if busy or shown_rollback != expected_rollback:
                return
        if action.startswith("download-") and not messagebox.askyesno(
            "从可信源下载并安装测试版",
            f"仅安装 Platform Check 测试版本 {action[-1]}（需匹配签名目录和内置摘要）。不会启动应用。",
            parent=frame,
        ):
            return
        expected_uninstall = shown_state
        if action == "uninstall":
            if expected_uninstall[0] is None and not retry_uninstall:
                return
            current, previous = expected_uninstall

            def describe(slot):
                return f"{slot}（{fixture_version(slot)}）" if slot is not None else "无"

            if not messagebox.askyesno(
                "卸载测试应用",
                f"当前：{describe(current)}\n上个版本：{describe(previous)}\n\n"
                "移除 Platform Check 及其残留测试版本？此操作会保留测试存档，不影响 MIRA 或其他游戏。",
                default=messagebox.NO, parent=frame,
            ):
                return
            if busy or shown_state != expected_uninstall:
                return
        busy = True
        if on_busy_changed is not None:
            on_busy_changed(True)
        for button in controls.values():
            button.state(["disabled"])
        status.set("正在处理测试应用…")

        failed_switch = action if action in _SWITCH_LABELS else None
        bundled_path = fixture_dir / action / name if fixture_dir is not None and action in ("A", "B") else None

        def worker():
            try:
                store = FixtureStore(root, create=False) if action == "open-folder" else FixtureStore(root)
                if action == "open-folder":
                    store.open_install_folder(expected_slot)
                    message = "已请求打开测试应用安装文件夹；没有启动测试应用。"
                elif action == "launch":
                    message = f"测试应用已退出（状态 {store.launch(expected_slot=expected_slot)}）。"
                elif action == "rollback":
                    message = f"已回退到测试版本 {store.rollback(expected_state=expected_rollback)}。"
                elif action == "uninstall":
                    store.uninstall(expected_state=expected_uninstall)
                    message = "已卸载测试应用，保留测试存档。"
                elif action.startswith("download-"):
                    download(store, action[-1])
                    message = f"已验证并安装测试版本 {action[-1]}；未启动。"
                else:
                    store.install(action, bundled_path)
                    message = f"已安装测试版本 {action}。"
            except FixtureSelectionChanged:
                if action == "uninstall":
                    message = "未卸载：测试版本已改变。请核对下方版本后重新确认。"
                else:
                    message = "未启动：当前测试版本已改变。请核对下方版本后再次点击启动。"
                responses.put((message, None, None, False))
            except FixtureBusyError as error:
                responses.put((f"本次操作未执行：{error}", None, None, True))
            except (OSError, ValueError) as error:
                if action == "open-folder":
                    message = "无法打开测试应用安装文件夹。请检查当前版本状态。"
                elif action == "rollback":
                    message = "未执行回退。版本可能已改变，或目标未通过验证；请重新核对。"
                elif (bundled_path is not None and isinstance(error, FileNotFoundError)
                      and error.filename is not None and Path(error.filename) == bundled_path):
                    message = f"找不到内置测试版本 {action}。请从原来的可信渠道重新安装完整 MIRA 预览。"
                else:
                    message = f"操作未完成：{error}"
                responses.put((message, True if action == "uninstall" else None, failed_switch, False))
            else:
                responses.put((message, False if action == "uninstall" else None, None, False))

        try:
            Thread(target=worker, daemon=True).start()
        except RuntimeError:
            responses.put(("未能启动测试任务。", None, failed_switch, False))
        frame.after(100, poll)

    buttons = []
    if fixture_dir is not None:
        buttons += [(slot, _SWITCH_LABELS[slot], f"install_{slot.lower()}") for slot in ("A", "B")]
    if download is not None:
        buttons += [(f"download-{slot}", _SWITCH_LABELS[f"download-{slot}"], f"download_{slot.lower()}")
                    for slot in ("A", "B")]
    buttons += [
        ("launch", "启动已安装版本", "launch_installed"), ("rollback", "回退上个版本", "rollback"),
        ("uninstall", "卸载测试应用", "uninstall"),
    ]
    if windows_fixture:
        buttons.append(("open-folder", "打开安装文件夹", "open_fixture_folder"))
    for i, (action, label, widget) in enumerate(buttons):
        button = ttk.Button(frame, text=label, command=lambda v=action: click(v), name=widget)
        button.grid(row=i // 2, column=i % 2, padx=(0, 8), sticky="w")
        controls[action] = button
    refresh()
    return frame
