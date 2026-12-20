"""独立平台桌面目录预览。此入口不安装或执行未获信任的制品。"""
import argparse
from contextlib import contextmanager
from queue import Empty, SimpleQueue
from threading import Thread
from tempfile import TemporaryDirectory
import json
from pathlib import Path

from platform_core.catalog import local_file, read_json, validate_catalog

DISPLAY = {
    "unbroken-frontier": ("Unbroken Frontier", "殖民地经营游戏。MIRA 目前只展示此游戏的信息。"),
    "platform-check": ("Platform Check", "用于验证非 Godot 应用可以接入的独立测试条目。"),
}


def load_catalog(root):
    if root is None:
        return []
    return validate_catalog(read_json(local_file(root, "catalog.json")))


@contextmanager
def trusted_updater(feed, root, cache):
    """Use the same exclusive TUF cache lock for catalog and release reads."""
    from platform_core.https_transport import build_https_updater, tuf_cache_lock
    if root.is_symlink() or not root.is_file():
        raise ValueError("需要单独提供的受信任根文件。")
    with root.open("rb") as stream:
        bootstrap = stream.read(512 * 1024 + 1)
    cache = cache.absolute()
    with tuf_cache_lock(cache):
        yield build_https_updater(base_url=feed, bootstrap=bootstrap, cache_dir=cache)


def load_trusted_catalog(feed, root, cache):
    from platform_core.signed_release import read_signed_catalog

    with trusted_updater(feed, root, cache) as updater:
        return read_signed_catalog(updater)


def download_fixture_into_store(store, slot, *, feed, root, cache):
    """Stage in a disposable directory before changing the active install."""
    from zipfile import BadZipFile
    from tuf.api.exceptions import DownloadError, RepositoryError
    from platform_core.fixture_download import stage_fixture

    # Recheck the small activation record before opening a source. A window
    # may have displayed a valid record before another instance changed it.
    store.state()
    try:
        with TemporaryDirectory(prefix="mira-fixture-download-") as work:
            with trusted_updater(feed, root, cache) as updater:
                path = stage_fixture(updater, slot, Path(work))
            store.install(slot, path)
    except (BadZipFile, DownloadError, RepositoryError, RuntimeError) as error:
        raise ValueError("无法下载或验证所选测试版本；没有切换已安装版本。") from error


def details(row):
    return DISPLAY.get(row["app_id"], (row["app_id"], "目录条目：制品尚未经平台认证。"))


def read_model(rows):
    return [{"app_id": r["app_id"], "channel": r["channel"], "title": details(r)[0],
             "installable": False, "launchable": False} for r in rows]


def installation_hint(row, *, trusted=False, test_panel=False, bundled_unavailable=False):
    if row["app_id"] == "platform-check" and row["channel"] == "preview":
        if bundled_unavailable:
            return ("内置测试制品缺失或校验失败，已禁用新安装。请重新获取 MIRA Windows 预览安装包。"
                    "仍可在下方面板管理已安装的测试版。")
        if test_panel:
            return "请使用下方「Platform Check（仅测试）」面板。安装不会自动启动。"
    if row["app_id"] == "unbroken-frontier":
        return ("目前没有通过 MIRA 提供的发行安装包，不可安装或启动。"
                "\n已独立安装的游戏可在 MIRA 外启动，更新请走游戏的官方渠道。")
    if trusted:
        return ("目录来源已验证，但不代表此应用的安装包已获批准。MIRA 目前不可安装或启动此应用。"
                "\n安装或更新请走发布者的官方渠道。")
    return ("仅展示：此目录条目在 MIRA 中目前不可安装或启动。目录不会检查发行包是否可下载。"
            "\n安装或更新请走发布者的官方渠道。")


def _format_disk_space(free_bytes):
    for factor, label in ((1024 ** 3, "GiB"), (1024 ** 2, "MiB"), (1024, "KiB")):
        if free_bytes >= factor:
            return f"{free_bytes / factor:.1f} {label}"
    return f"{free_bytes} B"


