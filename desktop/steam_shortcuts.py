"""Local Windows Steam shortcuts, separate from MIRA release catalogs."""
import json
import os
import platform
import re
import stat
from tempfile import NamedTemporaryFile
from urllib.parse import urlencode, urlsplit

from desktop.fixture_ui import default_store

MAX_SHORTCUTS = 100


def is_windows():
    return platform.system() == "Windows"


def steam_uri(app_id):
    if (type(app_id) is not str or not re.fullmatch(r"[1-9][0-9]{0,9}", app_id)
            or int(app_id) > 2**32 - 1):
        raise ValueError("请输入有效的 Steam AppID：不带前导零的 ASCII 正整数。")
    return f"steam://run/{app_id}"


def _shortcut_app_id(value):
    """Extract a local ID; a pasted URL is never opened or stored."""
    try:
        steam_uri(value)
        return value
    except ValueError:
        pass
    invalid = "请输入数字 AppID 或 Steam 官方商店的游戏链接。"
    if (type(value) is not str or len(value) > 2048 or not value.isprintable()
            or any(c.isspace() for c in value) or "\\" in value):
        raise ValueError(invalid)
    try:
        url = urlsplit(value)
    except ValueError:
        raise ValueError(invalid) from None
    if url.scheme != "https" or url.netloc.lower() != "store.steampowered.com":
        raise ValueError(invalid)
    match = re.fullmatch(r"/app/([1-9][0-9]{0,9})(?:/[A-Za-z0-9_%-]+)?/?", url.path)
    if match is None:
        raise ValueError(invalid)
    app_id = match[1]
    steam_uri(app_id)
    return app_id


def _title(value):
    if type(value) is not str or not 1 <= len(value) <= 60 or not value.isprintable() or not value.strip(" "):
        raise ValueError("请输入 1–60 个可见字符作为显示名称。")
    return value.strip(" ")


def _store_search_url(value):
    # The player supplies search text, never a host, path or shell command.
    return "https://store.steampowered.com/search/?" + urlencode({"term": _title(value)})


def _open_store_search(value):
    if not is_windows():
        raise ValueError("此快捷方式仅支持 Windows。")
    os.startfile(_store_search_url(value), "open")


def _open_store_page(app_id):
    if not is_windows():
        raise ValueError("此快捷方式仅支持 Windows。")
    steam_uri(app_id)  # Reuse the identical numeric AppID validation.
    os.startfile(f"https://store.steampowered.com/app/{app_id}/", "open")


def _settings():
    return default_store().parent / "steam-shortcuts.json"


