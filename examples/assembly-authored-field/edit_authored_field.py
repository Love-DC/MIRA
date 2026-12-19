"""Source-mode graphical editor for the data-only authored Assembly field."""
from collections import deque
from hashlib import sha256
from importlib import import_module
from pathlib import Path
import subprocess
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from authored_play_args import read_play_args
from field_connectivity import connected_field
from authored_board import FOGS, ROUTES, check_board

EXAMPLE = Path(__file__).resolve().parent
FIXTURE = EXAMPLE / "field.txt"


def read_board(path):
    # The standalone editor retains the source runner's local-file policy.
    # A host supplies its own reader and never loads that runner.
    return import_module("run_authored_field").read_board(path)

CELL = 18
CELL_BORDER = "#314b55"
REACHABLE_BORDER = "#78dba8"
ISOLATED_SPAWN_BORDER = "#ed977c"
COLORS = {".": "#263b44", "#": "#a98760", "A": "#f3c27c", "B": "#92d9e4"}


def stroke_cells(first, last):
    x, y = first
    end_x, end_y = last
    dx, dy = abs(end_x - x), -abs(end_y - y)
    sx, sy = (1 if x < end_x else -1), (1 if y < end_y else -1)
    error = dx + dy
    while (x, y) != (end_x, end_y):
        twice = 2 * error
        if twice >= dy:
            error += dy
            x += sx
        if twice <= dx:
            error += dx
            y += sy
        yield x, y


class FieldGrid:
    def __init__(self, data):
        self.rows = [list(row) for row in check_board(data).decode("ascii").splitlines()]

    def paint(self, x, y, mark):
        if mark not in COLORS or not (0 <= x < 32 and 0 <= y < 24):
            return False
        old = self.rows[y][x]
        if old == mark:
            return False
        if old in "AB":
            raise ValueError("先移动占用这一格的侦察员。两名侦察员不能共用一格。")
        if mark in "AB":
            if old == "#":
                raise ValueError("出生点不能放在墙上。请先用空地工具擦掉墙，再移动侦察员。")
            for row in self.rows:
                if mark in row:
                    row[row.index(mark)] = "."
                    break
        self.rows[y][x] = mark
        return True

    def bytes(self):
        return check_board(("\n".join("".join(row) for row in self.rows) + "\n").encode("ascii"))