def make_window(rows, *, trusted=False, mod_import_root=None, platform_check_dir=None,
                fixture_download=None, bundled_unavailable=False, open_creator=None,
                local_windows_test_launch=None, prepare_private_mod_parent=None, build_revision=None,
                prefer_bundled_preview_fixture=False, platform_update_check=None):
    import tkinter as tk
    from tkinter import ttk
    from desktop.steam_shortcuts import add_steam_shortcuts_button, is_windows

    windows_library = is_windows()
    known_revision = (type(build_revision) is str and len(build_revision) == 40
                      and all(ch in "0123456789abcdef" for ch in build_revision))
    build_label = build_revision[:12] if known_revision else "未标注"
    root = tk.Tk()
    root.title("MIRA · 应用库")
    root.geometry("780x520" if open_creator is not None else "780x440")
    root.minsize(545, 400)
    if open_creator is not None:
        def open_local_creator():
            try:
                open_creator()
            except (OSError, ValueError):
                from tkinter import messagebox
                messagebox.showerror("无法打开组装实验", "安装中的创作组件缺失或已改变。请重装带创作工具的预览。", parent=root)

        preview = ttk.LabelFrame(root, text="先试玩", padding=(12, 7), name="preview_destination")
        preview.pack(fill="x", padx=18, pady=(14, 0))
        preview.columnconfigure(0, weight=1)
        ttk.Label(preview, text="双闸水道", font=("TkDefaultFont", 14, "bold")).grid(row=0, column=0, sticky="w")
        ttk.Label(preview, text="打开创作器后，可先试玩示例，不需要保存作品。", wraplength=300,
                  justify="left").grid(row=1, column=0, sticky="w", padx=(0, 10))
        ttk.Button(preview, text="打开创作器", command=open_local_creator, name="open_creator").grid(
            row=0, column=1, rowspan=2, sticky="e")
    shell = ttk.Frame(root, padding=18)
    shell.pack(fill="both", expand=True)
    shell.columnconfigure(1, weight=1)
    shell.rowconfigure(1, weight=1)

    if windows_library and len(rows) >= 8:
        catalog_header = ttk.Frame(shell, name="catalog_header")
        catalog_header.grid(row=0, column=0, sticky="ew")
        ttk.Label(catalog_header, text="应用库", font=("TkDefaultFont", 12, "bold")).pack(side="left")
    else:
        catalog_header = None
        ttk.Label(shell, text="应用库", font=("TkDefaultFont", 12, "bold")).grid(row=0, column=0, sticky="w")
    listing = tk.Listbox(shell, width=20, height=4, exportselection=False, name="apps")
    catalog_scroll = ttk.Scrollbar(shell, orient="vertical", command=listing.yview, name="catalog_scroll")
    listing.configure(yscrollcommand=catalog_scroll.set)
    listing.grid(row=1, column=0, sticky="ns", padx=(0, catalog_scroll.winfo_reqwidth() + 9), pady=(10, 0))
    catalog_scroll.grid(row=1, column=0, sticky="nse", padx=(0, 8), pady=(10, 0))
    title = tk.StringVar(value="空应用库")
    title_label = ttk.Label(shell, textvariable=title, font=("TkDefaultFont", 16, "bold"))
    title_label.grid(row=0, column=1, sticky="w")
    detail = ttk.Frame(shell)
    detail.grid(row=1, column=1, sticky="nsew", pady=(8, 4))
    detail.columnconfigure(0, weight=1)
    detail.rowconfigure(0, weight=1)
    body = tk.Text(detail, name="description", height=5, width=16, wrap="char", takefocus=True,
                   font="TkDefaultFont", borderwidth=0, padx=6, pady=4)
    scroll = ttk.Scrollbar(detail, orient="vertical", command=body.yview)
    body.configure(yscrollcommand=scroll.set)
    body.grid(row=0, column=0, sticky="nsew")
    scroll.grid(row=0, column=1, sticky="ns")

    clipboard_notice = tk.StringVar(value="")
    support_snapshot = None
    identity_actions = ttk.Frame(detail)
    identity_actions.grid(row=1, column=0, columnspan=2, sticky="w", pady=(4, 0))

    def copy_text(value):
        try:
            root.clipboard_clear()
            root.clipboard_append(value)
        except tk.TclError:
            clipboard_notice.set("无法复制。")
        else:
            clipboard_notice.set("已复制。")

    def copy_app_id():
        picked = listing.curselection()
        if picked and not help_open:
            copy_text(rows[picked[0]]["app_id"])

    def copy_app_status():
        picked = listing.curselection()
        if not picked or help_open or support_snapshot is None:
            return
        row = rows[picked[0]]
        if support_snapshot[0] == (row["app_id"], row["channel"]):
            copy_text(support_snapshot[1])

    copy_id_button = ttk.Button(identity_actions, text="复制应用 ID", command=copy_app_id,
                                state="disabled", name="copy_app_id")
    copy_id_button.pack(side="left")
    folder_button = None

    def open_selected_install_folder():
        picked = listing.curselection()
        if help_open or pending_operation is not None or not picked:
            return
        host = local_windows_test_launch
        row = {k: rows[picked[0]][k] for k in ("app_id", "channel")}

        def open_folder():
            host.open_install_folder(row)
            return None, "已请求打开安装目录。"

        do_test_operation(row, open_folder,
                          progress="正在核验安装目录。",
                          failed="无法打开安装目录：当前安装版本未获批准、正在变更或未通过校验。")

    if local_windows_test_launch is not None:
        folder_button = ttk.Button(identity_actions, text="打开安装目录", command=open_selected_install_folder,
                                   state="disabled", name="open_approved_install_folder")
        folder_button.pack(side="left", padx=(6, 0))
    support_button = None
    if windows_library:
        support_button = ttk.Button(identity_actions, text="复制状态", command=copy_app_status,
                                    state="disabled", name="copy_app_status")
        support_button.pack(side="left", padx=(6, 0))
    ttk.Label(identity_actions, textvariable=clipboard_notice).pack(side="left", padx=(6, 0))

    def show_detail(message):
        body.configure(state="normal")
        body.delete("1.0", "end")
        body.insert("1.0", message)
        body.configure(state="disabled")
        body.yview_moveto(0.0)

    def move_detail_focus(_event, backward=False):
        target = body.tk_focusPrev() if backward else body.tk_focusNext()
        target.focus_set()
        return "break"

    body.bind("<Tab>", move_detail_focus)
    body.bind("<Shift-Tab>", lambda event: move_detail_focus(event, backward=True))
    empty_detail = ("已验证的签名目录没有应用。" if trusted else "当前本地目录没有应用。")
    if not trusted:
        empty_detail += "\nWindows 用户可从开始菜单打开「MIRA Preview」，查看随预览版提供的应用目录。"
    if windows_library:
        empty_detail += "\n如果你已有 Steam 游戏，可以用左下方的「Steam 快捷方式」手动添加入口。"
    show_detail(empty_detail)
    preview_toolbar = None
    if prepare_private_mod_parent is not None and mod_import_root is None:
        preview_toolbar = ttk.Frame(shell, name="preview_toolbar")
        preview_toolbar.grid(row=2, column=0, sticky="w")

        def open_installed_mod_library():
            from tkinter import messagebox
            from desktop.mod_import_ui import show_library

            if not messagebox.askokcancel(
                "打开本地 MOD 库？",
                "如尚未建立，MIRA 会在当前 Windows 账户的本地应用数据中创建一个专用目录。\n"
                "只管理本地数据 MOD，不会启用 MOD、启动游戏或上传文件。",
                parent=root, default=messagebox.CANCEL,
            ):
                return
            try:
                parent = prepare_private_mod_parent()
            except (OSError, ValueError):
                messagebox.showerror(
                    "无法打开本地 MOD 库",
                    "无法安全创建或验证当前账户的专用目录。现有文件未被迁移，访问权限未被放宽。",
                    parent=root,
                )
                return
            show_library(root, parent)

        ttk.Button(shell, text="本地 MOD 库…", name="open_installed_mod_library",
                   command=open_installed_mod_library).grid(
                       in_=preview_toolbar, row=0, column=0, sticky="w", padx=(0, 8))
    buttons = ttk.Frame(shell)
    buttons.grid(row=2, column=1, sticky="w")
    actions = [ttk.Button(buttons, text=t, state="disabled", name=n)
               for n, t in [("install", "安装"), ("launch", "启动")]]
    compact_lifecycle = (local_windows_test_launch is not None
                         and open_creator is None and mod_import_root is None)

    def place_lifecycle(control, row, column):
        if compact_lifecycle:
            control.grid(row=row, column=column, sticky="ew",
                         padx=(0, 8) if column == 0 else 0, pady=(4, 0) if row else 0)
        else:
            control.pack(side="left", padx=(0, 10) if row == 0 else 0)

    for column, control in enumerate(actions):
        place_lifecycle(control, 0, column)
    if mod_import_root is not None:
        from desktop.mod_import_ui import add_mod_import_button
        add_mod_import_button(buttons, root, mod_import_root).pack(side="left")
    storage_button = None
    offer_info_button = None
    verify_install_button = None
    rollback_button = None
    uninstall_button = None
    rollback_shown = None
    install_shown = None
    uninstall_shown = None
    pending_operation = None
    operation_notices = {}
    operation_update_results = {}
    # Support copies only these result codes; display notices and exceptions
    # never flow into the clipboard.
    update_support_lines = {
        "updated": "本次更新：已切换到获批版本，未启动。",
        "previous_verified": "本次更新：未确认完成；原版本已重新通过校验。",
        "previous_unconfirmed": "本次更新：未确认完成；未确认原版本仍可用。",
    }
    operation_responses = SimpleQueue() if local_windows_test_launch is not None else None
    if local_windows_test_launch is not None:
        storage_button = ttk.Button(detail, text="查看安装盘空间", state="disabled", name="approved_install_space")
        storage_button.grid(row=2, column=0, sticky="w", pady=(4, 0))
        storage_button.grid_remove()
        offer_info_button = ttk.Button(detail, text="查看候选版本", state="disabled", name="approved_offer_info")
        offer_info_button.grid(row=3, column=0, sticky="w", pady=(4, 0))
        offer_info_button.grid_remove()
        verify_install_button = ttk.Button(detail, text="校验已安装文件", state="disabled",
                                           name="verify_approved_installed_files")
        verify_install_button.grid(row=2, column=0, sticky="e", pady=(4, 0))
        verify_install_button.grid_remove()
        rollback_button = ttk.Button(buttons, text="回退已批准版本", state="disabled",
                                     name="rollback_approved_test")
        place_lifecycle(rollback_button, 1, 0)
        uninstall_button = ttk.Button(buttons, text="卸载测试版", state="disabled", name="uninstall_approved_test")
        place_lifecycle(uninstall_button, 1, 1)
    help_open = False
    lookup = None
    platform_check_button = None
    platform_check_running = False
    platform_check_status = (
        "未配置经独立批准的 MIRA 候选版本。没有联网。" if platform_update_check is None
        else "可手动核对经独立批准的 MIRA 候选版本。没有联网。"
    )
    platform_check_responses = SimpleQueue()

    def show_preview_detail():
        info = (
            (f"构建基准：{build_label}（仅用于核对，不代表是否为最新版本）。\n\n" if windows_library else "")
        )
        if platform_check_button is not None:
            info += f"MIRA 本身（不是应用更新）：{platform_check_status}\n\n"
        show_detail(
            info
            + "不安装任何游戏也可以使用 MIRA。\n\n"
            "Unbroken Frontier 目前只展示信息，不能通过 MIRA 安装。\n"
            "要体验安装和切换版本，请在应用库选择「Platform Check」，"
            "并使用该条目下方的测试面板（如有）。\n\n"
            "如果应用库为空，Windows 用户可从开始菜单打开「MIRA Preview」，"
            "查看预览版自带的应用目录。可用 Alt+F4 关闭窗口。"
            + ("\n应用库按 Enter 查看所选条目，再按 Esc 返回列表。" if windows_library else "")
        )

    def poll_platform_candidate():
        nonlocal platform_check_running, platform_check_status
        try:
            platform_check_status = platform_check_responses.get_nowait()
        except Empty:
            root.after(100, poll_platform_candidate)
            return
        platform_check_running = False
        if help_open:
            platform_check_button.state(["!disabled"])
            show_preview_detail()

    def check_platform_candidate():
        nonlocal platform_check_running, platform_check_status
        if not help_open or platform_update_check is None or platform_check_running:
            return
        from tuf.api.exceptions import DownloadError, RepositoryError

        from platform_core.https_transport import ReleaseSourceUnavailable
        from platform_core.signed_release import SignedReleaseInfo

        platform_check_running = True
        platform_check_button.state(["disabled"])
        platform_check_status = "正在核对签名目录和批准的版本；不下载或运行安装器。"
        show_preview_detail()

        def worker():
            try:
                info = platform_update_check()
                if not isinstance(info, SignedReleaseInfo):
                    raise ValueError("expected approved metadata receipt")
            except ReleaseSourceUnavailable:
                status = "已批准的 MIRA 源暂时无法连接。请手动重试；未下载安装包。"
            except (DownloadError, RepositoryError, ValueError):
                status = "无法确认签名清单与独立批准的候选一致；未下载安装包。"
            except (OSError, RuntimeError):
                status = "当前无法读取 MIRA 的可信检查配置；未下载安装包。"
            else:
                status = (f"已核对候选：{info.version}（发行序号 {info.sequence}）。"
                          f"签名清单大小：{info.download_size} 字节。未下载、安装或运行安装器。")
            platform_check_responses.put(status)

        try:
            Thread(target=worker, daemon=True).start()
        except RuntimeError:
            platform_check_running = False
            platform_check_status = "未能开始检查；未下载安装包。"
            platform_check_button.state(["!disabled"])
            show_preview_detail()
            return
        root.after(100, poll_platform_candidate)

    if windows_library and open_creator is None:
        platform_check_button = ttk.Button(detail, name="check_mira_candidate", text="检查 MIRA 候选版本",
                                          command=check_platform_candidate)
        platform_check_button.grid(row=3, column=0, sticky="w", pady=(4, 0))
        platform_check_button.grid_remove()

    def toggle_preview_help():
        nonlocal help_open
        if help_open:
            refresh()
            return
        if lookup is not None and lookup.winfo_manager() == "grid":
            close_lookup()
        help_open = True
        help_button.configure(text="返回")
        if storage_button is not None:
            storage_button.state(["disabled"])
            storage_button.grid_remove()
        if offer_info_button is not None:
            offer_info_button.state(["disabled"])
            offer_info_button.grid_remove()
        if verify_install_button is not None:
            verify_install_button.state(["disabled"])
            verify_install_button.grid_remove()
        title.set("预览说明")
        if windows_library:
            root.title(f"MIRA · 预览说明 · 构建 {build_label}")
        copy_id_button.state(["disabled"])
        if support_button is not None:
            support_button.state(["disabled"])
        if folder_button is not None:
            folder_button.state(["disabled"])
        clipboard_notice.set("")
        if platform_check_button is not None:
            platform_check_button.state(
                ["disabled"] if platform_update_check is None or platform_check_running else ["!disabled"]
            )
            platform_check_button.grid()
        show_preview_detail()
        body.focus_set()

    def keyboard_preview_help(_event):
        if not help_open:
            toggle_preview_help()
        return "break"

    if windows_library:
        root.bind("<F1>", keyboard_preview_help)
    help_button = ttk.Button(shell, text="预览说明", command=toggle_preview_help, name="preview_help")
    if preview_toolbar is None:
        help_button.grid(row=2, column=0, sticky="w")
    else:
        help_button.grid(in_=preview_toolbar, row=0, column=1, sticky="w")
    ttk.Label(shell, text=("签名目录已验证 · 仅测试面板允许安装已知制品" if trusted else
                           "离线目录预览 · 还未接入可信安装源")).grid(row=3, column=0, columnspan=2, sticky="w", pady=(16, 0))

    test_panel = platform_check_dir is not None or fixture_download is not None
    fixture_panel = None
    fixture_busy = False

    def mark_fixture_busy(active):
        nonlocal fixture_busy
        fixture_busy = active

    fixture_index = next((i for i, row in enumerate(rows)
                          if (row["app_id"], row["channel"]) == ("platform-check", "preview")), None)
    if test_panel or bundled_unavailable:
        from desktop.fixture_ui import add_fixture_panel
        fixture_panel = add_fixture_panel(shell, platform_check_dir, download=fixture_download,
                                          on_busy_changed=mark_fixture_busy)
        fixture_panel.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(10, 0))

    if windows_library:
        add_steam_shortcuts_button(shell, root).grid(row=5, column=0, sticky="w", pady=(6, 0))

    fixture_shortcut = None
    if windows_library and open_creator is None and test_panel and not bundled_unavailable and fixture_index is not None:
        def show_fixture_entry():
            listing.selection_clear(0, "end")
            listing.selection_set(fixture_index)
            listing.activate(fixture_index)
            listing.see(fixture_index)
            refresh()
            listing.focus_set()

        fixture_shortcut = ttk.Button(shell, name="show_fixture_entry", text="查看 Platform Check 测试应用",
                                      command=show_fixture_entry)
        fixture_shortcut.grid(row=5, column=1, sticky="w", pady=(6, 0))
        fixture_shortcut.grid_remove()

    def poll_test_operation():
        nonlocal pending_operation, local_windows_test_launch
        progress_changed = False
        while True:
            try:
                target, updated, notice, complete, update_result = operation_responses.get_nowait()
            except Empty:
                if progress_changed:
                    refresh(preserve_help=True)
                root.after(100, poll_test_operation)
                return
            if pending_operation is None or pending_operation[0] != target:
                continue
            if not complete:
                pending_operation = (target, notice)
                progress_changed = True
                continue
            pending_operation = None
            operation_notices[target] = notice
            if update_result in update_support_lines:
                operation_update_results[target] = update_result
            if updated is not None:
                local_windows_test_launch = updated
            refresh(preserve_help=True)
            return

    def do_test_operation(row, operation, *, progress, failed, failed_update_check=None,
                          failed_source_unavailable=None):
        nonlocal pending_operation
        from zipfile import BadZipFile
        from tuf.api.exceptions import DownloadError, RepositoryError

        from platform_core.https_transport import ReleaseSourceUnavailable

        failures = (BadZipFile, DownloadError, OSError, RepositoryError, RuntimeError, ValueError)
        target = row["app_id"], row["channel"]
        pending_operation = (target, progress)
        operation_notices.pop(target, None)
        operation_update_results.pop(target, None)

        def worker():
            try:
                updated, result = operation()
            except failures as error:
                notice = (failed_source_unavailable if failed_source_unavailable is not None
                          and isinstance(error, ReleaseSourceUnavailable) else failed)
                update_result = None
                if failed_update_check is not None:
                    try:
                        confirmed = failed_update_check()
                    except failures:
                        update_result = "previous_unconfirmed"
                        notice += "\n未确认原版本仍可用；请先校验已安装文件。"
                    else:
                        update_result = "previous_verified"
                        notice += f"\n原版本 {confirmed} 已重新通过校验，可继续手动启动。"
                operation_responses.put((target, None, notice, True, update_result))
            else:
                update_result = "updated" if failed_update_check is not None else None
                operation_responses.put((target, updated, result, True, update_result))

        refresh()
        try:
            Thread(target=worker, daemon=True).start()
        except RuntimeError:
            pending_operation = None
            operation_notices[target] = "未能开始此次测试操作。"
            refresh()
            return
        root.after(100, poll_test_operation)

    def install_selected_test():
        picked = listing.curselection()
        if pending_operation is not None or install_shown is None or not picked:
            return
        from asyncio import run
        host, offer = local_windows_test_launch, install_shown
        row = {k: rows[picked[0]][k] for k in ("app_id", "channel")}

        previous_current = offer.expected_state[0]
        updating = previous_current is not None
        if updating:
            progress = f"正在验证并更新到获批发行序号 {offer.sequence}。正在核验发行源与获取制品。"
            failed = (f"未确认更新到发行序号 {offer.sequence}。请查看当前版本；"
                      "若「更新已批准版本」仍可用，可手动重试。未自动重试或启动。")
            success = f"已更新到获批发行序号 {offer.sequence}，未启动。"
        else:
            progress = "正在核验发行源与获取已批准的安装制品。"
            failed = "此次安装未确认完成，请查看当前版本。未自动启动。"
            success = "已安装批准版本，未启动。"

        def report_local_verification():
            target = row["app_id"], row["channel"]
            operation_responses.put((
                target, None, "制品已下载。正在核验安装文件和发布者，尚未完成安装。", False, None,
            ))

        def install():
            return run(host.install(row, offer, on_local_verification=report_local_verification)), success

        def check_original():
            # The configured host still identifies the pre-update approval.
            # Read its files and publisher again; never execute the old app.
            return host.verify_installation(row, expected_current=previous_current)

        do_test_operation(row, install, progress=progress, failed=failed,
                          failed_update_check=check_original if updating else None,
                          failed_source_unavailable=("已获批准的发行源暂时无法连接。请检查网络后手动重试。"
                                                     "本次未确认完成，不会自动重试或启动。"))

    def check_selected_install_space():
        picked = listing.curselection()
        if help_open or pending_operation is not None or install_shown is None or not picked:
            return
        host, offer = local_windows_test_launch, install_shown
        row = {k: rows[picked[0]][k] for k in ("app_id", "channel")}

        def free_space():
            free = _format_disk_space(host.install_free_bytes(row, offer))
            return None, f"安装盘剩余：{free}。这是当前可用空间，不是下载大小或安装所需空间。"

        do_test_operation(row, free_space,
                          progress="正在查询安装盘可用空间。",
                          failed="无法读取安装盘可用空间。未开始下载或安装。")

    def inspect_selected_install_offer():
        picked = listing.curselection()
        if help_open or pending_operation is not None or install_shown is None or not picked:
            return
        host, offer = local_windows_test_launch, install_shown
        row = {k: rows[picked[0]][k] for k in ("app_id", "channel")}

        def inspect_offer():
            signed = host.install_offer_info(row, offer)
            size = _format_disk_space(signed.download_size)
            return None, (f"候选版本：{signed.version}（发行序号 {signed.sequence}）。"
                          f"签名清单下载大小：{size}，不是安装所需空间。未下载或安装制品。")

        do_test_operation(row, inspect_offer,
                          progress="正在验证候选版本清单；不会下载制品。",
                          failed="无法核实当前获批的候选版本信息。未下载或安装制品。",
                          failed_source_unavailable=("已获批准的发行源暂时无法连接。请检查网络后重新查看候选版本。"
                                                     "未下载或安装制品。"))

    def check_selected_installation():
        picked = listing.curselection()
        if help_open or pending_operation is not None or not picked or local_windows_test_launch is None:
            return
        host = local_windows_test_launch
        row = {k: rows[picked[0]][k] for k in ("app_id", "channel")}
        if not host.available(row):
            return

        def verify():
            version = host.verify_installation(row)
            return None, f"已安装版本 {version} 校验通过。没有启动应用。"

        do_test_operation(row, verify,
                          progress="正在校验已安装文件；不会启动应用。",
                          failed="已安装文件未通过校验。未启动或修复，请核对当前版本或可用更新。")

    def uninstall_selected_test():
        picked = listing.curselection()
        if pending_operation is not None or uninstall_shown is None or not picked:
            return
        from tkinter import messagebox
        host, shown = local_windows_test_launch, uninstall_shown
        row = {k: rows[picked[0]][k] for k in ("app_id", "channel")}
        versions = tuple(record for record in shown[:2] if record is not None)
        labels = "、".join(f"{record.version}（序号 {record.sequence}）" for record in versions)
        if not messagebox.askyesno(
            "卸载已批准的测试版本",
            f"只卸载 {details(row)[0]} 的已批准版本：{labels}。\n\n"
            "保留 MIRA、存档、MOD 和已下载缓存。不移除其他应用。",
            default=messagebox.NO, parent=root,
        ) or listing.curselection() != picked or pending_operation is not None:
            return

        def uninstall():
            result = host.uninstall(row, shown)
            if result.remaining:
                leftovers = "、".join(f"{record.version}（序号 {record.sequence}）"
                                     for record in versions if record.sha256 in result.remaining)
                return None, f"已取消安装状态；这些版本仍有文件未清理：{leftovers}。未继续清理。"
            return None, "已卸载测试版本；MIRA、存档、MOD 和缓存已保留。"

        do_test_operation(row, uninstall,
                          progress="正在核对并卸载已批准的测试版本。",
                          failed="此次卸载未确认完成，请查看当前版本。未自动重试。")

    def launch_selected_test():
        picked = listing.curselection()
        if local_windows_test_launch is None or not picked:
            return
        try:
            local_windows_test_launch.start(rows[picked[0]])
        except (OSError, RuntimeError, ValueError):
            from tkinter import messagebox
            messagebox.showerror("无法启动测试版",
                                 "当前安装版本未获批准、正在变更或未通过校验。未启动。", parent=root)
            refresh()

    def rollback_selected_test():
        picked = listing.curselection()
        if pending_operation is not None or rollback_shown is None or not picked:
            return
        from asyncio import run
        host, shown = local_windows_test_launch, rollback_shown
        row = {k: rows[picked[0]][k] for k in ("app_id", "channel")}
        current, target = shown
        from tkinter import messagebox
        channel = "测试渠道" if row["channel"] == "preview" else "稳定渠道"
        if not messagebox.askyesno(
            "确认回退版本",
            f"{details(row)[0]}（{channel}）\n"
            f"当前版本：{current.version}（发行序号 {current.sequence}）\n"
            f"回退目标：{target.version}（发行序号 {target.sequence}）\n\n"
            "通过验证后才会切换版本，不会自动启动应用。",
            parent=root, default="no",
        ) or listing.curselection() != picked or pending_operation is not None:
            return

        def rollback():
            return run(host.rollback(row, shown)), f"已回退到获批版本，未启动。当前版本：{target.version}。"

        do_test_operation(row, rollback,
                          progress=f"正在验证并回退到获批版本 {target.version}。",
                          failed="此次回退未确认完成：版本可能已变更、正在使用或未通过校验。未自动启动。")

    def refresh(_=None, *, preserve_help=False):
        nonlocal help_open, rollback_shown, install_shown, uninstall_shown, support_snapshot
        if not preserve_help or not help_open:
            if windows_library and help_open:
                root.title("MIRA · 应用库")
            help_open = False
            help_button.configure(text="预览说明")
            if platform_check_button is not None:
                platform_check_button.grid_remove()
        picked = listing.curselection()
        if local_windows_test_launch is not None:
            selected = rows[picked[0]] if picked else None
            identity = (selected["app_id"], selected["channel"]) if selected else None
            globally_busy = pending_operation is not None
            busy_here = globally_busy and pending_operation[0] == identity
            install_shown = local_windows_test_launch.install_candidate(selected) if selected and not globally_busy else None
            show_space = install_shown is not None and not help_open
            for button, command in ((storage_button, check_selected_install_space),
                                    (offer_info_button, inspect_selected_install_offer)):
                button.configure(command=command, state="normal" if show_space else "disabled")
                if show_space:
                    button.grid()
                elif not busy_here or help_open:
                    button.grid_remove()
            update_shown = install_shown is not None and install_shown.expected_state[0] is not None
            install_label = ("更新已批准版本" if update_shown else
                             "安装已批准版本" if install_shown is not None else "安装")
            actions[0].configure(text=install_label, command=install_selected_test,
                                 state="normal" if install_shown is not None else "disabled")
            enabled = bool(selected) and not busy_here and local_windows_test_launch.available(selected)
            actions[1].configure(text="启动已批准测试版" if enabled else "启动",
                                 command=launch_selected_test, state="normal" if enabled else "disabled")
            show_verify = enabled and not globally_busy and not help_open
            folder_button.state(["!disabled"] if show_verify else ["disabled"])
            verify_install_button.configure(command=check_selected_installation,
                                           state="normal" if show_verify else "disabled")
            if show_verify:
                verify_install_button.grid()
            elif not busy_here or help_open:
                verify_install_button.grid_remove()
            rollback_shown = local_windows_test_launch.rollback_candidate(selected) if selected and not globally_busy else None
            rollback_button.configure(command=rollback_selected_test,
                                      state="normal" if rollback_shown is not None else "disabled")
            uninstall_shown = local_windows_test_launch.uninstall_candidate(selected) if selected and not globally_busy else None
            uninstall_button.configure(command=uninstall_selected_test,
                                       state="normal" if uninstall_shown is not None else "disabled")
        if preserve_help and help_open:
            return
        copy_id_button.state(["!disabled"] if picked else ["disabled"])
        support_snapshot = None
        if support_button is not None:
            support_button.state(["!disabled"] if picked else ["disabled"])
        clipboard_notice.set("")
        if fixture_shortcut is not None:
            if picked and picked[0] != fixture_index:
                fixture_shortcut.grid()
            else:
                fixture_shortcut.grid_remove()
        if picked:
            row = rows[picked[0]]
            if fixture_panel is not None and fixture_index is not None:
                if picked[0] == fixture_index:
                    fixture_panel.grid()
                else:
                    fixture_panel.grid_remove()
            name, info = details(row)
            title.set(name)
            channel = "测试渠道" if row["channel"] == "preview" else "稳定渠道"
            hint = installation_hint(row, trusted=trusted, test_panel=test_panel,
                                     bundled_unavailable=bundled_unavailable)
            if local_windows_test_launch is not None and enabled:
                hint = "当前安装版本已配置为本地启动测试。点击时会重新校验；不会自动启动。"
                if rollback_shown is not None:
                    current, previous = rollback_shown
                    hint += f"\n当前：{current.version}；上个获批：{previous.version}。回退不会自动启动。"
            if local_windows_test_launch is not None:
                if install_shown is not None:
                    if update_shown:
                        current = install_shown.expected_state[0]
                        hint = (f"当前：{current.version}（发行序号 {current.sequence}）。"
                                f"发行序号 {install_shown.sequence} 已获本地批准，可更新。"
                                "点击更新才会核验并下载，不会自动启动。")
                        if rollback_shown is not None:
                            hint += f"\n上个获批：{rollback_shown[1].version}。回退不会自动启动。"
                    else:
                        hint = f"发行序号 {install_shown.sequence} 已获本地批准。点击安装才会核验并下载，不会自动启动。"
                    if enabled:
                        hint += "\n当前安装版本仍可单独启动。"
                elif enabled and not globally_busy:
                    if rollback_shown is None:
                        if uninstall_shown is not None:
                            current = uninstall_shown[0]
                            hint += f"\n当前：{current.version}（发行序号 {current.sequence}）。"
                        else:
                            hint += f"\n当前发行序号：{local_windows_test_launch.sequence}。"
                    hint += "\n当前没有可用的获批更新。"
                if busy_here:
                    hint = pending_operation[1] + "你可以继续浏览其他条目。"
                elif globally_busy:
                    hint += "\n另一个版本操作正在进行，完成后可继续。"
                if identity in operation_notices:
                    hint = f"{operation_notices[identity]}\n{hint}"
            if support_button is not None:
                status = ("通过内置测试面板管理" if test_panel and (row["app_id"], row["channel"]) ==
                          ("platform-check", "preview") else "仅展示，未开放安装或启动")
                current = None
                if local_windows_test_launch is not None:
                    if globally_busy:
                        status = "版本操作进行中"
                    elif install_shown is not None:
                        current = install_shown.expected_state[0]
                        action = "可更新到" if update_shown else "可安装"
                        status = f"{action}获批发行序号 {install_shown.sequence}"
                    elif enabled:
                        status = "可启动；当前无可用获批更新"
                        current = uninstall_shown[0] if uninstall_shown is not None else None
                summary = [f"应用：{name}", f"应用 ID：{row['app_id']}", f"渠道：{channel}"]
                if current is not None:
                    summary.append(f"当前版本：{current.version}（发行序号 {current.sequence}）")
                summary.append(f"状态：{status}")
                key = (row["app_id"], row["channel"])
                update_result = operation_update_results.get(key)
                if update_result is not None:
                    summary.append(update_support_lines[update_result])
                support_snapshot = (key, "\n".join(summary))
            show_detail(f"ID：{row['app_id']}\n渠道：{channel}\n\n{info}\n\n{hint}")
        else:
            title.set("空应用库")
            show_detail(empty_detail)

    if local_windows_test_launch is not None or fixture_panel is not None:
        def close_window():
            if fixture_busy or pending_operation is not None:
                from tkinter import messagebox
                notice = ("请先关闭正在运行的 Platform Check 测试窗口，或等待操作完成后再关闭 MIRA。"
                          if fixture_busy else "请等当前版本操作完成后，再关闭 MIRA。")
                messagebox.showinfo("版本操作仍在进行", notice, parent=root)
                return
            root.destroy()

        root.protocol("WM_DELETE_WINDOW", close_window)

    # Measure the requested controls and five detail lines with the current
    # Tk font scaling before selecting any title from an external catalog.
    root.update_idletasks()
    minimum = root if open_creator is not None else shell
    root.minsize(max(545, minimum.winfo_reqwidth()), max(400, minimum.winfo_reqheight()))

    from collections import Counter
    display_titles = [details(row)[0] for row in rows]
    title_counts = Counter(display_titles)
    for row, label in zip(rows, display_titles):
        if title_counts[label] > 1:
            channel_hint = "测试" if row["channel"] == "preview" else "稳定"
            label = f"{label}（{channel_hint}）"
        listing.insert("end", label)
    if catalog_header is not None:
        lookup = ttk.Frame(shell, name="inline_lookup")
        lookup.columnconfigure(0, weight=1)
        search_row = ttk.Frame(lookup)
        search_row.grid(row=0, column=0, sticky="ew")
        search_row.columnconfigure(0, weight=1)
        options_row = ttk.Frame(lookup)
        options_row.grid(row=1, column=0, sticky="ew")
        options_row.columnconfigure(0, weight=1)
        query = ttk.Entry(lookup, width=16, name="app_query")
        query.grid(in_=search_row, row=0, column=0, sticky="ew")
        notice = ttk.Label(lookup, name="lookup_result", justify="left", wraplength=1)
        notice.grid(row=2, column=0, sticky="ew")
        lookup.bind("<Configure>", lambda event: notice.configure(wraplength=max(1, event.width)))
        labels = [label.casefold() for label in listing.get(0, "end")]
        app_ids = [row["app_id"].casefold() for row in rows]
        available_only = tk.BooleanVar(master=root, value=False)

        def has_lifecycle_entry(index):
            if index == fixture_index and fixture_panel is not None:
                names = ("install_a", "install_b", "download_a", "download_b", "launch_installed")
                return any(fixture_panel.children[name].instate(["!disabled"])
                           for name in names if name in fixture_panel.children)
            host = local_windows_test_launch
            return host is not None and (host.available(rows[index])
                                        or host.install_candidate(rows[index]) is not None)

        def run_lookup(_event=None):
            query.focus_set()
            needle = query.get().strip().casefold()
            only_available = available_only.get()
            if not needle and not only_available:
                notice.configure(text="输入名称或 ID")
                return "break"
            hits = ([i for i, app_id in enumerate(app_ids) if needle in app_id or needle in labels[i]]
                    if needle else range(len(rows)))
            if only_available:
                hits = [i for i in hits if has_lifecycle_entry(i)]
            exact = [i for i in hits if needle and needle == app_ids[i]]
            matches = exact or hits
            if not matches:
                notice.configure(text="未找到可安装或启动的条目" if only_available else "未找到")
                return "break"
            current = listing.curselection()
            at = current[0] if current else -1
            target = next((i for i in matches if i > at), matches[0])
            listing.selection_clear(0, "end")
            listing.selection_set(target)
            listing.activate(target)
            listing.see(target)
            refresh()
            notice.configure(text=f"{matches.index(target) + 1}/{len(matches)}")
            return "break"

        def open_lookup(_event=None):
            if help_open:
                refresh()
            title_label.grid_remove()
            lookup.grid(row=0, column=1, sticky="ew")
            query.focus_set()
            query.select_range(0, "end")
            return "break"

        def close_lookup(_event=None):
            lookup.grid_remove()
            title_label.grid()
            listing.focus_set()
            return "break"

        ttk.Button(catalog_header, text="查找", width=5, command=open_lookup, name="open_library_lookup").pack(side="right")
        find_button = ttk.Button(lookup, text="查找下一项", command=run_lookup, name="find_next")
        find_button.grid(in_=search_row, row=0, column=1, padx=(4, 0))
        close_button = ttk.Button(lookup, text="关闭", width=5, command=close_lookup, name="close_lookup")
        close_button.grid(in_=options_row, row=0, column=1, padx=(4, 0))
        only = ttk.Checkbutton(lookup, text="只找可安装或启动", name="only_managed_entries",
                               variable=available_only, command=lambda: notice.configure(text=""))
        only.grid(in_=options_row, row=0, column=0, sticky="w")
        for control in (query, find_button, close_button, only):
            control.bind("<Escape>", close_lookup)
        query.bind("<Return>", run_lookup)
        query.bind("<KP_Enter>", run_lookup)
        query.bind("<KeyRelease>", lambda event: notice.configure(text="")
                   if event.keysym not in ("Return", "KP_Enter", "Escape") else None)
        root.bind("<Control-f>", open_lookup)

    def keyboard_show_selected_detail(_event):
        if listing.curselection():
            if help_open:
                refresh()
            body.focus_set()
        return "break"

    def keyboard_return_to_library(event):
        if event.widget.winfo_toplevel() is not root or root.grab_current() is not None:
            return None
        if help_open:
            refresh()
        elif lookup is not None and lookup.winfo_manager() == "grid":
            return close_lookup()
        elif event.widget is not body:
            return None
        listing.focus_set()
        return "break"

    def keyboard_navigate_library(event):
        # Keep modified shortcuts with Tk; plain keys only operate in the list.
        if event.state & 0x000D:  # Shift, Control, or Alt/Mod1
            return None
        count = listing.size()
        if not count:
            return "break"
        if event.keysym == "Home":
            target = 0
        elif event.keysym == "End":
            target = count - 1
        else:
            current = listing.curselection()
            at = current[0] if current else listing.index("active")
            page = listing.nearest(listing.winfo_height() - 1) - listing.nearest(0) + 1
            target = at + (page if event.keysym == "Next" else -page)
        target = min(count - 1, max(0, target))
        listing.selection_clear(0, "end")
        listing.selection_anchor(target)
        listing.selection_set(target)
        listing.activate(target)
        listing.see(target)
        refresh()
        return "break"

    listing.bind("<<ListboxSelect>>", refresh)
    if windows_library:
        for key in ("Home", "End", "Prior", "Next"):
            listing.bind(f"<{key}>", keyboard_navigate_library)
        listing.bind("<Return>", keyboard_show_selected_detail)
        listing.bind("<KP_Enter>", keyboard_show_selected_detail)
        # Handle list Escape before Tk's ordinary selection-cancel binding.
        # The handler opts out when no temporary page is open.
        listing.bind("<Escape>", keyboard_return_to_library)
        body.bind("<Escape>", keyboard_return_to_library)
        root.bind("<Escape>", keyboard_return_to_library)
    if rows and not listing.curselection():
        # Initial selection only; catalogue ordering and later selections stay intact.
        show_fixture = (prefer_bundled_preview_fixture and windows_library and open_creator is None
                        and local_windows_test_launch is None and platform_check_dir is not None
                        and not bundled_unavailable and fixture_index is not None)
        initial = fixture_index if show_fixture else 0
        listing.selection_set(initial)
        listing.activate(initial)
        listing.see(initial)
        refresh()
    return root, listing, title, actions