def _load(path):
    try:
        attrs = path.lstat()
    except FileNotFoundError:
        return {}
    if (not stat.S_ISREG(attrs.st_mode)
            or getattr(attrs, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError("快捷方式配置必须是本地普通文件。")
    with path.open("rb") as stream:
        raw = stream.read(65537)
    if len(raw) > 65536:
        raise ValueError("快捷方式配置过大。")
    obj = json.loads(raw.decode("utf-8"))
    if type(obj) is not dict or len(obj) > MAX_SHORTCUTS:
        raise ValueError("无效的快捷方式配置。")
    for app_id, name in obj.items():
        steam_uri(app_id)
        _title(name)
    return obj


def _save(path, entries):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temp = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
            temp = stream.name
            json.dump(entries, stream, ensure_ascii=False)
        os.replace(temp, path)
    finally:
        if temp is not None and os.path.exists(temp):
            os.unlink(temp)


def _open(app_id):
    if not is_windows():
        raise ValueError("此快捷方式仅支持 Windows。")
    os.startfile(steam_uri(app_id))


def add_steam_shortcuts_button(parent, root):
    from tkinter import messagebox, ttk

    window = None

    def open_panel():
        nonlocal window
        if window is not None and window.winfo_exists():
            window.lift()
            return
        try:
            window = _show_panel(root, _settings())
        except (OSError, ValueError, RecursionError):
            messagebox.showerror("无法读取 Steam 快捷方式", "本地快捷方式配置无法读取，未修改文件。", parent=root)

    return ttk.Button(parent, text="Steam 快捷方式", name="steam_shortcuts", command=open_panel)


def _show_panel(root, path):
    import tkinter as tk
    from tkinter import ttk

    entries = _load(path)
    window = tk.Toplevel(root, name="steam_shortcuts_panel")
    window.title("本地 Steam 快捷方式")
    panel = ttk.Frame(window, padding=12, name="controls")
    panel.pack(fill="both", expand=True)
    panel.columnconfigure(1, weight=1)
    panel.rowconfigure(3, weight=1)
    ttk.Label(panel, text="只保存快捷方式，安装与更新仍由 Steam 负责。可先用名称在浏览器搜索，再把官方商店链接粘贴回来。",
              wraplength=440).grid(row=0, columnspan=3, sticky="w", pady=(0, 8))
    ttk.Label(panel, text="显示名称").grid(row=1, column=0, sticky="w")
    title = ttk.Entry(panel, name="game_title", width=32)
    title.grid(row=1, column=1, sticky="ew")
    ttk.Label(panel, text="AppID 或 Steam 商店链接").grid(row=2, column=0, sticky="w")
    app = ttk.Entry(panel, name="steam_app_id", width=32)
    app.grid(row=2, column=1, sticky="ew")
    listing = tk.Listbox(panel, width=38, height=6, name="steam_games", exportselection=False)
    listing.grid(row=3, column=0, columnspan=3, sticky="nsew", pady=8)
    ttk.Label(panel, text="所选快捷方式的名称").grid(row=4, column=0, sticky="w")
    rename = ttk.Entry(panel, name="rename_steam_title", state="disabled")
    rename.grid(row=4, column=1, sticky="ew")
    status = ttk.Label(panel, name="steam_status", wraplength=390)
    status.grid(row=6, column=0, columnspan=3, sticky="w")
    row_ids = []

    def selected():
        pick = listing.curselection()
        return row_ids[pick[0]] if pick else None

    def refresh_buttons(_event=None):
        app_id = selected()
        state = "normal" if app_id is not None else "disabled"
        launch.configure(state=state)
        store_page.configure(state=state)
        remove.configure(state=state)
        rename_button.configure(state=state)
        rename.configure(state="normal")
        rename.delete(0, "end")
        if app_id is not None:
            rename.insert(0, entries[app_id])
        rename.configure(state=state)

    def refresh_rows(keep_selected=None):
        row_ids[:] = sorted(entries, key=lambda app_id: (entries[app_id].casefold(), int(app_id)))
        listing.delete(0, "end")
        for app_id in row_ids:
            listing.insert("end", f"{entries[app_id]} · {app_id}")
        if keep_selected in row_ids:
            index = row_ids.index(keep_selected)
            listing.selection_set(index)
            listing.activate(index)
            listing.see(index)
        refresh_buttons()

    def search_store():
        try:
            _open_store_search(title.get())
        except ValueError as error:
            status.configure(text=str(error))
            return
        except OSError:
            status.configure(text="无法打开默认浏览器；快捷方式未改变。")
            return
        status.configure(text="已请求打开 Steam 官方商店搜索。选中游戏后可将页面链接粘贴回来。")

    def add():
        nonlocal entries
        try:
            app_id, name = _shortcut_app_id(app.get()), _title(title.get())
            latest = _load(path)
            if app_id in latest:
                raise ValueError("这款 Steam 应用已有快捷方式。")
            if len(latest) >= MAX_SHORTCUTS:
                raise ValueError("快捷方式已达上限，请先移除不用的条目。")
            latest[app_id] = name
            _save(path, latest)
            entries = latest
        except (OSError, ValueError, RecursionError) as error:
            status.configure(text=str(error) if isinstance(error, ValueError) else "无法保存本地快捷方式。")
            return
        title.delete(0, "end")
        app.delete(0, "end")
        refresh_rows()
        status.configure(text="已添加快捷方式，未打开 Steam。")

    def rename_selected():
        nonlocal entries
        app_id = selected()
        if app_id is None:
            return
        try:
            name = _title(rename.get())
        except ValueError as error:
            status.configure(text=str(error))
            return
        try:
            latest = _load(path)
            if latest.get(app_id) != entries[app_id]:
                status.configure(text="此快捷方式已在别处修改，请重新打开列表。")
                return
            if latest[app_id] == name:
                status.configure(text="名称未改变。")
                return
            latest[app_id] = name
            _save(path, latest)
            entries = latest
        except (OSError, ValueError, RecursionError):
            status.configure(text="无法保存新名称，未更改快捷方式。")
            return
        refresh_rows(keep_selected=app_id)
        status.configure(text="已更改显示名称，Steam AppID 不变。")

    def open_selected():
        app_id = selected()
        if app_id is None:
            return
        try:
            _open(app_id)
        except (OSError, ValueError):
            status.configure(text="无法打开 Steam。请确认已安装 Steam 并由 Windows 关联。")
            return
        status.configure(text="已向 Windows 请求通过 Steam 打开，实际启动由 Steam 决定。")

    def open_selected_store_page():
        app_id = selected()
        if app_id is None:
            return
        try:
            _open_store_page(app_id)
        except (OSError, ValueError):
            status.configure(text="无法打开默认浏览器；快捷方式未改变。")
            return
        status.configure(text="已请求打开此游戏的 Steam 官方商店页。")


    def remove_selected():
        nonlocal entries
        app_id = selected()
        if app_id is None:
            return
        try:
            latest = _load(path)
            if latest.get(app_id) != entries.get(app_id):
                raise ValueError("快捷方式已改变，请重新打开列表。")
            del latest[app_id]
            _save(path, latest)
            entries = latest
        except (OSError, ValueError, RecursionError):
            status.configure(text="无法移除快捷方式，请重新打开列表。")
            return
        refresh_rows()
        status.configure(text="已移除快捷方式，未卸载游戏或修改存档。")

    ttk.Button(panel, name="search_steam_store", text="在浏览器搜索 Steam", command=search_store).grid(
        row=1, column=2, padx=(6, 0))
    ttk.Button(panel, name="add_steam_game", text="添加快捷方式", command=add).grid(row=2, column=2, padx=(6, 0))
    rename_button = ttk.Button(panel, name="rename_steam_game", text="保存名称", command=rename_selected)
    rename_button.grid(row=4, column=2, sticky="e", padx=(6, 0))
    launch = ttk.Button(panel, name="open_steam_game", text="通过 Steam 打开", command=open_selected)
    launch.grid(row=5, column=0, sticky="w", pady=(8, 0))
    store_page = ttk.Button(panel, name="open_selected_steam_store", text="打开此游戏的 Steam 商店页",
                            command=open_selected_store_page)
    store_page.grid(row=5, column=1, sticky="w", padx=(6, 0), pady=(8, 0))
    remove = ttk.Button(panel, name="remove_steam_game", text="移除快捷方式", command=remove_selected)
    remove.grid(row=5, column=2, sticky="e", pady=(8, 0))
    listing.bind("<<ListboxSelect>>", refresh_buttons)
    refresh_rows()
    return window