class FieldEditor(ttk.Frame):
    def __init__(self, root, *, play_verified_board=None, board_reader=None, initial_board=None,
                 work_io=None):
        super().__init__(root, padding=12)
        self.pack(fill="both", expand=True)
        # The host may offer an already trusted player, not an executable path.
        self.play_verified_board = play_verified_board
        self._read_board = read_board if board_reader is None else board_reader
        if board_reader is not None and play_verified_board is None:
            raise ValueError("A hosted map reader requires a hosted player.")
        self.field = FieldGrid(self._read_board(FIXTURE) if initial_board is None else initial_board)
        self.saved = None
        self.baseline = self.field.bytes()
        self.work_io = work_io
        self._work_source = None
        self._work_options = None
        self.player = None
        self._player_watch = None
        self._tiles = {}
        self._stroke = None
        self._stroke_recorded = False
        self._undo = deque(maxlen=20)
        self._redo = deque(maxlen=20)
        self.show_connections = tk.BooleanVar(master=root, value=False)
        root.title("Assembly · 自制地图")
        root.protocol("WM_DELETE_WINDOW", self._close_window)
        bar = ttk.Frame(self)
        bar.pack(fill="x")
        self.tool = tk.StringVar(master=root, value="#")
        for label, mark in (("墙", "#"), ("空地", "."), ("侦察员 A", "A"), ("侦察员 B", "B")):
            ttk.Radiobutton(bar, text=label, variable=self.tool, value=mark).pack(side="left", padx=(0, 8))
        self.undo_button = ttk.Button(bar, text="撤销上一笔", command=self.undo_stroke)
        self.undo_button.pack(side="left", padx=(8, 0))
        self.redo_button = ttk.Button(bar, text="重做上一笔", command=self.redo_stroke)
        self.redo_button.pack(side="left", padx=(6, 0))
        self.canvas = tk.Canvas(self, width=32 * CELL, height=24 * CELL, highlightthickness=0, borderwidth=0)
        self.canvas.pack(pady=8)
        self.canvas.bind("<ButtonPress-1>", self._paint)
        self.canvas.bind("<B1-Motion>", self._drag)
        self.canvas.bind("<ButtonRelease-1>", self._end_stroke)
        self.canvas.bind("<Leave>", self._end_stroke)
        root.bind("<Control-KeyPress-z>", self._undo_key, add="+")
        root.bind("<Control-KeyPress-y>", self._redo_key, add="+")
        root.bind("<Control-Shift-KeyPress-Z>", self._redo_key, add="+")
        root.bind("<Control-Shift-KeyPress-z>", self._redo_key, add="+")
        options = ttk.Frame(self)
        options.pack(fill="x")
        self.routes = tk.StringVar(master=root, value="grid_astar")
        self.fog = tk.StringVar(master=root, value="simple_fog")
        for label, var, choices in (("寻路", self.routes, ROUTES), ("迷雾", self.fog, FOGS)):
            ttk.Label(options, text=label).pack(side="left")
            choice = ttk.Combobox(options, textvariable=var, values=choices, state="readonly", width=13)
            choice.pack(side="left", padx=(4, 12))
            if self.work_io is not None:
                choice.bind("<<ComboboxSelected>>", self._work_option_changed)
        self.copy_play_button = ttk.Button(options, text="复制试玩参数", command=self.copy_play_args)
        self.copy_play_button.pack(side="left", padx=(2, 0))
        self.paste_play_button = ttk.Button(options, text="粘贴试玩参数", command=self.paste_play_args)
        self.paste_play_button.pack(side="left", padx=(6, 0))
        actions = ttk.Frame(self)
        actions.pack(fill="x", pady=(7, 0))
        self.new_blank_button = ttk.Button(actions, text="新建空白地图", command=self.new_blank_board)
        self.new_blank_button.pack(side="left", padx=(0, 6))
        self.open_button = ttk.Button(actions, text="打开地图或场地作品…" if self.work_io is not None
                                      else "打开文本地图…", command=self.open_board)
        self.open_button.pack(side="left")
        self.save_button = ttk.Button(actions, text="另存地图…", command=self.save_board)
        self.save_button.pack(side="left", padx=6)
        self.play_button = ttk.Button(actions, text="试玩已保存地图…", command=self.play_board)
        self.play_button.pack(side="left")
        self.connectivity_button = ttk.Checkbutton(
            actions, text="显示 A 的可达区域", variable=self.show_connections, command=self._draw_connectivity)
        self.connectivity_button.pack(side="left", padx=6)
        self.restore_button = ttk.Button(actions, text="恢复原稿…", command=self.restore_baseline)
        self.restore_button.pack(side="left", padx=(6, 0))
        if self.work_io is not None:
            work_actions = ttk.Frame(self)
            work_actions.pack(fill="x", pady=(6, 0))
            self.save_work_button = ttk.Button(work_actions, text="另存场地作品…", command=self.save_field_work)
            self.save_work_button.pack(side="left")
            self.play_work_button = ttk.Button(work_actions, text="试玩已保存场地作品…", command=self.play_saved_work)
            self.play_work_button.pack(side="left", padx=(6, 0))
            self.copy_work_button = ttk.Button(work_actions, text="复制作品摘要", command=self.copy_work_digest)
            self.copy_work_button.pack(side="left", padx=(6, 0))
            self._work_parent = None
            self.work_parent_text = tk.StringVar(master=root)
            parent_field = ttk.Entry(self, textvariable=self.work_parent_text, state="readonly")
            parent_field.pack(fill="x", pady=(4, 0))
            for option in (self.routes, self.fog):
                option.trace_add("write", self._refresh_work_controls)
        self.connectivity_status = tk.StringVar(master=root)
        ttk.Label(self, textvariable=self.connectivity_status).pack(anchor="w", pady=(7, 0))
        self.status = tk.StringVar(master=root, value="点选工具后画地图；保存为可分享的普通 .txt。")
        ttk.Label(self, textvariable=self.status, wraplength=32 * CELL, justify="left").pack(
            anchor="w", pady=(8, 0))
        self.player_status = tk.StringVar(master=root, value="独立试玩不读取或写入游戏进度。")
        ttk.Label(self, textvariable=self.player_status, wraplength=32 * CELL, justify="left").pack(anchor="w")
        self._draw()

    def _draw(self):
        for y, row in enumerate(self.field.rows):
            for x, mark in enumerate(row):
                prior = self._tiles.get((x, y))
                if prior is not None:
                    before, tile, label = prior
                    if before == mark:
                        continue
                    self.canvas.itemconfigure(tile, fill=COLORS[mark])
                    self.canvas.itemconfigure(label, text=mark if mark in "AB" else "")
                else:
                    left, top = x * CELL, y * CELL
                    tile = self.canvas.create_rectangle(
                        left, top, left + CELL, top + CELL, fill=COLORS[mark], outline=CELL_BORDER)
                    label = self.canvas.create_text(left + CELL / 2, top + CELL / 2,
                                                    text=mark if mark in "AB" else "", fill="#15212b")
                self._tiles[x, y] = (mark, tile, label)
        if self.show_connections.get():
            self._draw_connectivity()
        dirty = self._has_unsaved_work()
        ready = "normal" if self.saved is not None and not dirty else "disabled"
        hosted_draft = (self.play_verified_board is not None and ready == "disabled"
                        and self._work_source is None)
        self.undo_button.configure(state="normal" if self._undo else "disabled")
        self.redo_button.configure(state="normal" if self._redo else "disabled")
        self.play_button.configure(
            state="normal" if hosted_draft else ready,
            text="试玩草稿（不保存）" if hosted_draft else "试玩已保存地图…",
        )
        self.restore_button.configure(state="normal" if dirty else "disabled")
        self.copy_play_button.configure(state=ready)
        self.paste_play_button.configure(state=ready)
        self._refresh_work_controls()

    def _refresh_work_controls(self, *_trace):
        if self.work_io is None:
            return
        ready = self._work_source is not None and not self._has_unsaved_work()
        for button in (self.play_work_button, self.copy_work_button):
            button.configure(state="normal" if ready else "disabled")
        if self._work_source is None:
            detail = "未打开场地作品"
        elif self._work_parent is None:
            detail = "无直接父件（原始作品）"
        else:
            detail = f"直接父件 SHA-256：{self._work_parent}"
        self.work_parent_text.set(detail)

    def _draw_connectivity(self):
        visible = self.show_connections.get()
        if visible:
            reachable, other_spawn = connected_field(self.field.rows)
            summary = "A 与 B 连通" if other_spawn in reachable else "A 与 B 不连通"
            self.connectivity_status.set(f"{summary}（四向地形预览，不保证实际玩法）")
        else:
            reachable, other_spawn = set(), None
            self.connectivity_status.set("")
        for cell, (_, rectangle, _) in self._tiles.items():
            outline = (REACHABLE_BORDER if cell in reachable else
                       ISOLATED_SPAWN_BORDER if cell == other_spawn else CELL_BORDER)
            self.canvas.itemconfigure(rectangle, outline=outline)

    @staticmethod
    def _cell(event):
        x, y = event.x // CELL, event.y // CELL
        return (x, y) if 0 <= x < 32 and 0 <= y < 24 else None

    def _end_stroke(self, _event):
        self._stroke = None

    def _paint_cells(self, cells, mark):
        previous = None if self._stroke_recorded else self.field.bytes()
        changed = False
        blocked = None
        for x, y in cells:
            try:
                changed = self.field.paint(x, y, mark) or changed
            except ValueError as error:
                blocked = str(error)
        if changed:
            if previous is not None:
                self._undo.append(previous)
                self._redo.clear()
                self._stroke_recorded = True
            self.status.set("地图已修改；可先试玩草稿，也可另存地图。"
                            if self.play_verified_board is not None else "地图已修改；先另存再试玩。")
            self._draw()
        elif blocked:
            self.status.set(blocked)

    def _paint(self, event):
        self._stroke_recorded = False
        cell, mark = self._cell(event), self.tool.get()
        self._stroke = (cell, mark) if cell is not None and mark in ("#", ".") else None
        if cell is not None:
            self.canvas.focus_set()
            self._paint_cells((cell,), mark)

    def _drag(self, event):
        cell, mark = self._cell(event), self.tool.get()
        before = self._stroke
        self._stroke = (cell, mark) if cell is not None and mark in ("#", ".") else None
        if self._stroke is not None:
            cells = stroke_cells(before[0], cell) if before is not None and before[1] == mark else (cell,)
            self._paint_cells(cells, mark)

    def _forget_strokes(self):
        self._undo.clear()
        self._redo.clear()
        self._stroke = None
        self._stroke_recorded = False

    def _history_key(self, event, action):
        # The editor's Toplevel owns this binding, never the Composer window.
        if (event.widget.winfo_toplevel() is not self.winfo_toplevel()
                or event.widget.winfo_class() in {"Entry", "TEntry", "Text", "Spinbox", "TSpinbox", "TCombobox"}):
            return None
        action()
        return "break"

    def _undo_key(self, event):
        return self._history_key(event, self.undo_stroke)

    def _redo_key(self, event):
        return self._history_key(event, self.redo_stroke)

    def undo_stroke(self):
        self._restore_stroke(self._undo, self._redo, "已撤销上一笔")

    def redo_stroke(self):
        self._restore_stroke(self._redo, self._undo, "已重做上一笔")

    def _restore_stroke(self, source, destination, message):
        if not source:
            return
        destination.append(self.field.bytes())
        self.field = FieldGrid(source.pop())
        self._stroke = None
        self._stroke_recorded = False
        if self.saved is not None and self.field.bytes() == self.baseline:
            self.status.set(f"{message}，已回到上次打开或另存时的地图。")
        else:
            self.status.set(f"{message}；没有写入文件。")
        self._draw()

    def _has_unsaved_work(self):
        return (self.field.bytes() != self.baseline
                or (self._work_options is not None and (self.routes.get(), self.fog.get()) != self._work_options))

    def _work_option_changed(self, _event):
        if self._work_source is not None:
            self.status.set("场地作品含地图、寻路和迷雾。修改后可另存派生，不会覆盖原件。")
            self._draw()

    def confirm_close(self):
        """Ask about unsaved work without destroying the child or its host."""
        detail = ("场地作品的地图或组件还有未保存的改动。"
                  if self._work_source is not None else "地图还有未保存的改动。")
        return not self._has_unsaved_work() or messagebox.askokcancel(
            "丢弃草稿？", detail, parent=self, default=messagebox.CANCEL)

    def _close_window(self):
        if self.confirm_close():
            self.winfo_toplevel().destroy()

    def restore_baseline(self):
        detail = ("返回上次打开或另存时的地图与组件选项，不改文件。"
                  if self._work_source is not None else
                  "返回上次打开、另存或新建时的地图。会丢弃未保存的改动，不改地图文件。")
        if not self._has_unsaved_work() or not messagebox.askokcancel(
                "恢复原稿？", detail,
                parent=self, default=messagebox.CANCEL):
            return
        self._forget_strokes()
        self.field = FieldGrid(self.baseline)
        if self._work_options is not None:
            self.routes.set(self._work_options[0])
            self.fog.set(self._work_options[1])
        self.status.set("已恢复原稿；没有读取或写入地图文件。")
        self._draw()

    def new_blank_board(self):
        if self._has_unsaved_work() and not messagebox.askokcancel(
                "丢弃草稿？", "新建空白地图会替换未保存的草稿。", parent=self, default=messagebox.CANCEL):
            return
        rows = [list("." * 32) for _ in range(24)]
        rows[4][4], rows[4][24] = "A", "B"
        blank = ("\n".join("".join(row) for row in rows) + "\n").encode("ascii")
        self._forget_strokes()
        self.field = FieldGrid(blank)
        self.saved, self.baseline = None, blank
        self._work_source = self._work_options = None
        self.status.set("已新建空白地图。可画墙或移动出生点；尚未保存，也未启动试玩。")
        self._draw()

    def open_board(self):
        filetypes = [("文本地图", "*.txt")]
        if self.work_io is not None:
            filetypes.insert(0, ("场地作品", "*" + self.work_io.SUFFIX))
        title = "打开地图或场地作品" if self.work_io is not None else "打开纯文本地图"
        source = filedialog.askopenfilename(parent=self, title=title, filetypes=filetypes)
        if source:
            self.open_board_path(source)

    def open_board_path(self, source):
        source = Path(source)
        work = None
        try:
            if self.work_io is not None and source.name.endswith(self.work_io.SUFFIX):
                work = self.work_io.read_work(source)
                incoming = work.board
            else:
                incoming = self._read_board(source)
        except (OSError, ValueError, RecursionError) as error:
            self.status.set(f"地图未打开：{error}")
            return
        if self._has_unsaved_work() and not messagebox.askokcancel(
                "丢弃草稿？", "打开此文件会替换未保存的草稿。", parent=self, default=messagebox.CANCEL):
            return
        self._forget_strokes()
        self.field = FieldGrid(incoming)
        if work is not None:
            self._remember_field_work(source, work)
            self.status.set("已验证并打开场地作品。可点「试玩已保存场地作品…」，也可编辑另存；原件不会改动。")
            self.player_status.set("试玩不会读写游戏进度。")
        else:
            self._work_source = self._work_options = None
            self.saved, self.baseline = source, incoming
            self.status.set("地图已打开。原文件不会被覆盖。")
        self._draw()

    def _remember_field_work(self, path, work):
        self.saved = None  # The ordinary saved-TXT player never receives a field-work JSON.
        self.baseline = work.board
        self._work_source = (path, work.fingerprint)
        self._work_options = (work.routes, work.fog)
        self._work_parent = work.direct_parent_sha256
        self.routes.set(work.routes)
        self.fog.set(work.fog)

    def save_field_work(self):
        if self.work_io is None:
            return
        suffix = self.work_io.SUFFIX
        title = "另存派生场地作品" if self._work_source is not None else "保存新场地作品"
        target = filedialog.asksaveasfilename(parent=self, title=title, initialfile="my-field" + suffix,
                                              defaultextension=suffix, confirmoverwrite=False,
                                              filetypes=[("场地作品", "*" + suffix)])
        if not target:
            return
        target = Path(target)
        board = self.field.bytes()
        options = {"routes": self.routes.get(), "fog": self.fog.get()}
        try:
            if self._work_source is None:
                work = self.work_io.write_new_work(board, target, **options)
            else:
                source, digest = self._work_source
                work = self.work_io.derive_from_board(source, target, board=board, expected=digest, **options)
        except FileExistsError:
            self.status.set("场地作品已存在，未覆盖。请另选新文件名。")
            return
        except (OSError, ValueError, RecursionError) as error:
            self.status.set(f"未另存场地作品，当前草稿保留：{error}")
            return
        self._remember_field_work(target, work)
        self.status.set(f"已另存 {target.name}。地图和组件在同一文件；未启动试玩。")
        self._draw()

    def save_board(self):
        target = filedialog.asksaveasfilename(parent=self, title="另存纯文本地图", initialfile="my-field.txt",
                                              defaultextension=".txt", confirmoverwrite=False,
                                              filetypes=[("文本地图", "*.txt")])
        if not target:
            return
        target = Path(target)
        if target.suffix.lower() != ".txt":
            self.status.set("请选择 .txt 文件名。")
            return
        data = self.field.bytes()
        try:
            with target.open("xb") as output:
                output.write(data)
        except FileExistsError:
            self.status.set("文件已存在，未覆盖；请另选新文件名。")
            return
        except OSError:
            self.status.set("未保存地图。请检查目标文件夹权限。")
            return
        if self._work_source is not None:
            self.status.set(f"已导出文本副本 {target.name}，不含组件。场地作品的改动未保存。")
        else:
            self.saved, self.baseline = target, data
            self.status.set(f"已另存 {target.name}。可分享这个文本文件，或显式试玩。")
        self._draw()

    def destroy(self):
        if self._player_watch is not None:
            self.after_cancel(self._player_watch)
            self._player_watch = None
        super().destroy()

    def _poll_player(self):
        self._player_watch = None
        result = self.player.poll()
        if result is None:
            self._player_watch = self.after(200, self._poll_player)
        elif result == 0:
            self.player_status.set("试玩进程已结束。可再次点击试玩。")
        else:
            self.player_status.set(f"试玩未能正常结束（退出码 {result}）。请确认本机 Godot 4 能单独运行，"
                                   "再点击试玩重新选择。地图未改动。")

    def _verified_play_data(self):
        if self.saved is None or self.field.bytes() != self.baseline:
            return None
        routes, fog = self.routes.get(), self.fog.get()
        if routes not in ROUTES or fog not in FOGS:
            self.player_status.set("请选择编辑器内置的寻路和迷雾选项。")
            return None
        try:
            saved_bytes = self._read_board(self.saved)
        except (OSError, ValueError):
            saved_bytes = None
        if saved_bytes != self.baseline:
            self.player_status.set("无法读取同一份已保存地图。请重新打开地图，或另存后再试玩。")
            return None
        return saved_bytes, routes, fog

    def _verified_play_args(self):
        verified = self._verified_play_data()
        if verified is None:
            return None
        saved_bytes, routes, fog = verified
        return ["--expect-sha256", sha256(saved_bytes).hexdigest(), "--routes", routes, "--fog", fog]

    def copy_play_args(self):
        args = self._verified_play_args()
        if args is None:
            return
        try:
            self.clipboard_clear()
            self.clipboard_append(" ".join(args))
        except tk.TclError:
            self.player_status.set("未能复制。请稍后再试。")
            return
        self.player_status.set("已复制试玩参数，不含路径。请与地图文本一起分享；哈希只校验地图。")

    def paste_play_args(self):
        if self.saved is None or self.field.bytes() != self.baseline:
            self.player_status.set("请先打开或另存要匹配的地图。")
            return
        try:
            digest, routes, fog = read_play_args(self.clipboard_get())
        except (tk.TclError, ValueError):
            self.player_status.set("剪贴板不是受支持的试玩参数。请粘贴编辑器复制的三项参数。")
            return
        if digest != sha256(self.baseline).hexdigest():
            self.player_status.set("参数不匹配当前加载的地图；组件选项没有更改。")
            return
        self.routes.set(routes)
        self.fog.set(fog)
        self.player_status.set("已采用匹配地图的组件选项。需要时再点试玩。")

    def copy_work_digest(self):
        if self.work_io is None or self._work_source is None or self._has_unsaved_work():
            return
        source, digest = self._work_source
        try:
            self.work_io.read_work(source, expected=digest)
        except (OSError, ValueError, RecursionError):
            self.player_status.set("场地作品已更改或无法读取。请重新打开；未复制摘要。")
            return
        try:
            self.clipboard_clear()
            self.clipboard_append(digest)
        except tk.TclError:
            self.player_status.set("未能复制摘要。请稍后重试。")
            return
        self.player_status.set("已复制当前已保存作品的 SHA-256。可和文件一起分享；摘要不证明作者或许可。")

    def play_saved_work(self):
        if self.work_io is None or self._work_source is None or self._has_unsaved_work():
            return
        if self.player is not None and self.player.poll() is None:
            self.player_status.set("上一次试玩进程仍在运行。若试玩窗口已打开，请先关闭它。")
            return
        source, digest = self._work_source
        try:
            work = self.work_io.read_work(source, expected=digest)
        except (OSError, ValueError, RecursionError):
            self.player_status.set("场地作品已更改或无法读取。请重新打开原件或另存；未启动试玩。")
            return
        if self.play_verified_board is not None:
            opened = self._work_source

            def report_failed_play(exit_code):
                if self.winfo_exists() and self._work_source is opened and not self._has_unsaved_work():
                    self.player_status.set(f"配套试玩异常结束（退出码 {exit_code}）。可重新试玩；如再次失败，请记录退出码。")

            try:
                # Pass the already verified bytes/options, never the original path.
                self.play_verified_board(work.board, work.routes, work.fog, on_failed=report_failed_play)
            except (OSError, ValueError, RuntimeError):
                self.player_status.set("未能启动配套试玩。若已有试玩窗口，请先关闭后重试；作品未改动。")
            else:
                self.player_status.set("已请求试玩此场地作品；不读写游戏进度。")
            return
        executable = filedialog.askopenfilename(parent=self, title="选择可信的本地 Godot 4 可执行文件",
                                                filetypes=[("Godot 可执行文件", "*.exe"), ("所有文件", "*")])
        if not executable:
            return
        self._start_source_player([sys.executable, str(EXAMPLE / "field_work.py"), "play",
                                   str(source), "--expect-sha256", digest, "--godot", executable])

    def play_board(self):
        if self._work_source is not None:
            return
        current = self.field.bytes()
        if self.saved is None or current != self.baseline:
            if self.play_verified_board is None:
                return
            routes, fog = self.routes.get(), self.fog.get()
            if routes not in ROUTES or fog not in FOGS:
                self.player_status.set("请选择编辑器内置的寻路和迷雾选项。")
                return
            try:
                # Only validated in-memory map cells, not a file or path. The
                # host controls the already configured temporary player.
                self.play_verified_board(current, routes, fog)
            except (OSError, ValueError, RuntimeError):
                self.player_status.set("未能启动草稿试玩。草稿保留，未写入地图文件。")
            else:
                self.player_status.set("已请求草稿试玩；未保存地图或游戏进度。")
            return
        if self.player is not None and self.player.poll() is None:
            self.player_status.set("上一次试玩进程仍在运行。若试玩窗口已打开，请先关闭它。")
            return
        if self.play_verified_board is not None:
            verified = self._verified_play_data()
            if verified is None:
                return
            try:
                self.play_verified_board(*verified)
            except (OSError, ValueError, RuntimeError):
                self.player_status.set("未能启动配套试玩。地图未改动。")
            else:
                self.player_status.set("已请求配套试玩；地图未改动。")
            return
        executable = filedialog.askopenfilename(parent=self, title="选择可信的本地 Godot 4 可执行文件",
                                                filetypes=[("Godot 可执行文件", "*.exe"), ("所有文件", "*")])
        if not executable:
            return
        args = self._verified_play_args()
        if args is None:
            return
        self._start_source_player([sys.executable, str(EXAMPLE / "run_authored_field.py"), "--godot",
                                   executable, str(self.saved), *args])

    def _start_source_player(self, command):
        try:
            player = subprocess.Popen(command, shell=False, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                      stderr=subprocess.DEVNULL)
        except (OSError, ValueError):
            self.player_status.set("未能启动试玩进程。请确认本机 Python 能运行，再点击试玩重试。")
            return
        if self._player_watch is not None:
            self.after_cancel(self._player_watch)
        self.player = player
        self.player_status.set("已请求独立试玩，正在等进程结果。")
        self._player_watch = self.after(200, self._poll_player)


def main():
    root = tk.Tk()
    FieldEditor(root, work_io=import_module("field_work"))
    root.mainloop()


if __name__ == "__main__":
    main()
