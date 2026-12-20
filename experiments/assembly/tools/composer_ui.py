"""Offline Assembly Field composer with an opt-in local preview engine."""

import argparse
import json
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from importlib import import_module
from importlib.util import module_from_spec, spec_from_file_location
from io import StringIO
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk
from zipfile import BadZipFile

if __package__:
    from . import compose_demo as compose, scout_names, share_assembly
else:
    import compose_demo as compose
    import scout_names
    import share_assembly


NO_FOG = "关闭迷雾"
TERRAIN_TITLES = {"chunk_map": "默认山脊", "canal_crossings": "双闸水道"}
TERRAIN_PLAY_HINTS = {
    "chunk_map": "一道山脊有两个缺口；可自由练习移动，没有任务目标。",
    "canal_crossings": "两道水道各有一个闸口；把两名侦察员送到金色中继区的不同格。",
}
# Exact source attributions are recorded in upstream/GridSearch.md and
# upstream/SymmetricShadowcasting.md. Do not infer licensing for other providers.
ROUTE_COMPONENT_DETAILS = {
    "grid_astar": "四向 A*（Godot AStarGrid2D）",
    "external": "四向广度优先（GridSearch · MIT）",
}
FOG_COMPONENT_DETAILS = {
    "simple_fog": "按距离显示，不考虑遮挡",
    "shadow_fog": "阻挡物遮住视野（Albert Ford · CC0 1.0）",
    NO_FOG: "不加载迷雾组件",
}
# Only these explicit, shipped notices are eligible, never anything read from a work package.
_COMPONENT_SOURCE_NOTICES = {
    "external": ("GridSearch.md", "GridSearch-LICENSE.txt"),
    "shadow_fog": ("SymmetricShadowcasting.md", "SymmetricShadowcasting-CC0.txt"),
}
SITE_TITLES = ("东侧中继站", "下游中继站", "分站值守")
RELAY_EFFECTS = {"east_relay": "东侧单站", "lower_relay": "下游单站", "split_relay": "双站各一人"}
FOG_EFFECTS = {None: "关闭", "simple_fog": "基础", "shadow_fog": "遮挡"}
CATALOG = compose.DEMO / "components.json"
DEFAULT_PARENT = compose.DEMO / "composition.json"


def _component_source_text(routes, fog):
    sections = ["以下仅为当前选项中随 MIRA 提供的组件公告。"
                "组件许可不代表整张地图或收到的作品可再发布；请另向作品权利人核对。"]
    for slot, selected in (("寻路", routes), ("迷雾", fog)):
        title = f"{slot} · {selected}"
        names = _COMPONENT_SOURCE_NOTICES.get(selected, ())
        if not names:
            text = "未加载迷雾组件。" if selected == NO_FOG else "没有可在此核对的独立来源公告；不推断许可。"
            sections.append(f"{title}\n{text}")
            continue
        try:
            contents = []
            for name in names:
                path = compose.DEMO / "upstream" / name
                if path.resolve(strict=True) != path or not path.is_file():
                    raise ValueError("not the bundled file")
                with path.open("rb") as stream:
                    content = stream.read(16_385)
                if len(content) > 16_384:
                    raise ValueError("oversized notice")
                contents.append(content.decode("utf-8").strip())
        except (OSError, ValueError, RuntimeError):
            contents = ["本机缺少或无法读取随附的来源公告。不要将该组件视为已核对许可。"]
        sections.append(f"{title}\n" + "\n\n".join(contents))
    return "\n\n".join(sections)


def player_changes(original, terrain, fog, relay):
    def effects(map_id, fog_id, relay_id):
        return (
            TERRAIN_TITLES.get(map_id, map_id),
            RELAY_EFFECTS.get(relay_id, relay_id) if map_id == compose.RELAY_TERRAIN else "无任务",
            FOG_EFFECTS.get(fog_id, fog_id),
        )

    before = effects(original["terrain"], original["fog"], original.get("relay_site", "east_relay"))
    after = effects(terrain, fog, relay)
    return "；".join(f"{label} {left}→{right}" for label, left, right
                    in zip(("地图", "中继", "迷雾"), before, after) if left != right)


def route_player_change(before, after):
    if before == after:
        return ""
    titles = {"grid_astar": "原生 A*", "external": "GridSearch"}
    return f"寻路 {titles.get(before, before)}→{titles.get(after, after)}"


def mod_player_changes(draft, updated):
    """Reuse the game-facing effect labels; an Assembly MOD only controls two choices."""
    route_change = route_player_change(draft["routes"], updated["routes"])
    changes = [route_change] if route_change else []
    fog_change = player_changes(draft, updated["terrain"], updated["fog"],
                                updated.get("relay_site", "east_relay"))
    if fog_change:
        changes.append(fog_change)
    if not changes:
        return "与当前草稿相同；不会更改选项。"
    unchanged = ("寻路、" if draft["routes"] == updated["routes"] else
                 "迷雾、" if draft["fog"] == updated["fog"] else "")
    return "预计改动：" + "；".join(changes) + f"。{unchanged}地图、任务和姓名不变。"


def dependency_hint(error):
    return (f"此 MOD 需要 {error.dependency_id} 版本 {error.version}。"
            "可在下一步导入该依赖的简单数据 ZIP，再手选指纹；不会自动启用。")


def open_problem(label, error):
    if isinstance(error, (compose.ComponentUnavailable, compose.ComponentIncompatible)):
        component = {"terrain": "地图", "orders": "单位指挥", "routes": "寻路",
                     "fog": "战争迷雾", "snapshot": "存档"}[error.slot]
        if isinstance(error, compose.ComponentIncompatible):
            return (f"未打开{label}：所选组件不能作为{component}使用。"
                    "请作者为这个位置选择匹配的组件，再重新导出。"
                    f"当前草稿未改动。\n技术详情：{error}")
        return (f"未打开{label}：当前创作者版本无法使用所需的{component}组件。"
                "请从可信来源获取与作者相同的完整创作者版本，或请作者用内置组件另存一份。"
                f"当前草稿未改动。\n技术详情：{error}")
    if isinstance(error, (json.JSONDecodeError, UnicodeError, RecursionError)):
        return (f"未打开{label}：组合数据格式无效。"
                "这不是可用的组合 JSON；请作者从创作器重新导出。当前草稿未改动。")
    return f"未打开{label}：{error}"


def inspect(parent, catalog=CATALOG):
    return inspect_selection(compose._read_composition(parent), catalog)


def inspect_selection(value, catalog=CATALOG):
    providers = compose._providers(catalog)
    compose._check(catalog.parent, providers, value)

    def options(slot):
        return tuple(sorted(
            name for name, info in providers.items()
            if info["capability"] == compose.SLOTS[slot]
            and info["contract"] == compose.CONTRACT
            and compose._available(catalog.parent, info)
        ))

    return value, options("routes"), (*options("fog"), NO_FOG), options("terrain")


def save_selection(parent, destination, routes, fog, catalog=CATALOG, *, terrain=None, relay_site=None):
    """Use the same validator and exclusive file creation as the compose CLI."""
    error = StringIO()
    with redirect_stdout(StringIO()), redirect_stderr(error):
        code = compose.main([
            "--catalog", str(catalog), "derive", "--parent", str(parent),
            "--output", str(destination), "--routes", routes,
            "--fog", "none" if fog == NO_FOG else fog,
            *(["--terrain", terrain] if terrain is not None else []),
            *(["--relay-site", relay_site] if relay_site is not None else []),
        ])
    return None if code == 0 else error.getvalue().strip().removeprefix("compose_demo: ")


def save_new_selection(destination, value, catalog=CATALOG, *, names=()):
    """Validate a parentless selection and write it only to a new file."""
    try:
        inspect_selection(value, catalog)
        scout_names.write_pair(destination, value, names)
    except FileExistsError as exc:
        return f"output already exists: {exc.filename or destination}; choose a new file"
    except (OSError, ValueError) as exc:
        return str(exc)
    return None


def _source_example_runner(godot, paired_root, example, script):
    if godot is None or paired_root is not None or getattr(sys, "frozen", False):
        return None
    runner = Path(__file__).resolve().parents[3] / "examples" / example / script
    try:
        if runner.resolve(strict=True) == runner and runner.is_file():
            return runner
    except (OSError, RuntimeError):
        pass
    return None


def _reviewed_source_runner(godot, paired_root):
    return _source_example_runner(godot, paired_root, "assembly-reviewed-route", "run_reviewed_route.py")


def _authored_source_runner(godot, paired_root):
    return _source_example_runner(godot, paired_root, "assembly-authored-field", "run_authored_field.py")


def _preview_engine(engine, paired_root):
    if paired_root is not None:
        engine = paired_root / "assembly-player" / "MIRA-Assembly.exe"
        if engine.resolve() != engine:
            raise ValueError("配套播放器不可使用链接或重定向路径。")
        if not engine.is_file():
            raise ValueError("配套播放器缺失，请重新完整解压预览包。")
    if engine is None:
        raise ValueError("未配置可信的本地 Godot。")
    engine = Path(engine)
    if (not engine.is_absolute() or engine.as_posix().startswith("//") or not engine.is_file()
            or (os.name == "nt" and engine.suffix.lower() != ".exe")
            or (os.name != "nt" and not os.access(engine, os.X_OK))):
        raise ValueError("Godot 必须是可信的本地可执行文件，且使用绝对路径。")
    return engine


def preview_args(engine, selection, expected, *, paired_root=None):
    """Only the explicitly configured engine, bundled project and saved JSON."""
    engine = _preview_engine(engine, paired_root)
    selection = Path(selection)
    if (not selection.is_absolute() or selection.as_posix().startswith("//")
            or selection.suffix.lower() != ".json" or selection.is_symlink() or not selection.is_file()):
        raise ValueError("请选择已保存的本地组合 JSON。")
    if inspect(selection)[0] != expected:
        raise ValueError("已保存的组合有变化，请先重新预览并另存。")
    project = [] if paired_root is not None else ["--path", str(compose.DEMO)]
    return [str(engine), *project, "--", "--composition", str(selection)]


def read_paired_authored_board(path):
    """Read only bounded local map text; the fixed Player rechecks the resulting cells."""
    if path.suffix.lower() != ".txt":
        raise ValueError("请选择普通 .txt 地图。")
    local = compose._local_manifest(path)
    with local.open("rb") as stream:
        payload = stream.read(1025)
    if len(payload) > 1024:
        raise ValueError("地图文本不应超过 1 KiB。")
    try:
        rows = payload.decode("ascii").replace("\r\n", "\n").removesuffix("\n").split("\n")
    except UnicodeError:
        raise ValueError("地图仅接受 ASCII 字符 . # A B。") from None
    board = "".join(rows)
    if (len(rows) != 24 or any(len(row) != 32 for row in rows) or set(board) - set(".#AB")
            or board.count("A") != 1 or board.count("B") != 1):
        raise ValueError("需要 24 行、每行 32 格，只能用 . # A B，且 A、B 各一个。")
    return board


def load_display_names(path):
    try:
        return scout_names.read_optional(path), False
    except (OSError, ValueError, UnicodeError, RecursionError):
        return (), True