def main(argv=None, *, default_catalog=None, default_fixture_dir=None, default_fixture_unavailable=False,
         open_creator=None, local_windows_test_launch=None, prepare_private_mod_parent=None, build_revision=None):
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--catalog", type=Path, help="读取本地离线预览目录")
    source.add_argument("--feed", help="读取 HTTPS 签名目录")
    parser.add_argument("--feed-root", type=Path, help="另行获取且已受信的 TUF 根文件")
    parser.add_argument("--feed-cache", type=Path, help="已存在的仅当前用户可访问的专用缓存目录")
    parser.add_argument("--mod-import-root", type=Path, help="仅当前用户可用的预览 MOD 导入目录")
    parser.add_argument("--platform-check-dir", type=Path, help="选择已知 A/B 测试制品的目录，开启离线安装演示")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--headless", action="store_true", help="输出应用库视图 JSON")
    mode.add_argument("--fixture-status", action="store_true", help="只读查看 Platform Check 安装状态 JSON")
    args = parser.parse_args(argv)
    if args.fixture_status:
        from desktop.fixture_ui import default_store
        from platform_core.fixture_status import fixture_status

        try:
            print(json.dumps(fixture_status(default_store())))
        except (OSError, ValueError) as error:
            parser.exit(2, f"无法读取测试版本状态：{error}\n")
        return

    trusted = args.feed is not None
    if trusted and (args.feed_root is None or args.feed_cache is None):
        parser.error("--feed 需要同时设置 --feed-root 与 --feed-cache。")
    if not trusted and (args.feed_root is not None or args.feed_cache is not None):
        parser.error("--feed-root 与 --feed-cache 只能与 --feed 一起使用。")
    if trusted:
        try:
            from tuf.api.exceptions import DownloadError, RepositoryError
        except ImportError:
            parser.exit(2, "缺少签名目录支持，请安装 requirements-release.txt 中的依赖。\n")
        try:
            rows = load_trusted_catalog(args.feed, args.feed_root, args.feed_cache)
        except DownloadError:
            parser.exit(2, "无法通过 HTTPS 读取签名目录。没有使用缓存目录条目或离线预览替代。\n")
        except RepositoryError:
            parser.exit(2, "签名目录未通过校验。没有使用缓存目录条目或离线预览替代。\n")
        except (OSError, ValueError, RecursionError):
            parser.exit(2, "无法读取签名目录。请检查源地址、受信任根和可用的私有缓存目录。\n")
    else:
        try:
            rows = load_catalog(args.catalog if args.catalog is not None else default_catalog)
        except (OSError, ValueError, RecursionError) as error:
            parser.exit(2, f"无法读取应用目录：{error}\n")
    if args.headless:
        print(json.dumps(read_model(rows), ensure_ascii=False))
    else:
        import platform
        from functools import partial

        fixture_download = None
        if (trusted and platform.system() == "Windows" and any(
            row["app_id"] == "platform-check" and row["channel"] == "preview" for row in rows
        )):
            fixture_download = partial(download_fixture_into_store, feed=args.feed,
                                       root=args.feed_root, cache=args.feed_cache)
        fixture_dir = args.platform_check_dir
        using_bundled_fixture = (fixture_dir is None and not trusted and args.catalog is None
                                 and default_fixture_dir is not None)
        if using_bundled_fixture:
            fixture_dir = default_fixture_dir
        root, *_ = make_window(rows, trusted=trusted, mod_import_root=args.mod_import_root,
                               platform_check_dir=fixture_dir, fixture_download=fixture_download,
                               open_creator=open_creator, local_windows_test_launch=local_windows_test_launch,
                               prepare_private_mod_parent=prepare_private_mod_parent, build_revision=build_revision,
                               prefer_bundled_preview_fixture=(using_bundled_fixture and args.mod_import_root is None),
                               bundled_unavailable=(default_fixture_unavailable and fixture_dir is None
                                                    and not trusted and args.catalog is None))
        root.mainloop()


if __name__ == "__main__":
    main()