class ScoutNameDialog(simpledialog.Dialog):
    def __init__(self, parent, names):
        self.initial = names or ("", "")
        super().__init__(parent, title="侦察员姓名")

    def body(self, master):
        self.entries = []
        for index, text in enumerate(self.initial):
            ttk.Label(master, text=f"侦察员 {index + 1}").grid(row=index, column=0, sticky="w", padx=8)
            entry = ttk.Entry(master, width=24)
            entry.grid(row=index, column=1, padx=8, pady=4)
            entry.insert(0, text)
            self.entries.append(entry)
        self.error = tk.StringVar()
        ttk.Label(master, text="只改显示。两个都留空可清除姓名。").grid(row=2, columnspan=2, sticky="w", padx=8)
        ttk.Label(master, textvariable=self.error, wraplength=275).grid(row=3, columnspan=2, sticky="w", padx=8)
        return self.entries[0]

    def buttonbox(self):
        box = ttk.Frame(self)
        ttk.Button(box, text="确定", command=self.ok).pack(side="left", padx=5, pady=5)
        ttk.Button(box, text="取消", command=self.cancel).pack(side="left", padx=5, pady=5)
        self.bind("<Return>", self.ok)
        self.bind("<Escape>", self.cancel)
        box.pack()

    def validate(self):
        values = tuple(entry.get() for entry in self.entries)
        try:
            self.result = scout_names.validate(values) if any(values) else ()
        except ValueError as exc:
            self.error.set(str(exc))
            return False
        return True


class ModExportIDDialog(simpledialog.Dialog):
    """Validate using the package's own rules before opening later dialogs."""

    def __init__(self, parent, title, prompt, *, support_id=None):
        self.prompt = prompt
        self.support_id = support_id
        super().__init__(parent, title=title)

    def body(self, master):
        ttk.Label(master, text=self.prompt, wraplength=372, justify="left").pack(anchor="w", padx=8, pady=(0, 6))
        self.entry = ttk.Entry(master, width=40)
        self.entry.pack(fill="x", padx=8, pady=(0, 4))
        self.error = tk.StringVar(master=master)
        ttk.Label(master, textvariable=self.error, wraplength=372, justify="left").pack(anchor="w", padx=8)
        return self.entry

    def buttonbox(self):
        buttons = ttk.Frame(self)
        ttk.Button(buttons, text="继续", command=self.ok).pack(side="left", padx=5, pady=5)
        ttk.Button(buttons, text="取消", command=self.cancel).pack(side="left", padx=5, pady=5)
        self.bind("<Return>", self.ok)
        self.bind("<Escape>", self.cancel)
        buttons.pack()

    def validate(self):
        from mods.profile import identity

        self.valid_id = self.entry.get().strip()
        if not identity(self.valid_id):
            self.error.set("使用小写英文 ID（最多 48 字符），例如 studio.my_rules；uf.* 是保留前缀。")
            return False
        if self.valid_id == self.support_id:
            self.error.set("主 MOD ID 不能和支持包相同。")
            return False
        return True

    def apply(self):
        self.result = self.valid_id


class PresetActionDialog(simpledialog.Dialog):
    """The same verified preset can be applied or played once; neither is implicit."""

    def __init__(self, parent, description, *, can_apply=True):
        self.description = description
        self.can_apply = can_apply
        super().__init__(parent, title="选择如何使用此预设")

    def body(self, master):
        ttk.Label(master, text=self.description, wraplength=430, justify="left",
                  padding=(10, 8)).pack(anchor="w")

    def buttonbox(self):
        box = ttk.Frame(self)
        box.pack(padx=8, pady=(0, 8))
        for name, text, action in (("apply_draft", "只应用到草稿", "apply"),
                                   ("play_temporary", "临时试玩", "play")):
            button = ttk.Button(box, name=name, text=text, command=lambda action=action: self._choose(action))
            button.pack(side="left", padx=(0, 6))
            if action == "apply" and not self.can_apply:
                button.state(["disabled"])
        self.initial_focus = ttk.Button(box, name="cancel_preset", text="取消", command=self.cancel)
        self.initial_focus.pack(side="left")
        self.bind("<Escape>", self.cancel)

    def _choose(self, action):
        self.result = action
        self.cancel()


class LocalModDialog(simpledialog.Dialog):
    def __init__(self, parent, choices, preview_effect, *, choose_dependency=False, receive_support=None):
        self.choices = choices
        self.preview_effect = preview_effect
        self.choose_dependency = choose_dependency
        self.receive_support = receive_support
        title = "选取依赖的确切版本" if choose_dependency else "从本地 MOD 应用到草稿"
        super().__init__(parent, title=title)

    def body(self, master):
        hint = ("只核验依赖，不启用其内容；应用只改组装选项。" if self.choose_dependency
                else "这里只列已导入版本，不代表已启用或使用。应用只改变草稿。")
        ttk.Label(master, text=hint).pack(anchor="w", padx=8, pady=(4, 8))
        self._visible_choices = self.choices
        self.search = None
        if not self.choose_dependency and len(self.choices) >= 8:
            ttk.Label(master, text="按 MOD ID、版本或指纹搜索").pack(anchor="w", padx=8)
            self.search = tk.StringVar(master=master)
            self.search_entry = ttk.Entry(master, name="mod_search", textvariable=self.search)
            self.search_entry.pack(fill="x", padx=8, pady=(2, 6))
        self.selector = ttk.Combobox(master, state="readonly", width=42, values=self._choice_labels())
        self.selector.pack(fill="x", padx=8, pady=(0, 6))
        if not self.choose_dependency and self.search is None:
            self.selector.current(0)
        self.copy_status = tk.StringVar(master=master)
        self.effect = tk.StringVar(master=master)
        ttk.Label(master, textvariable=self.effect, wraplength=360, justify="left").pack(
            fill="x", anchor="w", padx=8, pady=(0, 6))
        ttk.Label(master, textvariable=self.copy_status, wraplength=360, justify="left").pack(anchor="w", padx=8)
        if self.receive_support is not None:
            self.import_support_button = ttk.Button(master, text="导入这个依赖 ZIP…", command=self.import_support)
            self.import_support_button.pack(anchor="w", padx=8, pady=(4, 0))
        self.selector.bind("<<ComboboxSelected>>", self.refresh_effect)
        self.refresh_effect()
        if self.search is not None:
            self.search.trace_add("write", self._filter_choices)
            return self.search_entry
        return self.selector

    def _choice_labels(self):
        return tuple(f"{choice.mod_id}  {choice.version}  ·  {choice.sha256[:12]}"
                     for choice in self._visible_choices)

    def _filter_choices(self, *_args):
        terms = self.search.get().casefold().split()
        self._visible_choices = [
            choice for choice in self.choices
            if all(term in f"{choice.mod_id} {choice.version} {choice.sha256}".casefold() for term in terms)
        ]
        self.selector.configure(values=self._choice_labels(), state="readonly" if self._visible_choices else "disabled")
        self.selector.set("")
        self.refresh_effect()
        if hasattr(self, "copy_dependency_button"):
            self._show_dependency_copy()

    def import_support(self):
        try:
            receipt = self.receive_support(self)
        except BadZipFile:
            self.copy_status.set("未导入依赖 ZIP：文件不是可读取的 ZIP，或已损坏。")
            return
        except (OSError, ValueError, RuntimeError, KeyError, NotImplementedError) as error:
            self.copy_status.set(f"未导入依赖 ZIP：{error}")
            return
        if receipt is None:
            return
        self.choices = sorted({*self.choices, receipt}, key=lambda pin: pin.sha256)
        self._visible_choices = self.choices
        self.selector.configure(values=self._choice_labels())
        self.selector.set("")
        self.refresh_effect()
        self.copy_status.set("依赖已在库中。请手动选取指纹，尚未应用或启用。")

    def refresh_effect(self, _event=None):
        self.copy_status.set("")
        index = self.selector.current()
        if not 0 <= index < len(self._visible_choices):
            if self.search is not None and not self._visible_choices:
                self.effect.set("没有匹配的 MOD。请改用其他 ID、版本或指纹。")
            else:
                self.effect.set("还没有可选支持包。可导入这个依赖的 ZIP。"
                                if not self.choices and self.receive_support is not None
                                else "请选择要预览的版本。")
            return
        try:
            text = self.preview_effect(self._visible_choices[index])
            if self.choose_dependency:
                digest = self._visible_choices[index].sha256
                text = f"{text}\n依赖 SHA-256：{digest[:32]}\n{digest[32:]}"
            self.effect.set(text)
        except (OSError, ValueError, RuntimeError, KeyError):
            self.effect.set("无法核验所选版本：文件缺失、指纹不符或组件不受支持。")

    def copy_version_reference(self, _event=None):
        index = self.selector.current()
        if not 0 <= index < len(self._visible_choices):
            self.copy_status.set("请先选择一个版本。")
            return "break"
        choice = self._visible_choices[index]
        reference = f"id={choice.mod_id}\nversion={choice.version}\nsha256={choice.sha256}"
        try:
            self.clipboard_clear()
            self.clipboard_append(reference)
        except tk.TclError:
            self.copy_status.set("找不到可用的剪贴板。")
            return "break"
        self.copy_status.set("已复制选中条目的版本和完整 SHA-256。")
        return "break"

    def _dependency_request(self):
        index = self.selector.current()
        if self.choose_dependency or not 0 <= index < len(self._visible_choices):
            return None
        try:
            return self.parent._mod_adapter().dependency_request(self.parent.mod_library, self._visible_choices[index])
        except (ImportError, OSError, ValueError, RuntimeError, KeyError):
            return None

    def _show_dependency_copy(self, _event=None):
        if self._dependency_request() is not None:
            self.copy_dependency_button.pack(anchor="w", padx=8, pady=(0, 5))
        else:
            self.copy_dependency_button.pack_forget()

    def copy_dependency_reference(self, _event=None):
        request = self._dependency_request()  # Re-read the exact main bytes at click time.
        if request is None:
            self.copy_status.set("无法核验所需依赖，未复制。")
            return "break"
        mod_id, version = request
        try:
            self.clipboard_clear()
            self.clipboard_append(f"id={mod_id}\nversion={version}")
        except tk.TclError:
            self.copy_status.set("找不到可用的剪贴板。")
        else:
            self.copy_status.set("已复制所需依赖 ID 和版本；未指定文件指纹。")
        return "break"

    def buttonbox(self):
        buttons = ttk.Frame(self)
        ttk.Button(buttons, text="应用到草稿", command=self.ok).pack(side="left", padx=5, pady=5)
        copy = ttk.Button(buttons, text="复制版本标识", command=self.copy_version_reference)
        copy.pack(side="left", padx=5, pady=5)
        copy.bind("<Return>", self.copy_version_reference)
        ttk.Button(buttons, text="取消", command=self.cancel).pack(side="left", padx=5, pady=5)
        self.bind("<Return>", self.ok)
        self.bind("<Escape>", self.cancel)
        buttons.pack()
        if not self.choose_dependency:
            self.copy_dependency_button = ttk.Button(self, text="复制所需依赖",
                                                     command=self.copy_dependency_reference)
            self.copy_dependency_button.bind("<Return>", self.copy_dependency_reference)
            self.selector.bind("<<ComboboxSelected>>", self._show_dependency_copy, add="+")
            self._show_dependency_copy()

    def validate(self):
        if 0 <= self.selector.current() < len(self._visible_choices):
            return True
        self.effect.set("请明确选取一个依赖指纹；没有默认项。" if self.choose_dependency
                        else "请先手动选择要应用的 MOD 版本。")
        return False

    def apply(self):
        self.result = self._visible_choices[self.selector.current()]


class RecoverPackageDialog(simpledialog.Dialog):
    """Select a locally verified replacement without a preselected option."""

    def __init__(self, parent, offer):
        self.offer = offer
        super().__init__(parent, title="另存可用副本")

    def body(self, master):
        ttk.Label(master, text=f"缺失组件：{self.offer.missing_id}（{self.offer.slot}）",
                  wraplength=350).pack(anchor="w", padx=8, pady=(8, 4))
        ttk.Label(master, text="请选择本地已验证的替换项。原包和当前草稿不会改动。").pack(
            anchor="w", padx=8, pady=4)
        self.choice = ttk.Combobox(master, values=self.offer.replacements, state="readonly")
        self.choice.pack(fill="x", padx=8, pady=(0, 8))
        return self.choice

    def validate(self):
        if self.choice.get() in self.offer.replacements:
            return True
        messagebox.showwarning("请选择替换项", "未选择替换项，不会保存。", parent=self)
        return False

    def apply(self):
        self.result = self.choice.get()


class Composer(ttk.Frame):
    def __init__(self, master, parent=None, *, godot=None, preview_available=True, paired_root=None,
                 mod_library=None, allow_library_choice=False, field_editor_factory=None):
        super().__init__(master, padding=16)
        self.grid(sticky="nsew")
        self.columnconfigure(1, weight=1)
        master.columnconfigure(0, weight=1)
        master.rowconfigure(0, weight=1)
        master.title("MIRA · 组装实验")
        self.mod_library = mod_library
        self.parent_path = None
        self.parent_value = None
        self.parent_names = ()
        self._clean_draft = None
        self._terrain_ids = ()
        self.godot = godot if preview_available else None
        self.paired_root = paired_root if preview_available else None
        self.preview_configured = self.godot is not None or self.paired_root is not None
        self._field_editor_factory = field_editor_factory if self.paired_root is not None else None
        self._field_editor = None
        self.saved_preview = None
        self.saved_names = ()
        self._shared_result = None
        self._last_saved_recipe = None
        self._saved_playpoint = None
        self.active_package = None
        self.import_origin = None
        self.scout_names = ()
        self.preview_process = None
        self._saved_preview_timer = None
        self._preview_import_path = None
        self._draft_session = None
        self._field_failure = None
        self._draft_timer = None
        self._imports = {}
        self.last_mod_export = None
        self.mod_trial = None
        self.bind("<Destroy>", self._close_imports, add="+")
        self.parent_label = tk.StringVar(master=self)
        self.preview = tk.StringVar()
        self.status = tk.StringVar()

        ttk.Label(self, text="打开或创建组合", font="TkHeadingFont").grid(
            row=0, columnspan=2, sticky="w")
        instructions = "从零新建，或打开自己保存、别人分享的作品。"
        ttk.Label(self, text=instructions).grid(
            row=1, columnspan=2, sticky="w", pady=(4, 12))
        entry = ttk.Frame(self)
        entry.grid(row=2, sticky="w")
        self.new_button = ttk.Button(entry, text="新建组合", command=self._new)
        self.new_button.pack(side="left", padx=(0, 5))
        open_label = "打开场地、组合或作品包…" if self._field_editor_factory is not None else "打开组合或作品包…"
        self.open_button = ttk.Button(entry, text=open_label, command=self._open)
        self.open_button.pack(side="left")
        self._recoverable_package = None
        self.recover_package_button = ttk.Button(
            entry, text="另存可用副本…", command=self._derive_recovery_copy, name="recover_package",
        )
        self.names_button = ttk.Button(entry, text="侦察员姓名…", command=self._edit_names)
        self.names_button.pack(side="left", padx=(5, 0))
        self.sample_draft_button = ttk.Button(
            self, text="双闸示例 → 草稿", command=self._new_sample_draft, name="new_sample_draft",
        )
        self.sample_draft_button.grid(row=2, column=1, sticky="e", padx=(6, 0))
        ttk.Label(self, text="地图").grid(row=4, sticky="w")
        self.terrain = ttk.Combobox(self, state="readonly")
        self.terrain.grid(row=4, column=1, sticky="ew", padx=(10, 0))
        ttk.Label(self, text="寻路").grid(row=5, sticky="w", pady=8)
        ttk.Label(self, text="迷雾").grid(row=6, sticky="w")
        self.routes = ttk.Combobox(self, state="readonly")
        self.fog = ttk.Combobox(self, state="readonly")
        self.routes.grid(row=5, column=1, sticky="ew", padx=(10, 0))
        self.fog.grid(row=6, column=1, sticky="ew", padx=(10, 0))
        self.site_label = ttk.Label(self, text="中继任务")
        self.site_label.grid(row=7, sticky="w")
        self.relay_site = ttk.Combobox(self, state="readonly", values=SITE_TITLES)
        self.relay_site.grid(row=7, column=1, sticky="ew", padx=(10, 0))
        for control in (self.terrain, self.routes, self.fog, self.relay_site):
            control.bind("<<ComboboxSelected>>", self._preview)
        actions = ttk.Frame(self)
        actions.grid(row=9, columnspan=2, sticky="ew")
        self.save_button = ttk.Button(actions, text="另存为新组合…", command=self._save)
        self.save_button.pack(side="left")
        self.share_button = ttk.Button(actions, text="分享作品…", command=self._share)
        self.share_button.pack(side="left", padx=(8, 0))
        self.share_button.state(["disabled"])
        self.play_button = ttk.Button(actions, text="试玩已保存组合", command=self._play)
        self.play_button.state(["disabled"])
        if preview_available:
            self.play_button.pack(side="right")
        self.sample_button = ttk.Button(actions, text="先试玩示例", command=self._play_sample)
        if self.paired_root is not None:
            self.sample_button.pack(side="right", padx=(0, 8))
        if self.preview_configured:
            self.draft_play_button = ttk.Button(self, text="试玩草稿（不保存进度）", command=self._play_draft)
            self.draft_play_button.grid(row=10, columnspan=2, sticky="w", pady=(6, 0))
        if self._field_editor_factory is not None:
            self.edit_map_button = ttk.Button(
                self, text="编辑地图…", name="open_field_editor", command=self._open_field_editor,
            )
            self.edit_map_button.grid(row=10, column=1, sticky="e", pady=(6, 0))
        if _reviewed_source_runner(self.godot, self.paired_root) is not None:
            self.reviewed_sample_button = ttk.Button(
                self, text="试玩受审寻路示例", command=self._play_reviewed_sample, name="play_reviewed_sample",
            )
            self.reviewed_sample_button.grid(row=10, column=1, sticky="e", pady=(6, 0))
        if not preview_available:
            preview_help = "此独立工具仅保存组合；试玩请使用单独发布的组装实验。"
        elif self.paired_root is not None:
            preview_help = ("无需安装 Godot。没有 MOD 库？先新建空文件夹，再选择它。"
                            if allow_library_choice else "配套试玩不需要安装 Godot；只会在点击试玩后启动。")
        elif self.godot is not None:
            preview_help = "仅在点击试玩时启动已配置的本地 Godot。"
        else:
            preview_help = "试玩未配置：可用 --godot 指定可信的本地 Godot。"
        self._make_details(master, preview_help)
        if allow_library_choice or self.mod_library is not None:
            library_actions = ttk.Frame(self, name="local_mod_actions")
            library_actions.grid(row=11, columnspan=2, sticky="w", pady=(6, 0))
            if allow_library_choice:
                ttk.Button(library_actions, text="选择本地 MOD 库…", name="choose_local_library",
                           command=self._choose_mod_library).pack(side="left", padx=(0, 8))
            self.apply_mod_button = ttk.Button(library_actions, text="本地 MOD → 草稿…", name="apply_local_mod",
                                                command=self._apply_local_mod)
            self.apply_mod_button.pack(side="left")
            self.import_mod_button = ttk.Button(library_actions, text="导入本地 MOD ZIP…", name="import_local_mod",
                                                command=self._import_local_mod)
            self.import_mod_button.pack(side="left", padx=(8, 0))
            if self.mod_library is None:
                self.apply_mod_button.state(["disabled"])
                self.import_mod_button.state(["disabled"])
            self.undo_mod_trial_button = ttk.Button(
                self, text="撤销本次 MOD 试用", command=self._undo_mod_trial,
            )
        if self.paired_root is not None:
            export_actions = ttk.Frame(self)
            export_actions.grid(row=12, columnspan=2, sticky="w", pady=(6, 0))
            self.export_mod_button = ttk.Button(export_actions, text="导出数据 MOD ZIP…", name="export_data_mod",
                                                command=self._export_mod)
            self.export_mod_button.pack(side="left")
            self.export_support_mod_button = ttk.Button(
                export_actions, text="导出含依赖的 MOD…", command=lambda: self._export_mod(choose_support=True),
            )
            self.export_support_mod_button.pack(side="left", padx=(8, 0))
            self.copy_mod_path_button = ttk.Button(
                export_actions, text="复制 MOD ZIP 路径", command=self._copy_mod_export_path,
            )
            self.copy_mod_reference_button = ttk.Button(
                export_actions, text="复制版本标识", command=self._copy_mod_export_reference,
            )
        if allow_library_choice or self.mod_library is not None:
            # Tk follows creation order: keep the established import-to-export tab sequence.
            self.preset_trial_button = ttk.Button(
                self, text="试用本地 MOD 预设…", name="try_local_mod_preset", command=self._apply_local_mod_preset,
            )
            self.preset_trial_button.grid(row=14, columnspan=2, sticky="w", pady=(6, 0))
            if self.mod_library is None:
                self.preset_trial_button.state(["disabled"])
            if self.paired_root is not None:
                self.retry_preset_button = ttk.Button(
                    self, text="重新核对上次预设…", name="retry_reviewed_preset",
                )
        if self.paired_root is not None or _authored_source_runner(self.godot, self.paired_root) is not None:
            self.authored_map_button = ttk.Button(
                self, text="用当前寻路/迷雾试玩自绘地图…",
                command=self._play_authored_map, name="play_authored_map",
            )
            if self.paired_root is not None:
                # Keep the details viewport usable in the compact window.
                align = "e" if hasattr(self, "preset_trial_button") else "w"
                self.authored_map_button.grid(row=14, columnspan=2, sticky=align, pady=(6, 0))
            else:
                self.authored_map_button.grid(row=15, columnspan=2, sticky="w", pady=(6, 0))
        if self.paired_root is None and hasattr(self, "authored_map_button"):
            self.copy_authored_args_button = ttk.Button(
                self, text="复制上次自绘试玩参数", command=self._copy_authored_args,
                state="disabled", name="copy_authored_args",
            )
            self.copy_authored_args_button.grid(row=16, columnspan=2, sticky="w", pady=(6, 0))
        self._last_authored_args = None
        self.save_button.state(["disabled"])
        if parent is None:
            self._new()
        else:
            self._load(parent)
        self.winfo_toplevel().protocol("WM_DELETE_WINDOW", self._request_close)
        if os.name == "nt":
            master.bind("<Control-Shift-KeyPress-E>", self._reveal_shared_folder, add="+")

    def _draft_state(self):
        terrain = self._terrain_id()
        station = self.relay_site.current() if terrain == compose.RELAY_TERRAIN else None
        return terrain, station, self.routes.get(), self.fog.get(), self.scout_names

    def _open_field_editor(self):
        if self._field_editor_factory is None:
            return
        if self._field_editor is not None and self._field_editor.winfo_exists():
            child = self._field_editor.winfo_toplevel()
            child.deiconify()
            child.lift()
            child.focus_set()
            return self._field_editor
        routes, fog = self.routes.get(), self.fog.get()
        try:
            self._field_editor = self._field_editor_factory(
                self.winfo_toplevel(), admit_local_path=compose._local_manifest,
                play_verified_board=self._play_editor_board,
                initial_options=(routes, "none" if fog == NO_FOG else fog),
                admit_new_path=lambda path: compose._ordinary_local_path(path, new_file=True),
            )
        except (OSError, ValueError, RuntimeError, tk.TclError):
            self.status.set("未能打开配套地图编辑器。请检查安装，当前组合没有改动。")
            return None
        return self._field_editor

    def _play_editor_board(self, cells, routes, fog, *, on_failed=None):
        # The editor has already re-read and matched its saved map. Only the
        # canonical cells, not the source filename, reach the paired Player.
        self._play_paired_board(cells.decode("ascii").replace("\n", ""), routes, fog)
        if on_failed is not None and self._draft_session is not None:
            self._field_failure = self._draft_session, on_failed

    def _request_close(self):
        window = self.winfo_toplevel()
        editor = self._field_editor
        if editor is not None and editor.winfo_exists() and not editor.confirm_close():
            return
        if self.parent_value is not None and self._draft_state() != self._clean_draft:
            if not messagebox.askokcancel("放弃未保存的改动？", "当前草稿尚未保存。确定放弃改动并关闭吗？",
                                          parent=window, default=messagebox.CANCEL):
                return
        window.destroy()

    def _make_details(self, master, preview_help):
        # Only textual context scrolls. The selectors and all action buttons
        # stay in the existing tab order and do not share its vertical budget.
        self.rowconfigure(8, weight=1)
        panel = ttk.Frame(self)
        panel.grid(row=8, columnspan=2, sticky="nsew", pady=(6, 8))
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(0, weight=1)
        self.detail_canvas = canvas = tk.Canvas(
            panel, width=1, height=115, borderwidth=0, highlightthickness=0, takefocus=False,
            background=ttk.Style(self).lookup("TFrame", "background"),
        )
        canvas.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(panel, orient="vertical", command=canvas.yview, takefocus=False)
        scroll.grid(row=0, column=1, sticky="ns", padx=(5, 0))
        canvas.configure(yscrollcommand=scroll.set)
        body = ttk.Frame(canvas)
        item = canvas.create_window(0, 0, anchor="nw", window=body)
        body.columnconfigure(0, weight=1)
        self.origin_label = ttk.Label(body, textvariable=self.parent_label)
        self.status_label = ttk.Label(body, textvariable=self.status, justify="left")
        self.preview_label = ttk.Label(body, textvariable=self.preview, justify="left")
        help_label = ttk.Label(body, text=preview_help, justify="left")
        self.copy_lineage_button = ttk.Button(
            body, name="copy_work_lineage", text="复制作品来源指纹", command=self._copy_lineage,
        )
        self.copy_changes_button = ttk.Button(
            body, name="copy_work_changes", text="复制草稿改动摘要", command=self._copy_work_changes,
        )
        component_sources = ttk.Button(
            body, name="component_sources", text="查看当前组件来源与许可…", command=self._show_component_sources,
        )
        self.reveal_work_output_button = ttk.Button(
            body, name="reveal_work_output", text="打开作品所在文件夹",
            command=self._reveal_shared_folder,
        )
        detail_labels = (self.origin_label, self.status_label, self.preview_label, help_label)

        def wrap_text(event):
            canvas.itemconfigure(item, width=event.width)
            width = max(1, event.width - 3)
            for label in detail_labels:
                if int(label.cget("wraplength") or 0) != width:
                    label.configure(wraplength=width)

        def resize_view(event):
            canvas.configure(scrollregion=(0, 0, event.width, event.height))
            # At its default window size show as much context as practical;
            # resizing a shorter window shrinks this row first, not actions.
            requested = min(180, body.winfo_reqheight())
            if int(canvas.cget("height")) != requested:
                canvas.configure(height=requested)

        def wheel(event):
            forward = event.num == 5 if event.num in (4, 5) else event.delta < 0
            canvas.yview_scroll(1 if forward else -1, "units")
            return "break"

        def page(direction):
            canvas.yview_scroll(direction, "pages")
            return "break"

        for row, label in zip((0, 1, 2, 6), detail_labels):
            label.grid(row=row, column=0, sticky="ew", pady=(0, 3 if row < 3 else 0))
        self.copy_lineage_button.grid(row=3, column=0, sticky="w", pady=(0, 4))
        self.copy_lineage_button.grid_remove()
        self.reveal_work_output_button.grid(row=3, column=0, sticky="e", pady=(0, 4))
        self.reveal_work_output_button.grid_remove()
        self.copy_changes_button.grid(row=4, column=0, sticky="w", pady=(0, 4))
        self.copy_changes_button.grid_remove()
        component_sources.grid(row=5, column=0, sticky="w", pady=(0, 4))
        for widget in (canvas, body, self.copy_lineage_button, self.copy_changes_button,
                       self.reveal_work_output_button, component_sources, *detail_labels):
            widget.bind("<MouseWheel>", wheel)
            widget.bind("<Button-4>", wheel)
            widget.bind("<Button-5>", wheel)
        master.bind("<Control-Prior>", lambda _event: page(-1), add="+")
        master.bind("<Control-Next>", lambda _event: page(1), add="+")
        canvas.bind("<Configure>", wrap_text)
        body.bind("<Configure>", resize_view)
        self.status.trace_add("write", lambda *_args: canvas.yview_moveto(0))

    def _show_component_sources(self):
        from tkinter.scrolledtext import ScrolledText

        parent = self.winfo_toplevel()
        window = tk.Toplevel(parent)
        window.title("当前组件来源与许可")
        window.transient(parent)
        details = ScrolledText(window, width=70, height=17, wrap="word", name="component_source_text")
        details.insert("1.0", _component_source_text(self.routes.get(), self.fog.get()))
        details.configure(state="disabled")
        details.pack(fill="both", expand=True, padx=12, pady=12)
        ttk.Button(window, text="关闭", command=window.destroy).pack(anchor="e", padx=12, pady=(0, 12))

    def _new(self):
        if self.parent_value is not None and self._draft_state() != self._clean_draft:
            if not messagebox.askokcancel("放弃未保存的改动？", "新建会替换当前草稿。确定放弃改动并新建吗？",
                                          parent=self.winfo_toplevel(), default=messagebox.CANCEL):
                return
        self._forget_mod_trial()
        self._forget_mod_export()
        self._clear_play_selection()
        self._forget_work_output()
        self._last_saved_recipe = None
        self._saved_playpoint = None
        try:
            selection = inspect_selection(compose.new_selection())
        except (OSError, ValueError) as exc:
            self.parent_path = self.parent_value = None
            self.active_package = self.import_origin = None
            self.copy_lineage_button.grid_remove()
            self.copy_changes_button.grid_remove()
            self.parent_label.set("未创建组合")
            self.save_button.state(["disabled"])
            self.status.set(f"无法新建组合：{exc}")
            return
        self._show_selection(selection, None, "新组合 · 无父文件")
        example = "也可以直接试玩双闸水道示例。" if self.paired_root is not None else ""
        self.status.set("选好组件后，可以保存为新文件。" + self._draft_preview_action() + example)

    def _new_sample_draft(self):
        if self.parent_value is not None and self._draft_state() != self._clean_draft:
            if not messagebox.askokcancel("放弃未保存的改动？", "以双闸示例新建会替换当前草稿。确定继续吗？",
                                          parent=self.winfo_toplevel(), default=messagebox.CANCEL):
                return
        try:
            # Same seed and terrain override as the fixed, non-saving Player sample.
            sample = compose.derive_child(compose._read_composition(DEFAULT_PARENT), terrain="canal_crossings")
            selection = inspect_selection(sample)
        except (OSError, ValueError, RecursionError):
            self.status.set("无法读取可信的双闸示例。当前草稿未改动。")
            return
        self._show_selection(selection, None, "双闸水道示例 · 新草稿")
        self.status.set("已从双闸示例新建可修改的草稿；没有保存或启动。" + self._draft_preview_action())

    def _open(self):
        # The factory is present only in a paired Creator. Keep the legacy
        # composition/ZIP picker usable without a field-editor implementation.
        field_supported = getattr(self, "_field_editor_factory", None) is not None
        filetypes = [("场地、组合或作品包" if field_supported else "组合或作品包",
                      ("*.json", "*" + share_assembly.SUFFIX)),
                     ("组合 JSON", "*.json"), ("MIRA 作品包", "*" + share_assembly.SUFFIX)]
        if field_supported:
            filetypes.insert(1, ("收到的场地作品", "*.mira-field.json"))
        path = filedialog.askopenfilename(parent=self, title="打开组合或作品包", filetypes=filetypes)
        if not path:
            return
        path = Path(path).absolute()
        if hasattr(self, "recover_package_button"):
            self._recoverable_package = None
            self.recover_package_button.pack_forget()
        if path.name.lower().endswith(".mira-field.json"):
            if not field_supported:
                self.status.set("打开场地作品需要带配套地图编辑器的 Creator。当前组合没有改动。")
                return
            editor = self._open_field_editor()
            if editor is not None:
                editor.open_board_path(path)
        elif path.name.lower().endswith(share_assembly.SUFFIX):
            self._open_package(path, confirm_replace=True)
        elif path.suffix.lower() == ".zip":
            self.status.set("这个 ZIP 不能从「打开组合或作品包」打开。"
                            "如果它是数据 MOD，请用「导入本地 MOD ZIP…」。")
        else:
            self._load(path, opened=True, confirm_replace=True)

    def _open_package(self, package, *, confirm_replace=False):
        folder = None
        try:
            folder = Path(tempfile.mkdtemp(prefix="mira-assembly-work-")).resolve()
            receipt = share_assembly.open_work(package, folder / "work")
            selection = receipt.composition
            owned = {selection: selection.lstat()}
            names = scout_names.attachment_for(selection)
            if names.is_file():
                owned[names] = names.lstat()
            self._imports[selection] = (folder, owned)
        except (OSError, ValueError, BadZipFile, RuntimeError, RecursionError) as exc:
            if folder is not None:
                try:
                    folder.rmdir()
                except OSError:
                    pass  # Never recursively remove files that were not ours to publish.
            message = open_problem("作品包", exc)
            if (confirm_replace and hasattr(self, "recover_package_button")
                    and isinstance(exc, compose.ComponentUnavailable)):
                self._recoverable_package = package
                self.recover_package_button.pack(side="left", padx=(5, 0))
                message += "\n如有可用的本地替换项，可使用「另存可用副本」。"
            self.status.set(message)
            return False
        if not self._load(selection, opened=True, package=package, receipt=receipt, confirm_replace=confirm_replace):
            self._discard_import(selection)
            return False
        return True

    def _derive_recovery_copy(self):
        package = self._recoverable_package
        if package is None:
            return
        try:
            offer = share_assembly.inspect_missing_component(package)
        except (OSError, ValueError, BadZipFile, RuntimeError, RecursionError) as exc:
            self.status.set(f"无法生成替换选项：{exc}。原包和当前草稿未改动。")
            return
        if not offer.replacements:
            self.status.set("没有能让作品完整运行的本地替换项。原包和当前草稿未改动。")
            return
        choice = RecoverPackageDialog(self, offer).result
        if choice not in offer.replacements:
            return
        stem = package.name[:-len(share_assembly.SUFFIX)]
        destination = filedialog.asksaveasfilename(
            parent=self, title="另存可用副本", initialdir=package.parent,
            initialfile=f"{stem}-本地副本{share_assembly.SUFFIX}",
            defaultextension=share_assembly.SUFFIX, confirmoverwrite=False,
            filetypes=[("MIRA 作品包", "*" + share_assembly.SUFFIX)],
        )
        if not destination:
            return
        try:
            output = share_assembly.derive_missing_component(
                package, destination, slot=offer.slot, replacement=choice,
                expected_source_sha256=offer.source_sha256,
            )
        except (OSError, ValueError, BadZipFile, RuntimeError, RecursionError) as exc:
            self.status.set(f"未另存副本：{exc}。原包和当前草稿未改动。")
            return
        # Opening this copy later goes through the existing dirty-draft guard.
        self.status.set(f"已另存副本：{output.name}。当前草稿未改动，未启动试玩。")

    def _discard_import(self, selection):
        folder, owned = self._imports.pop(selection)
        try:
            if folder.resolve() != folder or selection.parent.resolve() != selection.parent:
                return
        except OSError:
            return
        for path, attrs in owned.items():
            try:
                if os.path.samestat(attrs, path.lstat()):
                    path.unlink()
            except OSError:
                pass
        for path in (selection.parent, folder):
            try:
                path.rmdir()
            except OSError:
                pass

    def _close_imports(self, event):
        if event.widget is self:
            self._cancel_saved_preview_timer()
            if self._draft_session is not None:
                self._collect_draft_session(*self._draft_session, closing=True)
            active = (self._preview_import_path if self.preview_process is not None
                      and self.preview_process.poll() is None else None)
            for selection in tuple(self._imports):
                if selection != active:
                    self._discard_import(selection)

    def _load(self, path, *, opened=False, package=None, receipt=None, confirm_replace=False):
        try:
            selection = inspect(path)
        except (OSError, ValueError, RecursionError) as exc:
            self.status.set(open_problem("组合", exc))
            return False
        names, invalid_names = load_display_names(path)
        if confirm_replace and self.parent_value is not None and self._draft_state() != self._clean_draft:
            if not messagebox.askokcancel("放弃未保存的改动？", "打开其他作品会替换当前草稿。确定放弃改动并打开吗？",
                                          parent=self.winfo_toplevel(), default=messagebox.CANCEL):
                self.status.set("已取消打开，当前草稿保留。")
                return False
        title = f"共享作品 · {package.name}" if package else f"{'已有组合' if opened else '默认模板'} · {path.name}"
        self._show_selection(selection, path, title, names=names)
        if opened:
            self._remember_saved(path, self.parent_value, names)
            self.import_origin, self.active_package = receipt, package
            if receipt:
                # The source belongs to the opened work, not to the latest action message.
                self.parent_label.set(title + "\n" + self._receipt_hint())
                self.copy_lineage_button.grid()
                self.save_button.configure(text="另存作品包…")
                title = "共享作品已打开，可直接试玩。" if self.preview_configured else "共享作品已打开。"
                self.status.set(title + "改动请另存，原包不变。")
            elif self.preview_configured:
                self.status.set("姓名附件无效，试玩将忽略它；原件未改。"
                                if invalid_names else "原件已打开，可直接试玩。想改就另存自己的副本。")
            else:
                self.status.set("姓名附件无效；改动后另存不会复制该附件。"
                                if invalid_names else "原件已打开。想改就另存自己的副本。")
        return True

    def _receipt_hint(self):
        receipt = self.import_origin
        declared = receipt.declared_upstream[:12] if receipt.declared_upstream else "未声明"
        return f"本包指纹：{receipt.fingerprint[:12]} · 上游自述：{declared}"

    def _copy_lineage(self):
        receipt = self.import_origin
        if receipt is None:
            return
        # Only the receipt already computed at open; no paths, account names,
        # lookups or implication that the declared upstream claimed authorship.
        lines = [f"work_sha256={receipt.fingerprint}"]
        if receipt.declared_upstream:
            lines.append(f"declared_parent_sha256={receipt.declared_upstream}")
        try:
            self.clipboard_clear()
            self.clipboard_append("\n".join(lines))
        except tk.TclError:
            self.status.set("无法复制作品来源指纹。")
        else:
            self.status.set("已复制已打开作品的完整指纹。上游如有列出，是作品包的自述，不是签名。")

    def _relative_work_changes(self):
        if self.import_origin is None or self.parent_value is None:
            return ""
        terrain = self._terrain_id()
        has_relay = terrain == compose.RELAY_TERRAIN
        site = self.relay_site.current()
        if terrain is None or (has_relay and site < 0):
            return ""
        route, fog = self.routes.get(), self.fog.get()
        effects = player_changes(self.parent_value, terrain, None if fog == NO_FOG else fog,
                                 compose.RELAY_SITES[site] if has_relay else None)
        return "；".join(part for part in (route_player_change(self.parent_value["routes"], route), effects) if part)

    def _copy_work_changes(self):
        changes = self._relative_work_changes()
        if not changes:
            return
        try:
            self.clipboard_clear()
            self.clipboard_append(f"草稿玩法改动（相对当前打开的作品，尚未保存）：{changes}")
        except tk.TclError:
            self.status.set("无法复制草稿改动摘要。")
        else:
            self.status.set("已复制草稿玩法改动，可作为分享说明。没有保存或发送作品。")

    def _show_selection(self, selection, path, label, *, names=()):
        # Switch save format only after a new selection has been validated.
        self._forget_work_output()
        self._forget_mod_trial()
        self._forget_mod_export()
        self.active_package = self.import_origin = None
        self.copy_lineage_button.grid_remove()
        self._last_saved_recipe = None
        self._saved_playpoint = None
        value, routes, fog, terrain = selection
        self.parent_path, self.parent_value = path, value
        self.scout_names = self.parent_names = names
        self.parent_label.set(label)
        self.save_button.configure(text="保存新组合…" if path is None else "另存为新组合…")
        self._terrain_ids = terrain
        self.terrain.configure(values=tuple(TERRAIN_TITLES.get(provider, provider) for provider in terrain))
        self.terrain.current(terrain.index(value["terrain"]))
        self.relay_site.current(compose.RELAY_SITES.index(value.get("relay_site", "east_relay")))
        self.routes.configure(values=routes)
        self.fog.configure(values=fog)
        self.routes.set(value["routes"])
        self.fog.set(value["fog"] if value["fog"] is not None else NO_FOG)
        self._preview()
        self._clean_draft = self._draft_state()
        self.status.set("")
        self.save_button.state(["!disabled"])

    def _edit_names(self):
        if self.parent_value is None:
            return
        dialog = ScoutNameDialog(self, self.scout_names)
        if dialog.result is None or dialog.result == self.scout_names:
            return
        self.scout_names = dialog.result
        self._preview()
        if self.saved_preview is not None:
            self.status.set(self._saved_work_unchanged_hint())
            return
        save_hint = "保存为新组合可保留姓名。" if self.parent_path is None else "另存自己的副本可保留姓名，原件不变。"
        self.status.set("姓名只改显示。" + save_hint + self._draft_preview_action())

    def _draft_preview_action(self):
        return "可点「试玩草稿（不保存进度）」，无需另存。" if self.preview_configured else ""

    def _remember_saved(self, path, selection, names):
        self._forget_mod_trial()
        self.saved_preview = (path, selection)
        self._last_saved_recipe = path
        self._saved_playpoint = (path, selection, names)
        self.saved_names = names
        self._clean_draft = self._draft_state()
        self.share_button.state(["!disabled"])
        if self.preview_configured:
            self.play_button.state(["!disabled"])

    def _clear_play_selection(self):
        self.saved_preview = None
        self.saved_names = ()
        self.play_button.state(["disabled"])
        self.share_button.state(["disabled"])

    def _terrain_id(self):
        index = self.terrain.current()
        return self._terrain_ids[index] if index >= 0 else None

    def _saved_work_unchanged_hint(self):
        actions = "可试玩或分享。" if self.preview_configured else "可分享。"
        label = "打开时的作品" if self.import_origin is not None else "已保存的组合"
        return f"已恢复到{label}，无需另存。" + actions

    def _preview(self, _event=None):
        if self.mod_trial is not None and not self._matches_mod_trial():
            self._forget_mod_trial()
        self._clear_play_selection()
        restored = self._saved_playpoint is not None and self._draft_state() == self._clean_draft
        if restored:
            # A saved local copy may differ from the originally opened parent.
            # The ordinary Play/Share entry points revalidate this exact copy.
            self._remember_saved(*self._saved_playpoint)
        if _event is not None and restored:
            self.status.set(self._saved_work_unchanged_hint())
        elif _event is not None:
            save_hint = "保存为新组合。" if self.parent_path is None else "可另存自己的副本，原件不变。"
            self.status.set("改动未保存。" + save_hint + self._draft_preview_action())
        has_relay = self._terrain_id() == compose.RELAY_TERRAIN
        if has_relay:
            self.site_label.grid()
            self.relay_site.grid()
        else:
            self.site_label.grid_remove()
            self.relay_site.grid_remove()
        changes = self._relative_work_changes()
        if changes:
            self.copy_changes_button.grid()
        else:
            self.copy_changes_button.grid_remove()
        value = self.parent_value
        if value is not None:
            role = "继承" if self.parent_path is not None else "固定组件"
            split = has_relay and self.relay_site.get() == "分站值守"
            map_hint = ("两道水道各有一个闸口；让每站各留一人。" if split
                        else TERRAIN_PLAY_HINTS.get(self._terrain_id()))
            route, fog = self.routes.get(), self.fog.get()
            self.preview.set(
                f"{role}：指挥 {value['orders']}、快照 {value['snapshot']}\n"
                f"新组合：地图 {self.terrain.get()}、寻路 {route}、迷雾 {fog}"
                f"\n寻路：{ROUTE_COMPONENT_DETAILS.get(route, route)}"
                f"\n迷雾：{FOG_COMPONENT_DETAILS.get(fog, fog)}"
                + (f"\n{map_hint}" if map_hint else "")
                + (f"\n任务：{self.relay_site.get()}" if has_relay else "")
                + ("（每站各一人）" if split else "")
                + (f"\n姓名：{' / '.join(self.scout_names)}" if self.scout_names else "")
                + (f"\n相对原作：{changes}" if changes else "")
            )

    def _draft_selection(self):
        terrain = self._terrain_id()
        if terrain is None:
            raise ValueError("请选择地图。")
        relay_site = None
        if terrain == compose.RELAY_TERRAIN:
            site_index = self.relay_site.current()
            if site_index < 0:
                raise ValueError("请选择任务中继站。")
            chosen = compose.RELAY_SITES[site_index]
            # Using the unchanged default from v1 does not silently migrate a file or save identity.
            if chosen != "east_relay" or self.parent_value["schema"] == 2:
                relay_site = chosen
        routes, fog = self.routes.get(), self.fog.get()
        return compose.derive_child(
            self.parent_value, terrain=terrain, routes=routes,
            fog="none" if fog == NO_FOG else fog, relay_site=relay_site,
        )

    @staticmethod
    def _mod_adapter():
        prefix = f"{__package__}." if __package__ else ""
        return import_module(prefix + "assembly_mod_profile")

    def _choose_mod_library(self):
        path = filedialog.askdirectory(parent=self, title="选择本地 MOD 库",
                                       initialdir=self.mod_library or Path.cwd(), mustexist=True)
        if not path:
            return
        try:
            library = self._mod_adapter().private_library(Path(path))
        except (ImportError, OSError, ValueError, RuntimeError) as exc:
            self.status.set(f"未选择本地 MOD 库：{exc}")
            return
        self.mod_library = library
        self.apply_mod_button.state(["!disabled"])
        self.import_mod_button.state(["!disabled"])
        self.preset_trial_button.state(["!disabled"])
        self.status.set(f"已选本地 MOD 库：{library.name}。仅本次会话使用，不会启用 MOD。")

    def _import_local_mod(self):
        if self.mod_library is None:
            return
        path = filedialog.askopenfilename(parent=self, title="导入本地 Assembly MOD ZIP",
                                          filetypes=[("MOD ZIP", "*.zip")])
        if not path:
            return
        path = Path(path)
        if path.name.lower().endswith(share_assembly.SUFFIX):
            self.status.set("这个文件名是作品包格式。请用「打开组合或作品包…」，"
                            "不要用「导入本地 MOD ZIP…」。")
            return
        adapter = None
        try:
            adapter = self._mod_adapter()
            selected = adapter.import_assembly_mod(path, self.mod_library)
        except BadZipFile:
            self.status.set("未导入本地 MOD：文件不是可读取的 ZIP，或 ZIP 已损坏。")
            return
        except (ImportError, OSError, ValueError, KeyError, RuntimeError, RecursionError) as exc:
            if adapter is not None and isinstance(exc, adapter.NonAssemblyContentError):
                self._guide_non_assembly_mod(importing=True)
            else:
                self.status.set(f"未导入本地 MOD：{exc}")
            return
        self.status.set(f"已导入 {selected.mod_id} · 版本 {selected.version} · {selected.sha256[:12]}。"
                        "未启用，未修改草稿。")

    def _guide_non_assembly_mod(self, *, importing=False):
        outcome = "未导入或加载，当前草稿未改。" if importing else "未加载或启动，当前草稿未改。"
        self.status.set("数据校验通过，但没有 Assembly 组装选项。请回 MIRA「本地 MOD 库」管理，"
                        "按发布者说明在适用的游戏中使用。" + outcome)

    def _apply_local_mod(self):
        if self.mod_library is None or self.parent_value is None:
            return
        try:
            from mods.profile import DependencyNotSelected

            library = self._mod_adapter()
            choices = library.imported_choices(self.mod_library)
            if not choices:
                self.status.set("没有可用的组装 MOD。可点「导入本地 MOD ZIP…」。")
                return
            def inspect_choice(choice, dependency=None):
                draft = self._draft_selection()
                updated = library.apply_imported_choice(
                    self.mod_library, mod_id=choice.mod_id, version=choice.version,
                    sha256=choice.sha256, draft=draft,
                    **({"dependency": dependency} if dependency is not None else {}),
                )
                route = updated["routes"]
                fog = NO_FOG if updated["fog"] is None else updated["fog"]
                if route not in self.routes["values"] or fog not in self.fog["values"]:
                    raise ValueError("这个版本的组装实验不支持该组件。")
                return draft, updated

            def preview_choice(choice):
                try:
                    return mod_player_changes(*inspect_choice(choice))
                except DependencyNotSelected as error:
                    return dependency_hint(error)

            selected = LocalModDialog(self, choices, preview_choice).result
            if selected is None:
                return
            # Do not treat the read-only preview as approval or cache validation.
            try:
                _, updated = inspect_choice(selected)
            except DependencyNotSelected as error:
                available = library.dependency_choices(self.mod_library, selected)
                if not available:
                    self.status.set("未应用：" + dependency_hint(error)
                                    + "当前没有可试用的单层支持包；不支持嵌套依赖或第二套组装选项。")

                def receive_support(dialog):
                    path = filedialog.askopenfilename(
                        parent=dialog, title=f"导入依赖 {error.dependency_id} · 版本 {error.version}",
                        filetypes=[("MOD ZIP", "*.zip")],
                    )
                    if not path:
                        return None
                    return library.import_support_zip(Path(path), self.mod_library, selected)

                support = LocalModDialog(
                    self, available,
                    lambda choice: mod_player_changes(*inspect_choice(selected, choice)),
                    choose_dependency=True, receive_support=receive_support,
                ).result
                if support is None:
                    return
                # Re-read both exact records after the user confirms the secondary picker.
                _, updated = inspect_choice(selected, support)
            route = updated["routes"]
            fog = NO_FOG if updated["fog"] is None else updated["fog"]
        except (ImportError, OSError, ValueError, RuntimeError, KeyError, RecursionError) as exc:
            self.status.set(f"未应用本地 MOD：{exc}")
            return
        self._apply_mod_trial_options(route, fog)

    def _apply_local_mod_preset(self, *, retry=None):
        button = getattr(self, "retry_preset_button", None)
        if button is not None:
            button.grid_remove()
            button.configure(command="")
        if self.mod_library is None or self.parent_value is None:
            return
        expected = None
        if retry is None:
            path = filedialog.askopenfilename(parent=self, title="试用本地 MOD 预设",
                                              filetypes=[("MOD 预设 JSON", "*.json")])
            if not path:
                return
            preset = Path(path)
        else:
            preset, expected = retry
        adapter = None
        try:
            adapter = self._mod_adapter()
            draft = self._draft_selection()
            names = self.scout_names
            paired = self.paired_root is not None and self.preview_configured
            reviewed = adapter.snapshot_preset_trial(self.mod_library, preset, draft, names)
            if expected is not None and reviewed != expected:
                self.status.set("上次的预设、所选 MOD 或草稿已变化。请重新选择预设核对；未启动试玩。")
                return
            updated, choices = json.loads(reviewed.trial_bytes), reviewed.choices
            route = updated["routes"]
            fog = NO_FOG if updated["fog"] is None else updated["fog"]
            if route not in self.routes["values"] or fog not in self.fog["values"]:
                raise ValueError("这个版本的组装实验不支持该组件。")
            same = route == self.routes.get() and fog == self.fog.get()
            if paired:
                pins = "\n".join(f"{choice.mod_id} · 版本 {choice.version}\nSHA-256：{choice.sha256}"
                                 for choice in choices)
                action = PresetActionDialog(self.winfo_toplevel(),
                    f"寻路：{ROUTE_COMPONENT_DETAILS[route]}\n战争迷雾：{FOG_EFFECTS[updated['fog']]}\n\n"
                    f"{pins}\n\n"
                    "只应用到草稿不会启动游戏。临时试玩只开配套播放器，不改草稿或读写进度。"
                    "\n两个选项都不会启用 MOD 或改原预设。",
                    can_apply=not same).result
                if action not in ("apply", "play"):
                    return
            else:
                if same:
                    self.status.set("这个预设与当前草稿的选项相同。")
                    return
                if not messagebox.askokcancel("只改当前草稿？",
                                              mod_player_changes(draft, updated) + "\n不启用 MOD、不保存、不启动试玩。",
                                              parent=self.winfo_toplevel(), default=messagebox.CANCEL):
                    return
                action = "apply"
            if action == "play" and self._preview_running():
                self.status.set("请先关闭当前试玩，再临时试玩这份预设。")
                return
            verified = adapter.confirm_preset_trial(
                self.mod_library, preset, self._draft_selection(), self.scout_names, reviewed)
            if action == "play":
                self._start_volatile_preview(verified, reviewed.scout_names)
                started = "已启动预设的临时试玩。不读写原进度，不会保存或修改草稿。"
                self.status.set(started)
                self._field_failure = (
                    self._draft_session,
                    lambda code: self._report_preset_exit(started, code, retry=(preset, reviewed)),
                )
                return
        except FileNotFoundError as exc:
            # Reuse the desktop's exact-pin review only on the failure path.
            try:
                missing = adapter.review_library_preset(self.mod_library, preset)["missing"] if adapter else []
            except (OSError, ValueError, KeyError, RuntimeError, RecursionError):
                missing = []
            if missing:
                self._offer_missing_preset_pin(missing)
            else:
                self.status.set(f"未试用本地预设：{exc}。")
            return
        except (ImportError, OSError, ValueError, KeyError, RuntimeError, RecursionError) as exc:
            if adapter is not None and isinstance(exc, adapter.profile.DependencyNotSelected):
                self.status.set(f"这份预设没有启用依赖 {exc.dependency_id} 版本 {exc.version}。"
                                "请回 MIRA「本地 MOD 库」核对并另存修正后的预设。草稿和已保存的组合未改。")
            elif adapter is not None and isinstance(exc, adapter.profile.DependencyVersionMismatch):
                self.status.set(f"{exc.module_id} 需要 {exc.dependency_id} 版本 {exc.required_version}，"
                                f"预设选择了版本 {exc.selected_version}。"
                                "请回 MIRA「本地 MOD 库」选择所需版本并另存。草稿和已保存的组合未改。")
            elif adapter is not None and isinstance(exc, adapter.AssemblyPresetInactiveError):
                self.status.set("这份预设的 MOD 全部停用。保持这些停用状态，当前草稿未改、未保存，也未启动试玩。")
            elif adapter is not None and isinstance(exc, adapter.NonAssemblyContentError):
                self._guide_non_assembly_mod()
            elif adapter is not None and isinstance(exc, adapter.AssemblyPresetScopeError):
                self.status.set(f"本地 MOD 已齐，但这份预设不能用于组装实验：{exc}。"
                                "请在 MOD 库另导出一份只选一套组装选项及其依赖的预设。当前草稿未改。")
            else:
                self.status.set(f"未试用本地预设：{exc}。请先导入预设所指定的确切 MOD。")
            return
        self._apply_mod_trial_options(route, fog)

    def _report_preset_exit(self, started, exit_code, *, retry=None):
        if self.status.get() != started:
            return
        self.status.set(f"预设的临时试玩异常退出（{exit_code}）。原草稿和进度未改，可重试。")
        button = getattr(self, "retry_preset_button", None)
        if button is not None and retry is not None:
            button.configure(command=lambda: self._apply_local_mod_preset(retry=retry))
            button.grid(row=15, columnspan=2, sticky="w", pady=(6, 0))

    def _offer_missing_preset_pin(self, missing):
        pin = missing[0]
        reference = f"{pin['id']} · 版本 {pin['version']}\nSHA-256: {pin['sha256']}"
        self.status.set(f"未试用本地预设：缺少 {len(missing)} 个精确 MOD。先补齐 {pin['id']} 后再试。")
        if messagebox.askyesno("缺少预设要求的 MOD",
                               f"还缺 {len(missing)} 个。是否复制下面这项的精确标识，方便向作者索取？\n\n{reference}",
                               parent=self.winfo_toplevel(), default=messagebox.NO):
            try:
                self.clipboard_clear()
                self.clipboard_append(reference)
            except tk.TclError:
                self.status.set("无法复制。可重新选择预设查看精确标识。当前草稿未改。")
            else:
                self.status.set(f"已复制 {pin['id']} 的精确标识。当前草稿未改。")

    def _apply_mod_trial_options(self, route, fog):
        previous_save = self.saved_preview, self.saved_names
        changes = [(widget, widget.get(), after) for widget, after in ((self.routes, route), (self.fog, fog))
                   if widget.get() != after]
        self._forget_mod_trial()
        if not changes:
            self.status.set("这个 MOD 与当前草稿的选项相同。")
            return
        for widget, _previous, after in changes:
            widget.set(after)
        self._preview()
        self.mod_trial = changes, previous_save
        self.undo_mod_trial_button.grid(row=13, columnspan=2, sticky="w", pady=(6, 0))
        self.status.set("已应用到草稿，尚未保存或启用 MOD。" + self._mod_draft_preview_hint())

    def _mod_draft_preview_hint(self):
        if self.preview_configured:
            return self._draft_preview_action()
        return "此工具未配置试玩；可先另存，再用组装实验试玩。"

    def _matches_mod_trial(self):
        return all(widget.get() == after for widget, _previous, after in self.mod_trial[0])

    def _forget_mod_trial(self):
        self.mod_trial = None
        if hasattr(self, "undo_mod_trial_button"):
            self.undo_mod_trial_button.grid_remove()

    def _undo_mod_trial(self):
        if self.mod_trial is None:
            return
        if not self._matches_mod_trial():
            self._forget_mod_trial()
            self.status.set("试用的选项已手动修改，未撤销。")
            return
        changes, (saved, names) = self.mod_trial
        self._forget_mod_trial()
        for widget, previous, _after in changes:
            widget.set(previous)
        self._preview()
        if saved is not None and self._draft_selection() == saved[1] and self.scout_names == names:
            self._remember_saved(*saved, names)
            self.status.set("已撤销本次试用，可试玩此前已保存的组合。")
        else:
            self.status.set("已撤销本次试用，其他草稿改动保留。" + self._mod_draft_preview_hint())

    def _work_output_directory(self, recipe):
        # Received recipes are extracted for playback; the archive is the user's file.
        source = self.active_package if self.import_origin is not None else recipe
        if source is None:
            return None
        try:
            return str(source.parent) if source.parent.is_dir() else None
        except OSError:
            return None

    def _save(self):
        if self.parent_value is None:
            return
        packaged = self.import_origin is not None
        # Editing disables saved Play/Share but does not move the user's work.
        recipe = self._last_saved_recipe or self.parent_path
        initialdir = self._work_output_directory(recipe)
        if packaged:
            suggested_name = "my-work" + share_assembly.SUFFIX
            if self.active_package is not None:
                stem = self.active_package.name[:-len(share_assembly.SUFFIX)]
                suggested_name = f"{stem}-改编{share_assembly.SUFFIX}"
            path = filedialog.asksaveasfilename(
                parent=self, title="另存作品包", initialfile=suggested_name, initialdir=initialdir,
                defaultextension=share_assembly.SUFFIX, confirmoverwrite=False,
                filetypes=[("MIRA 作品包", "*" + share_assembly.SUFFIX)],
            )
        else:
            path = filedialog.asksaveasfilename(
                parent=self, title="另存新组合", initialfile="my-composition.json", initialdir=initialdir,
                defaultextension=".json", filetypes=[("组合 JSON", "*.json")], confirmoverwrite=False,
            )
        if not path:
            return
        if self.parent_path is not None:
            try:
                if compose._read_composition(self.parent_path) != self.parent_value:
                    self.status.set("父组合已变化。请重新选择它并确认预览后再保存。")
                    return
            except (OSError, ValueError) as exc:
                self.status.set(f"父组合无法读取：{exc}")
                return
        destination = Path(path).absolute()
        if not packaged and destination.suffix.lower() != ".json":
            self.status.set("请使用 .json 扩展名。")
            return
        try:
            next_value = self._draft_selection()
        except ValueError as exc:
            self.status.set(str(exc))
            return
        if packaged:
            self._save_package(destination, next_value)
            return
        error = save_new_selection(destination, next_value, names=self.scout_names)
        if error:
            self.status.set(f"未保存：{error}")
        else:
            message = "新组合已保存" if self.parent_path is None else "你的副本已另存"
            action = "可试玩；要分享请点「分享作品…」。" if self.preview_configured else "要分享请点「分享作品…」。"
            if self.scout_names:
                action += "单发 JSON 不含姓名。"
            self.status.set(f"{message}：{destination.name}。{action}")
            self._remember_saved(destination, next_value, self.scout_names)

    def _save_package(self, destination, value):
        try:
            with tempfile.TemporaryDirectory(prefix="mira-assembly-save-") as folder:
                draft = Path(folder) / share_assembly.RECIPE
                error = save_new_selection(draft, value, names=self.scout_names)
                if error:
                    raise ValueError(error)
                share_assembly.pack(draft, destination, direct_upstream=self.import_origin.fingerprint)
        except (OSError, ValueError, BadZipFile, RuntimeError, RecursionError) as exc:
            self.status.set(f"未保存作品包：{exc}")
            return
        self._forget_mod_trial()
        if self._open_package(destination):
            hint = self._remember_work_output(destination)
            self.status.set(f"你的作品包已另存：{destination.name}。只需分享这一个文件。{hint}未启动试玩。")
        else:
            self.status.set(f"作品包已另存：{destination.name}。请重新打开它。")

    def _export_mod(self, *, choose_support=False):
        self._forget_mod_export()
        if self.parent_value is None:
            return
        try:
            draft = self._draft_selection()
        except ValueError as exc:
            self.status.set(f"未导出：{exc}")
            return
        delta = {key: draft[key] for key in ("routes", "fog") if draft[key] != self.parent_value[key]}
        if not delta:
            non_mod_change = (self.scout_names != self.parent_names
                              or draft["terrain"] != self.parent_value["terrain"]
                              or draft.get("relay_site", "east_relay")
                              != self.parent_value.get("relay_site", "east_relay"))
            self.status.set("没有寻路或迷雾改动。地图、任务、姓名请用「分享作品…」。" if non_mod_change
                            else "没有可导出的改动。请先修改寻路或迷雾。")
            return
        summary = "、".join(
            ("寻路：" + value) if key == "routes" else ("迷雾：" + FOG_EFFECTS[value])
            for key, value in delta.items()
        )
        title = "导出数据 MOD ZIP"
        support_path = support = None
        extra = ""
        if choose_support:
            selected = filedialog.askopenfilename(
                parent=self, title="选择已有的简单数据支持 ZIP",
                filetypes=[("MOD ZIP", "*.zip")],
            )
            if not selected:
                self.status.set("已取消导出，未写入 ZIP。")
                return
            support_path = Path(selected).absolute()
            try:
                support = self._mod_adapter().verify_support_zip(support_path)
            except BadZipFile:
                self.status.set("未导出：支持文件不是可读取的 ZIP，或已损坏。")
                return
            except (OSError, ValueError, RuntimeError, KeyError) as error:
                self.status.set(f"未导出：{error}")
                return
            extra = (f"需要 {support.mod_id} 版本 {support.version}（不锁指纹，不代表签名）。\n"
                     "请一起发送这份原支持 ZIP；不会导入或启用它。\n")
        mod_id = ModExportIDDialog(
            self, title, f"相对打开或新建的组合，只导出：{summary}。\n"
                         "无需先保存；地图、任务和姓名请用作品包分享。\n"
                         + extra + "请输入 MOD ID（如 studio.my_rules）：",
            support_id=support.mod_id if support is not None else None,
        ).result
        if mod_id is None:
            self.status.set("已取消导出，未写入 ZIP。")
            return
        version = simpledialog.askinteger(title, "请输入版本（正整数）：", initialvalue=1,
                                          minvalue=1, parent=self)
        if version is None:
            self.status.set("已取消导出，未写入 ZIP。")
            return
        path = filedialog.asksaveasfilename(
            parent=self, title=title, initialfile="assembly-mod.zip", defaultextension=".zip",
            filetypes=[("MOD ZIP", "*.zip")], confirmoverwrite=False,
        )
        if not path:
            self.status.set("已取消导出，未写入 ZIP。")
            return
        destination = Path(path).absolute()
        try:
            arguments = {"support_zip": support_path, "expected_support": support} if support is not None else {}
            exported = self._mod_adapter().export_assembly_mod(destination, mod_id.strip(), version, delta, **arguments)
        except FileExistsError:
            self.status.set("文件已存在，未覆盖。请换一个文件名。")
        except (BadZipFile, OSError, ValueError, RuntimeError) as exc:
            self.status.set(f"未导出：{exc}")
        else:
            message = f"已导出数据 MOD：{destination.name}。未保存组合、未启用或发布。"
            if support is not None:
                message += f" 请一并发送原支持 ZIP：{support_path.name}。"
            self.status.set(message)
            try:
                self.last_mod_export = (destination, self._mod_export_stamp(destination),
                                        self._mod_export_reference(exported))
            except OSError:
                self.status.set(f"已导出 {destination.name}，但无法读取本机路径。")
            else:
                self.copy_mod_path_button.pack(side="left", padx=(8, 0))
                self.copy_mod_reference_button.pack(side="left", padx=(6, 0))

    @staticmethod
    def _mod_export_stamp(path):
        file = path.lstat()
        if not stat.S_ISREG(file.st_mode) or getattr(file, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise OSError("Not a local regular file")
        return file.st_dev, file.st_ino, file.st_size, file.st_mtime_ns

    @staticmethod
    def _mod_export_reference(record):
        return record["id"], record["version"], record["sha256"]

    def _forget_mod_export(self):
        self.last_mod_export = None
        if hasattr(self, "copy_mod_path_button"):
            self.copy_mod_path_button.pack_forget()
            self.copy_mod_reference_button.pack_forget()

    def _copy_mod_export_path(self):
        if self.last_mod_export is None:
            return
        path, stamp, _ = self.last_mod_export
        try:
            unchanged = self._mod_export_stamp(path) == stamp
        except OSError:
            unchanged = False
        if not unchanged:
            self._forget_mod_export()
            self.status.set("上次导出的 ZIP 已移动、删除或变化。未复制路径。")
            return
        try:
            self.clipboard_clear()
            self.clipboard_append(str(path))
        except tk.TclError:
            self.status.set("无法复制本机路径。请使用导出时选择的位置。")
        else:
            self.status.set("已复制本机路径。发给别人时，请发送 ZIP 文件本身。")

    def _copy_mod_export_reference(self):
        if self.last_mod_export is None:
            return
        path, stamp, expected = self.last_mod_export
        try:
            unchanged = (self._mod_export_stamp(path) == stamp
                         and self._mod_export_reference(self._mod_adapter().verify_package(path)) == expected
                         and self._mod_export_stamp(path) == stamp)
        except (BadZipFile, OSError, ValueError, RuntimeError, KeyError, RecursionError):
            unchanged = False
        if not unchanged:
            self._forget_mod_export()
            self.status.set("这次导出的 ZIP 已移动、删除或变化。未复制版本标识。")
            return
        mod_id, version, digest = expected
        try:
            self.clipboard_clear()
            self.clipboard_append(f"id={mod_id}\nversion={version}\nsha256={digest}")
        except tk.TclError:
            self.status.set("无法复制版本标识。")
        else:
            self.status.set("已复制版本和完整清单 SHA-256。给朋友安装时仍需发送 ZIP 文件。")

    def _share(self):
        if self.saved_preview is None:
            return
        path, expected = self.saved_preview
        suggested_name = f"{path.stem}{share_assembly.SUFFIX}"
        if self.active_package is not None and self.import_origin is not None:
            # The imported recipe always has a generic temporary filename.
            stem = self.active_package.name[:-len(share_assembly.SUFFIX)]
            suggested_name = f"{stem}-副本{share_assembly.SUFFIX}"
        destination = filedialog.asksaveasfilename(
            parent=self, title="分享作品为一个文件", initialfile=suggested_name,
            initialdir=self._work_output_directory(path),
            defaultextension=share_assembly.SUFFIX, confirmoverwrite=False,
            filetypes=[("MIRA 作品包", "*" + share_assembly.SUFFIX)],
        )
        if not destination:
            return
        try:
            if self.active_package is not None and self.import_origin is not None:
                package = share_assembly.copy_work(self.active_package, Path(destination).absolute(),
                                                   fingerprint=self.import_origin.fingerprint)
            else:
                package = share_assembly.pack(path, Path(destination).absolute(),
                                              expected=(expected, self.saved_names))
        except (OSError, ValueError, BadZipFile, RuntimeError, RecursionError) as exc:
            self.status.set(f"未生成作品包：{exc}")
        else:
            hint = self._remember_work_output(package)
            self.status.set(f"已生成作品包：{package.name}。只需分享这一个文件。{hint}")

    def _forget_work_output(self):
        self._shared_result = None
        self.reveal_work_output_button.grid_remove()

    def _remember_work_output(self, package):
        self._forget_work_output()
        if os.name != "nt":
            return ""
        try:
            self._shared_result = (package, package.lstat())
        except OSError:
            return ""
        self.reveal_work_output_button.grid()
        return "点击「打开作品所在文件夹」或按 Ctrl+Shift+E 可找到它。"

    def _reveal_shared_folder(self, _event=None):
        if self._shared_result is None:
            return "break"
        if __package__:
            from .creator_shared_folder import reveal_shared_folder
        else:
            from creator_shared_folder import reveal_shared_folder
        try:
            reveal_shared_folder(*self._shared_result)
        except (OSError, ValueError):
            self.status.set("未打开文件夹。请确认作品包仍在刚才分享的位置。")
        else:
            self.status.set("已打开作品包所在文件夹。没有打开或发送作品。")
        return "break"

    def _preview_running(self):
        if self.preview_process is not None and self.preview_process.poll() is None:
            self.status.set("试玩已在运行。关闭该窗口后再开始另一次试玩。")
            return True
        return False

    def _start_preview(self, args, selection=None):
        self.preview_process = subprocess.Popen(
            args, cwd=Path(args[0]).parent if self.paired_root else compose.DEMO, shell=False,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        self._preview_import_path = selection

    def _on_draft_timer(self, process, selection):
        self._draft_timer = None
        self._collect_draft_session(process, selection)

    def _collect_draft_session(self, process, selection, *, closing=False):
        if self._draft_session != (process, selection):
            return
        if self._draft_timer is not None:
            self.after_cancel(self._draft_timer)
            self._draft_timer = None
        exit_code = process.poll()
        if exit_code is None:
            if not closing:
                self._draft_timer = self.after(120, self._on_draft_timer, process, selection)
                return
            try:
                # Only the volatile child we started via the explicit draft action.
                process.terminate()
                process.wait(timeout=2)
            except (OSError, subprocess.TimeoutExpired):
                return  # Leave its files intact if it is still using them.
        self._draft_session = None
        if self.preview_process is process:
            self._preview_import_path = None
        self._discard_import(selection)
        if self._field_failure is not None and self._field_failure[0] == (process, selection):
            _, notify = self._field_failure
            self._field_failure = None
            if not closing and exit_code:
                notify(exit_code)

    def _play_draft(self):
        if not self.preview_configured or self.parent_value is None or self._preview_running():
            return
        try:
            self._start_volatile_preview(self._draft_selection(), self.scout_names)
        except (OSError, ValueError) as error:
            self.status.set(f"未启动草稿试玩：{error}")
        else:
            self.status.set("已启动临时试玩。不读写原进度，不会保存或修改草稿。")

    def _start_volatile_preview(self, value, names=(), *, board=None):
        if self._draft_session is not None:
            self._collect_draft_session(*self._draft_session)
        folder = selection = None
        try:
            folder = Path(tempfile.mkdtemp(prefix="mira-assembly-draft-")).resolve()
            work = folder / "work"
            work.mkdir()
            selection = work / "draft.json"
            error = save_new_selection(selection, value, names=names)
            if error:
                raise ValueError(error)
            owned = {selection: selection.lstat()}
            attachment = scout_names.attachment_for(selection)
            if attachment.is_file():
                owned[attachment] = attachment.lstat()
            self._imports[selection] = (folder, owned)
            args = preview_args(self.godot, selection, value, paired_root=self.paired_root)
            args.append("--draft-preview")
            if board is not None:
                args.extend(("--authored-board", board))
            self._start_preview(args, selection)
            self._draft_session = self.preview_process, selection
            self._draft_timer = self.after(120, self._on_draft_timer, *self._draft_session)
        except (OSError, ValueError):
            if selection in self._imports:
                self._discard_import(selection)
            elif folder is not None:
                for directory in (folder / "work", folder):
                    try:
                        directory.rmdir()
                    except OSError:
                        pass
            raise

    def _play_paired_board(self, board, routes, fog):
        if self.paired_root is None or self._preview_running():
            raise RuntimeError("The paired player is unavailable or already running.")
        fog = None if fog in (NO_FOG, "none") else fog
        if routes not in ROUTE_COMPONENT_DETAILS or (fog is not None and fog not in FOG_COMPONENT_DETAILS):
            raise ValueError("请选择内置寻路与迷雾。")
        value = dict(schema=1, terrain="chunk_map", orders="rts_units",
                     routes=routes, fog=fog, snapshot="local_json")
        self._start_volatile_preview(value, board=board)

    def _play_authored_map(self):
        runner = _authored_source_runner(self.godot, self.paired_root)
        if (self.paired_root is None and runner is None) or self._preview_running():
            return
        path = filedialog.askopenfilename(parent=self, title="选择本机自绘地图",
                                          filetypes=[("ASCII 自绘地图", "*.txt")])
        if not path:
            return
        if self.paired_root is not None:
            try:
                board = read_paired_authored_board(Path(path))
                self._play_paired_board(board, self.routes.get(), self.fog.get())
            except (OSError, ValueError, RuntimeError):
                self.status.set("未试玩。请选择本机普通 .txt 地图（24×32，A/B 各一），并确认配套播放器完整。")
            else:
                self.status.set("已请求用当前寻路和迷雾试玩自绘地图；不修改草稿或读写进度。")
            return
        try:
            engine = _preview_engine(self.godot, None)
            picked = Path(path)
            if picked.suffix.lower() != ".txt":
                raise ValueError("Only plain map text is supported.")
            spec = spec_from_file_location("_mira_fixed_authored_map", runner)
            authored = module_from_spec(spec)
            spec.loader.exec_module(authored)
            data = authored.read_board(picked)
            routes, fog = self.routes.get(), self.fog.get()
            fog = "none" if fog == NO_FOG else fog
            if routes not in authored.ROUTES or fog not in authored.FOGS:
                raise ValueError("Only bundled route and fog selections are supported.")
            play_args = ("--expect-sha256", sha256(data).hexdigest(), "--routes", routes, "--fog", fog)
            self._start_preview([sys.executable, str(runner), "--godot", str(engine),
                                 str(picked.absolute()), *play_args])
        except (OSError, ValueError, RuntimeError):
            self.status.set("未试玩。请选择本机普通 .txt 地图，核对格子与起点，并选择内置寻路和迷雾。")
        else:
            self._last_authored_args = " ".join(play_args)
            self.copy_authored_args_button.state(["!disabled"])
            self.status.set("已请求用当前寻路/迷雾试玩自绘地图。不改变或保存当前草稿。")

    def _copy_authored_args(self):
        if self._last_authored_args is None:
            return
        self.clipboard_clear()
        self.clipboard_append(self._last_authored_args)
        self.status.set("已复制上次请求的地图摘要与组件选项。请另行分享同一份地图；未复制路径。")

    def _play_reviewed_sample(self):
        runner = _reviewed_source_runner(self.godot, self.paired_root)
        if runner is None or self._preview_running():
            return
        try:
            engine = _preview_engine(self.godot, None)
            self._start_preview([sys.executable, str(runner), "--godot", str(engine), "--play"])
        except (OSError, ValueError):
            self.status.set("未启动受审示例。请检查源码示例与已配置的本地 Godot。")
        else:
            self.status.set("已请求独立试玩受审寻路示例。不会保存进度或修改当前组合。")

    def _play_sample(self):
        if self.paired_root is None or self._preview_running():
            return
        try:
            engine = _preview_engine(None, self.paired_root)
            self._start_preview([str(engine), "--", "--sample"])
        except (OSError, ValueError) as exc:
            self.status.set(f"未启动示例：{exc}")
        else:
            self.status.set("已请求试玩双闸水道示例。示例不保存进度，也不改变当前组合。")

    def _play(self):
        if not self.preview_configured or self.saved_preview is None or self._preview_running():
            return
        try:
            current_names, _invalid = load_display_names(self.saved_preview[0])
            if current_names != self.saved_names:
                raise ValueError("姓名附件已变化，请重新打开或另存后再试玩。")
            args = preview_args(self.godot, *self.saved_preview, paired_root=self.paired_root)
            self._start_preview(args, self.saved_preview[0])
        except (OSError, ValueError, RecursionError) as exc:
            self.status.set(open_problem("试玩组合", exc) if isinstance(
                exc, (json.JSONDecodeError, UnicodeError, RecursionError, compose.ComponentIncompatible,
                      compose.ComponentUnavailable)) else f"未启动试玩：{exc}")
        else:
            pending = "已请求启动组装实验。"
            self.status.set(pending)
            self._cancel_saved_preview_timer()
            self._saved_preview_timer = self.after(
                750, self._check_saved_preview_start, self.preview_process, pending,
            )

    def _cancel_saved_preview_timer(self):
        if self._saved_preview_timer is not None:
            self.after_cancel(self._saved_preview_timer)
            self._saved_preview_timer = None

    def _check_saved_preview_start(self, process, pending):
        self._saved_preview_timer = None
        # Do not overwrite an unrelated toast or report a superseded child.
        if process is not self.preview_process or self.status.get() != pending:
            return
        code = process.poll()
        if isinstance(code, int) and code != 0:
            self.status.set(f"试玩播放器提前退出（退出码 {code}）。"
                            "作品和当前草稿未改动。请重试；若仍失败，请检查配套播放器是否完整。")


def main():
    parser = argparse.ArgumentParser(description="Create a local Assembly Field composition.")
    parser.add_argument("--godot", type=Path, help="optional absolute path to your trusted local Godot 4 executable")
    parser.add_argument("--mod-library", type=Path,
                        help="explicit private imported MOD library directory (source mode only)")
    args = parser.parse_args()
    if args.mod_library is not None and not __package__:
        parser.error("--mod-library is only available with python -m experiments.assembly.tools.composer_ui")
    root = tk.Tk()
    Composer(root, godot=args.godot, mod_library=args.mod_library)
    root.mainloop()


if __name__ == "__main__":
    main()
