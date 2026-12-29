"""Optional local desktop operation: import preview data without enabling it."""
from contextlib import nullcontext
from hashlib import sha256
import os
from pathlib import Path
import stat
from zipfile import BadZipFile

from mods import profile
from mods.import_package import import_package
from mods.library_profiles import plan_library_selection, review_library_preset
from mods.preset_handoff import (export_original_archive, export_original_packages,
                                 import_received_handoff, inspect_received_handoff_snapshot, staged_received_archive)
from tools.mod_creator import canonical, validate

LIBRARY_NAME = "frontier-hub-mod-preview"
MAX_RECORDS = 512


def _private_parent(parent: Path):
    parent = Path(parent)
    attrs = parent.lstat()
    if (not stat.S_ISDIR(attrs.st_mode)
            or getattr(attrs, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError("请指定真实的专用目录。")
    if os.name == "posix" and (attrs.st_uid != os.geteuid() or attrs.st_mode & 0o077):
        raise ValueError("专用目录必须仅当前用户可访问。")
    return parent


def read_library(parent):
    """Read only the guarded preview library. Never enable or repair records."""
    library = _private_parent(parent) / LIBRARY_NAME
    try:
        _private_parent(library)
    except FileNotFoundError:
        return [], 0, False

    records, damaged, limited = [], 0, False
    with os.scandir(library) as entries:
        for index, entry in enumerate(entries):
            if index >= MAX_RECORDS:
                limited = True
                break
            if not entry.name.endswith(".json"):
                continue
            expected = entry.name[:-5]
            try:
                if not profile.DIGEST.fullmatch(expected):
                    raise ValueError("bad local library address")
                attrs = entry.stat(follow_symlinks=False)
                if (not stat.S_ISREG(attrs.st_mode)
                        or getattr(attrs, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                    raise ValueError("not a regular record")
                path = Path(entry.path)
                _, item = validate(path)
                _, actual = profile.read(path)
                if expected != actual or expected != item["sha256"]:
                    raise ValueError("local library digest mismatch")
            except (OSError, ValueError, RecursionError):
                damaged += 1
                continue
            records.append((item["id"], item["version"], actual))
    return sorted(records), damaged, limited


def show_library(root, parent):
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    try:
        records, damaged, limited = read_library(parent)
    except (OSError, ValueError) as error:
        messagebox.showerror("无法读取本地 MOD 库", str(error), parent=root)
        return
    window = tk.Toplevel(root)
    window.title("本地 MOD 库（导入预览）")
    body = ttk.Frame(window, padding=12, name="library")
    body.pack(fill="both", expand=True)
    body.columnconfigure(0, weight=1)
    body.rowconfigure(1, weight=1)
    ttk.Label(body, text="只显示已验证的导入记录。用 Ctrl 或 Shift 多选，导出仅用于预览的预设。",
              wraplength=380).grid(row=0, columnspan=2, sticky="w")
    listing = tk.Listbox(body, width=52, height=8, name="records", exportselection=False,
                         selectmode=tk.EXTENDED)
    scrollbar = ttk.Scrollbar(body, command=listing.yview)
    listing.configure(yscrollcommand=scrollbar.set)
    listing.grid(row=1, column=0, sticky="nsew", pady=6)
    scrollbar.grid(row=1, column=1, sticky="ns", pady=6)
    for mod_id, version, digest in records:
        listing.insert("end", f"{digest[:12]} · {mod_id} · 版本 {version} · 已导入")
    summary = f"已验证 {len(records)} 项；无法验证 {damaged} 项（未列入）。"
    if limited:
        summary += " 目录较大，只检查了前 512 条。"
    summary_label = ttk.Label(body, text=summary, wraplength=380)
    summary_label.grid(row=2, columnspan=2, sticky="w")
    digest_detail = ttk.Label(body, name="digest", wraplength=380)
    digest_detail.grid(row=3, columnspan=2, sticky="w", pady=(6, 0))
    status = ttk.Label(body, name="status", wraplength=380)
    status.grid(row=4, columnspan=2, sticky="w")
    actions = ttk.Frame(body, name="actions")
    actions.grid(row=5, columnspan=2, sticky="ew", pady=(6, 0))
    remove_button = None

    def selected_digest():
        selected = listing.curselection()
        return records[selected[0]][2] if len(selected) == 1 else None

    def refresh_selection(_event=None):
        digest = selected_digest()
        digest_detail.configure(text=f"清单 SHA-256：{digest}" if digest else "")
        copy_button.configure(state="normal" if digest else "disabled")
        manifest_button.configure(state="normal" if digest else "disabled")
        if remove_button is not None:
            remove_button.configure(state="normal" if digest else "disabled")
        chosen_state = "normal" if listing.curselection() else "disabled"
        check_button.configure(state=chosen_state)
        export_button.configure(state=chosen_state)
        draft_button.configure(state=chosen_state)
        status.configure(text="")

    def copy_digest():
        digest = selected_digest()
        if not digest:
            return
        try:
            window.clipboard_clear()
            window.clipboard_append(digest)
        except tk.TclError:
            status.configure(text="未能复制 SHA-256。")
            return
        status.configure(text="已复制完整 SHA-256。")

    libdir = Path(parent) / LIBRARY_NAME

    def checked_selection():
        rows = [records[index] for index in listing.curselection()]
        if not rows:
            return
        pins = {
            mod_id: {"version": version, "sha256": digest, "enabled": True}
            for mod_id, version, digest in rows
        }
        if len(pins) != len(rows):
            status.configure(text="同一个 MOD 只能选择一个版本或内容变体。")
            return
        preset = {"schema": 1, "pins": pins}
        try:
            plan = plan_library_selection(libdir, preset)
        except profile.DependencyNotSelected as error:
            status.configure(text=f"请同时选择依赖 {error.dependency_id} 的版本 {error.version}。")
            return
        except profile.DependencyVersionMismatch as error:
            status.configure(text=f"{error.module_id} 需要依赖 {error.dependency_id} 的版本 {error.required_version}；"
                                  f"当前选的是版本 {error.selected_version}。请手动改选所需版本。")
            return
        except (OSError, ValueError, RecursionError):
            status.configure(text="所选 MOD 无法组成可用预设。请核对依赖版本或重新打开本地库。")
            return
        return preset, plan

    def check_preset():
        result = checked_selection()
        if result is not None:
            _, plan = result
            status.configure(
                text=f"已核对 {len(plan['ordered'])} 项的清单与依赖顺序。可以导出预设。"
                     "这不代表游戏一定支持；未保存预设，也未启用任何 MOD。")

    last_exported = None

    def write_new_preset(preset):
        nonlocal last_exported
        selected = filedialog.asksaveasfilename(
            parent=window, title="导出 MOD 预设（不启用）", defaultextension=".json",
            filetypes=[("MOD 预设 JSON", "*.json")], confirmoverwrite=False,
        )
        if not selected:
            return
        try:
            target = Path(selected)
            if target.suffix.lower() != ".json" or target.parent.resolve().is_relative_to(libdir.resolve()):
                raise ValueError("expected a JSON file outside the library")
            data = canonical(preset)
            with target.open("xb") as output:
                output.write(data)
            last_exported = (target, sha256(data).hexdigest())
            preview_exported_button.grid()
        except FileExistsError:
            status.configure(text="文件已存在，未覆盖。请另选文件名。")
            return
        except (OSError, ValueError):
            status.configure(text="无法导出。请选择本地 MOD 库以外的新 JSON 文件。")
            return
        status.configure(text="已导出预设。未启用 MOD，也未修改游戏。")

    def export_preset():
        result = checked_selection()
        if result is not None:
            write_new_preset(result[0])

    def configure_preset_draft():
        from desktop.mod_preset_draft_ui import choose_mod_preset_draft

        snapshot = tuple(records[index] for index in listing.curselection())
        try:
            draft = choose_mod_preset_draft(window, libdir, snapshot)
        except ValueError as error:
            status.configure(text=str(error))
            return
        if draft is not None:
            write_new_preset(draft)

    copy_button = ttk.Button(actions, text="复制 SHA-256", name="copy_digest",
                             command=copy_digest, state="disabled")
    copy_button.pack(side="left")
    export_button = ttk.Button(actions, text="导出 MOD 预设", name="export_preset",
                               command=export_preset, state="disabled")
    export_button.pack(side="left", padx=(6, 0))
    draft_button = ttk.Button(body, text="设置新预设启停…", name="edit_preset_draft",
                              command=configure_preset_draft, state="disabled")
    draft_button.grid(row=8, columnspan=2, sticky="w", pady=(6, 0))
    check_button = ttk.Button(actions, text="检查所选依赖", name="check_preset",
                              command=check_preset, state="disabled")
    check_button.pack(side="left", padx=(6, 0))
    ttk.Button(actions, text="打开 MOD 预设", name="open_preset",
               command=lambda: choose_preset_preview(
                   window, parent, on_import=lambda: refresh_library(keep_selection=True),
               )).pack(side="left", padx=(6, 0))
    ttk.Button(actions, text="关闭", command=window.destroy).pack(side="right")
    def refresh_library(*, keep_selection=False):
        fresh, rejected, truncated = read_library(parent)
        message = f"已验证 {len(fresh)} 项；无法验证 {rejected} 项（未列入）。"
        if truncated:
            message += " 目录较大，只检查了前 512 条。"
        if keep_selection and fresh == records and message == summary_label.cget("text"):
            return
        selected = {records[index][2] for index in listing.curselection()} if keep_selection else set()
        records[:] = fresh
        listing.delete(0, "end")
        for index, (mod_id, version, digest) in enumerate(records):
            listing.insert("end", f"{digest[:12]} · {mod_id} · 版本 {version} · 已导入")
            if digest in selected:
                listing.selection_set(index)
        summary_label.configure(text=message)
        refresh_selection()

    def import_one_zip():
        imported = choose_and_import(window, parent)
        if imported is None:
            return
        # Remember the existing keyboard cursor and range anchor by identity,
        # because refreshing the sorted list may move those rows.
        position = {}
        for mark in ("active", "anchor"):
            index = listing.index(mark)
            # Tk can leave a mark one past the last row when inserting into an empty list.
            if 0 <= index < len(records):
                position[mark] = records[index]
        refresh_library(keep_selection=True)
        for mark, record in position.items():
            if record in records:
                index = records.index(record)
                if mark == "active":
                    listing.activate(index)
                else:
                    listing.selection_anchor(index)
        exact = (imported["id"], imported["version"], imported["sha256"])
        if exact in records:
            listing.see(records.index(exact))

    def return_to_records():
        window.lift()
        listing.focus_set()

    last_received = None

    def remember_received(preset, digest):
        from desktop.mod_preset_local_variant_ui import checked_local_json

        nonlocal last_received
        if preset is None:
            last_received = None
            reopen_received_button.grid_remove()
            return
        try:
            last_received = (checked_local_json(preset, existing=True), digest)
        except (OSError, ValueError):
            last_received = None
            reopen_received_button.grid_remove()
        else:
            reopen_received_button.grid()

    def reopen_received():
        nonlocal last_received
        if last_received is None:
            return
        preset, digest = last_received
        if show_preset_preview(window, parent, preset, expected_digest=digest,
                               on_import=lambda: refresh_library(keep_selection=True)) is None:
            last_received = None
            reopen_received_button.grid_remove()

    reopen_received_button = ttk.Button(body, text="重开本次交接预设", name="reopen_received_preset",
                                        command=reopen_received)
    reopen_received_button.grid(row=9, columnspan=2, sticky="w", pady=(6, 0))
    reopen_received_button.grid_remove()

    def new_mod_template():
        from desktop.mod_template_ui import show_mod_template

        show_mod_template(window, libdir, on_saved=lambda: status.configure(
            text="已另存数据模板。未打包、导入或启用任何 MOD。"))

    ttk.Button(body, text="新建数据模板…", name="new_mod_template",
               command=new_mod_template).grid(row=9, columnspan=2, sticky="e", pady=(6, 0))

    def preview_exported():
        nonlocal last_exported
        if last_exported is None:
            return
        target, digest = last_exported
        if show_preset_preview(window, parent, target, expected_digest=digest,
                               on_import=lambda: refresh_library(keep_selection=True)) is None:
            last_exported = None
            preview_exported_button.grid_remove()

    preview_exported_button = ttk.Button(body, text="查看刚导出的预设…", name="preview_exported_preset",
                                         command=preview_exported)
    preview_exported_button.grid(row=10, columnspan=2, sticky="w", pady=(6, 0))
    preview_exported_button.grid_remove()

    ttk.Button(body, text="检查收到的交接文件夹…", name="review_handoff",
               command=lambda: choose_received_handoff(
                   window, parent, lambda: refresh_library(keep_selection=True), on_return=return_to_records,
                   on_received_preset=remember_received,
               )).grid(row=6, columnspan=2, sticky="w", pady=(8, 0))
    ttk.Button(body, text="导入单个 MOD ZIP…", name="import_single_zip",
               command=import_one_zip).grid(row=6, columnspan=2, sticky="e", pady=(8, 0))

    ttk.Button(body, text="检查收到的交接 ZIP…", name="review_handoff_zip",
               command=lambda: choose_received_handoff(
                   window, parent, lambda: refresh_library(keep_selection=True), on_return=return_to_records,
                   on_received_preset=remember_received, single_file=True,
               )).grid(row=11, columnspan=2, sticky="w", pady=(6, 0))

    def inspect_one_zip():
        from desktop.mod_zip_inspect_ui import choose_local_mod_zip_preview

        def show(rows):
            preview, details = _read_only_preview(
                window, "MOD ZIP（只读核对）", "zip_preview",
                "清单和指纹已核对。未导入或启用；不代表依赖已安装或游戏一定支持。", rows,
            )
            ttk.Button(details, text="关闭", command=preview.destroy).grid(row=2, columnspan=2, sticky="e")

        choose_local_mod_zip_preview(window, show)

    ttk.Button(body, text="核对单个 MOD ZIP…", name="inspect_single_zip",
               command=inspect_one_zip).grid(row=8, columnspan=2, sticky="e", pady=(6, 0))
    if os.name == "nt":
        def remove_selected_record():
            from desktop.mod_library_manage_ui import confirm_remove_local_record

            selected = listing.curselection()
            if len(selected) != 1:
                return
            if confirm_remove_local_record(window, Path(parent) / LIBRARY_NAME, records[selected[0]]):
                refresh_library(keep_selection=True)
                status.configure(text="已移除一条本地记录。预设、原始 ZIP 和游戏存档未修改。")

        remove_button = ttk.Button(body, text="移除本地记录…", name="remove_local_record",
                                   command=remove_selected_record, state="disabled")
        remove_button.grid(row=7, columnspan=2, sticky="w", pady=(6, 0))

    def locate_exact_record():
        from desktop.mod_reference_ui import choose_exact_visible_index, exact_visible_index

        index = choose_exact_visible_index(window, lambda text: exact_visible_index(
            Path(parent) / LIBRARY_NAME, records, listing.curselection(), text,
        ))
        if index is None:
            return
        listing.selection_set(index)
        listing.activate(index)
        listing.see(index)
        listing.focus_set()
        refresh_selection()
        status.configure(text="已定位并选中精确记录。没有导入、启用或导出任何 MOD。")

    ttk.Button(body, text="按版本标识定位…", name="locate_exact_record",
               command=locate_exact_record).grid(row=7, columnspan=2, sticky="e", pady=(6, 0))
    last_staged = None

    def stage_selected_manifest():
        from mods.manifest_handoff import stage_local_manifest

        nonlocal last_staged
        last_staged = None
        if open_manifest_folder is not None:
            open_manifest_folder.grid_remove()
        selected = listing.curselection()
        if len(selected) != 1:
            return
        record = records[selected[0]]
        try:
            path = stage_local_manifest(libdir, record)
        except (OSError, ValueError, RecursionError):
            messagebox.showerror("无法另存 MOD 清单", "所选本地版本已变化，或无法创建交接文件。没有改动游戏。",
                                 parent=window)
            return
        last_staged = (path, record)
        if open_manifest_folder is not None:
            open_manifest_folder.grid()
        status.configure(text="已另存原始清单。未启用 MOD，也未修改游戏。")
        messagebox.showinfo("已另存 MOD 清单", f"{path.name}\n{path.parent}\n\n"
                            "请按目标游戏的说明手动交接。未安装或启用任何 MOD。", parent=window)

    def reveal_staged_manifest():
        from mods.manifest_handoff import checked_staged_manifest_folder

        nonlocal last_staged
        if last_staged is None:
            return
        path, record = last_staged
        try:
            folder = checked_staged_manifest_folder(libdir, path, record)
        except (OSError, ValueError, RecursionError):
            last_staged = None
            open_manifest_folder.grid_remove()
            messagebox.showerror("无法打开清单文件夹", "刚另存的文件或源记录已变化。请重新另存。", parent=window)
            return
        try:
            os.startfile(str(folder), "open")
        except OSError:
            messagebox.showerror("无法打开清单文件夹", "Windows 未能打开文件夹；清单仍在原处。", parent=window)

    open_manifest_folder = None
    if os.name == "nt":
        open_manifest_folder = ttk.Button(body, text="打开刚另存的清单文件夹", name="open_staged_manifest_folder",
                                          command=reveal_staged_manifest)
        open_manifest_folder.grid(row=8, columnspan=2, sticky="w", pady=(6, 0))
        open_manifest_folder.grid_remove()

    manifest_button = ttk.Button(body, text="另存 MOD 清单…", name="stage_manifest",
                                 command=stage_selected_manifest, state="disabled")
    manifest_button.grid(row=11, columnspan=2, sticky="e", pady=(6, 0))
    listing.bind("<<ListboxSelect>>", refresh_selection)


def choose_preset_preview(root, parent, *, on_import=None):
    from tkinter import filedialog

    selected = filedialog.askopenfilename(parent=root, title="打开 MOD 预设（只读）",
                                          filetypes=[("MOD 预设 JSON", "*.json")])
    if selected:
        show_preset_preview(root, parent, selected, on_import=on_import)


def show_preset_preview(root, parent, selected, *, on_import=None, expected_digest=None):
    import tkinter as tk
    from tkinter import messagebox, ttk

    try:
        if expected_digest is not None:
            from desktop.mod_preset_local_variant_ui import checked_local_json
            selected = checked_local_json(selected, existing=True)
        library = _private_parent(parent) / LIBRARY_NAME
        review = review_library_preset(library, selected, include_disabled_details=True, expected_digest=expected_digest)
    except profile.TooManyEnabled:
        messagebox.showerror(
            "MOD 预设启用项过多",
            f"预览顺序最多包含 {profile.MAX_ENABLED} 个 MOD，停用项不计入上限。"
            "请分享者减少启用项后重新导出预设。无需为这份预设补齐文件。",
            parent=root,
        )
        return
    except profile.DependencyNotSelected as error:
        messagebox.showerror(
            "MOD 预设未启用所需依赖",
            f"所需依赖 {error.dependency_id} 版本 {error.version} 未加入预览顺序：它未选或在这份预设中停用。\n"
            "请向分享者索取修正后的预设，或在本地 MOD 库中选对依赖后另存。原预设和停用状态不变，未启用任何 MOD。",
            parent=root,
        )
        return
    except profile.DependencyVersionMismatch as error:
        messagebox.showerror(
            "MOD 预设依赖版本不匹配",
            f"{error.module_id} 需要 {error.dependency_id} 版本 {error.required_version}；"
            f"这份预设选择了版本 {error.selected_version}。\n"
            "请向分享者索取修正后的预设，或在本地 MOD 库中选对版本后另存。未替换、未启用任何 MOD。",
            parent=root,
        )
        return
    except (OSError, ValueError, RecursionError):
        detail = ("上次核对的预设或本地记录已变化。请用「打开 MOD 预设」重新核对。"
                  if expected_digest is not None else "预设或本地记录未通过校验。请核对文件、版本和依赖。")
        messagebox.showerror("无法预览 MOD 预设", detail, parent=root)
        return

    missing = review["missing"]
    if missing:
        heading = "本地库缺少以下精确版本。请向发布者取得相同的 MOD 包；同名或同版本的不同内容不能替代。"
        rows = [f"{item['id']} · 版本 {item['version']}\n清单 SHA-256：{item['sha256']}"
                for item in missing]
    else:
        plan = review["plan"]
        heading = "本地预设校验通过。以下为预览加载顺序，未启用任何 MOD。"
        rows = [f"{index}. {item['id']} · 版本 {item['version']}\n清单 SHA-256：{item['sha256']}"
                for index, item in enumerate(plan["ordered"], 1)]
        if not rows:
            rows.append("预设中没有加入预览顺序的 MOD。")
        if plan["disabled"]:
            rows.append("未加入预览顺序：" + "、".join(plan["disabled"]))

    window, panel = _read_only_preview(root, "MOD 预设（只读预览）", "preset_preview", heading, rows)
    actions = ttk.Frame(panel, name="actions")
    actions.grid(row=2, columnspan=2, sticky="ew")
    if len(missing) == 1:
        from desktop.mod_preset_local_variant_ui import alternate_versions, save_variant

        try:
            records, _, _ = read_library(parent)
            alternatives = alternate_versions(missing, records)
        except (OSError, ValueError, RecursionError):
            alternatives = ()
        if alternatives:
            def save_local_variant():
                derived = save_variant(window, library, selected, missing[0], alternatives)
                if derived is not None:
                    window.destroy()
                    show_preset_preview(root, parent, derived, on_import=on_import)

            ttk.Button(panel, name="local_variant", text="用另一版本另存预设…",
                       command=save_local_variant).grid(row=4, columnspan=2, sticky="w", pady=(5, 0))
    if missing:
        copy_status = ttk.Label(panel, name="copy_missing_status", text="", wraplength=460)
        copy_status.grid(row=3, columnspan=2, sticky="w")
        references = "\n\n".join(rows)

        def copy_missing_references():
            try:
                window.clipboard_clear()
                window.clipboard_append(references)
            except tk.TclError:
                copy_status.configure(text="未能复制缺失 MOD 的精确引用。")
            else:
                copy_status.configure(text=f"已复制 {len(missing)} 个缺失 MOD 的精确引用。未导入任何文件。")

        ttk.Button(actions, name="copy_missing", text="复制缺失 MOD 清单",
                   command=copy_missing_references).pack(side="left")
        if os.name == "nt":
            def restore_one():
                from desktop.mod_preset_restore_ui import restore_missing_zip

                if restore_missing_zip(window, selected, library, missing) is not None:
                    window.destroy()
                    if on_import is not None:
                        on_import()
                    show_preset_preview(root, parent, selected, on_import=on_import)

            ttk.Button(actions, name="restore_missing", text="补回一个精确缺项…",
                       command=restore_one).pack(side="left", padx=(6, 0))
    elif review["plan"]["ordered"] or review["plan"].get("disabled_records"):
        ttk.Button(actions, name="show_contents", text="查看预设内容…",
                   command=lambda: show_preset_contents(window, library, review["plan"])).pack(side="left", padx=(0, 6))
        if review["plan"]["ordered"] or 1 <= len(review["plan"].get("disabled_records", ())) <= 32:
            ttk.Button(actions, name="handoff", text="导出预设及原始 ZIP…",
                       command=lambda: choose_handoff(window, library, selected)).pack(side="left")
            ttk.Button(panel, name="handoff_archive", text="导出单个交接 ZIP…",
                       command=lambda: choose_handoff(window, library, selected, single_file=True)).grid(
                           row=4, columnspan=2, sticky="w", pady=(5, 0))

    def compare():
        from desktop.mod_preset_compare_ui import choose_preset_comparison

        def show(rows):
            comparison, details = _read_only_preview(
                window, "两份 MOD 预设的区别（只读）", "preset_comparison",
                "按两个文件现在的声明比较。指纹不代表可信，也不验证本地库或游戏兼容性。未启用 MOD。", rows,
            )
            ttk.Button(details, text="关闭", command=comparison.destroy).grid(row=2, columnspan=2, sticky="e")

        choose_preset_comparison(window, selected, show)

    ttk.Button(actions, name="compare_preset", text="比较另一份预设…", command=compare).pack(side="left", padx=(6, 0))
    ttk.Button(actions, text="关闭", command=window.destroy).pack(side="right")
    if not missing and 1 <= len(plan["ordered"]) + len(plan["disabled"]) <= 32:
        def edit_received():
            from desktop.mod_preset_reedit_ui import save_edited_preset

            derivative = save_edited_preset(window, library, selected, plan)
            if derivative is not None:
                window.destroy()
                show_preset_preview(root, parent, derivative, on_import=on_import)

        ttk.Button(panel, name="edit_received_preset", text="另存启停副本…",
                   command=edit_received).grid(row=3, columnspan=2, sticky="w", pady=(5, 0))
    return window


def show_preset_contents(root, library, plan):
    from tkinter import messagebox, ttk
    from desktop.mod_preset_contents import describe_planned_mods

    try:
        rows = describe_planned_mods(library, plan)
    except (OSError, ValueError, RecursionError):
        messagebox.showerror("无法查看预设内容", "本地精确记录无法核验。请重新打开预设。", parent=root)
        return
    window, panel = _read_only_preview(
        root, "MOD 预设内容（只读）", "preset_contents",
        "以下是选中 MOD 的本地清单声明，不代表游戏一定支持；未启用任何 MOD。", rows,
    )
    ttk.Button(panel, text="关闭", command=window.destroy).grid(row=2, columnspan=2, sticky="e")


def _read_only_preview(root, title, panel_name, heading, rows):
    import tkinter as tk
    from tkinter import ttk

    window = tk.Toplevel(root)
    window.title(title)
    panel = ttk.Frame(window, name=panel_name, padding=12)
    panel.pack(fill="both", expand=True)
    panel.columnconfigure(0, weight=1)
    panel.rowconfigure(1, weight=1)
    ttk.Label(panel, name="heading", text=heading, wraplength=460).grid(row=0, columnspan=2, sticky="w")
    result = tk.Text(panel, name="result", width=66, height=11, wrap="char")
    result.insert("1.0", "\n\n".join(rows))
    result.configure(state="disabled")
    scroll = ttk.Scrollbar(panel, command=result.yview)
    result.configure(yscrollcommand=scroll.set)
    result.grid(row=1, column=0, sticky="nsew", pady=8)
    scroll.grid(row=1, column=1, sticky="ns", pady=8)
    return window, panel


def choose_received_handoff(root, parent, on_import=None, *, on_return=None, on_received_preset=None,
                            single_file=False):
    from tkinter import filedialog, messagebox, ttk

    if single_file:
        selected = filedialog.askopenfilename(parent=root, title="选择收到的 MOD 交接 ZIP",
                                              filetypes=[("MIRA MOD 交接 ZIP", "*.mira-mod-handoff.zip")])
    else:
        selected = filedialog.askdirectory(parent=root, title="选择收到的 MOD 交接文件夹", mustexist=True)
    if not selected:
        return

    def open_source(expected_digest=None):
        if not single_file:
            return nullcontext((Path(selected), None))
        from desktop.mod_preset_local_variant_ui import checked_local_file

        source = checked_local_file(selected, existing=True, suffix=".mira-mod-handoff.zip")
        return staged_received_archive(source, expected_digest=expected_digest)
    # A single attachment is only a candidate until the receiver saves its preset.
    if not single_file and on_received_preset is not None:
        on_received_preset(None, None)
    try:
        library = _private_parent(parent) / LIBRARY_NAME
        with open_source() as (folder, archive_digest):
            report, reviewed_preset_digest = inspect_received_handoff_snapshot(folder, library)
        try:
            library.lstat()
        except FileNotFoundError:
            new_library = True
        else:
            new_library = False
    except (BadZipFile, OSError, ValueError, RuntimeError, RecursionError, NotImplementedError):
        if single_file:
            messagebox.showerror("无法检查交接 ZIP", "请选择 MIRA 导出的完整交接 ZIP；没有导入任何文件。", parent=root)
        else:
            messagebox.showerror("无法检查交接文件夹",
                                 "请选择带有有效 preset.json 的交接文件夹；没有导入任何文件。", parent=root)
        return
    valid = not report["issues"] and all(len(items) == 1 for items in report["matches"].values())
    heading = "交接 ZIP 齐全。" if valid else "有交接文件需要核对。"
    local = report["local"]
    local_complete = bool(local and not local["missing"] and local["plan"] is not None)
    partial_local = (not valid and local_complete and not report["issues"]
                     and any(report["matches"].values())
                     and all(len(items) <= 1 for items in report["matches"].values()))
    if partial_local:
        heading = "部分原始 ZIP 未附，但本地库已有本预设要求的全部精确条目。可只另存预设。"
    elif local is None:
        heading += "本地库或预设依赖未通过校验。"
    elif local["missing"]:
        heading += f"本地库仍缺 {len(local['missing'])} 个精确条目。"
    else:
        heading += "本地库已具备精确条目，预览顺序校验通过。"
    rows = []
    for name, pin in sorted(report["pins"].items()):
        packages = report["matches"][name]
        if not packages:
            result = "交接缺少原始 ZIP"
        elif len(packages) == 1:
            result = f"匹配：{packages[0]}"
        else:
            result = "重复的精确 ZIP（请只保留一份）：" + "、".join(packages)
        rows.append(f"{name} · 版本 {pin['version']} · {result}\n清单 SHA-256：{pin['sha256']}")
    rows.extend(f"{kind}：{filename}" for kind, filename in report["issues"])
    window, panel = _read_only_preview(root, "MOD 交接 ZIP" if single_file else "MOD 交接文件夹", "handoff_preview",
                                       heading + " 未导入、未启用。", rows)
    close = ttk.Button(panel, text="关闭", name="close_handoff", command=window.destroy)
    close.grid(row=2, columnspan=2, sticky="e")

    def verify_partial_receipt():
        with open_source(archive_digest) as (source_folder, _):
            current, digest = inspect_received_handoff_snapshot(source_folder, library)
        profile.need(current == report and digest == reviewed_preset_digest,
                     "交接内容已变化，请重新核对")

    def offer_reviewed_preset():
        def save():
            from desktop.mod_handoff_preset_ui import save_received_preset

            try:
                with open_source(archive_digest) as (source_folder, _):
                    destination = save_received_preset(
                        window, source_folder, library, report["pins"], reviewed_preset_digest,
                        verify_source=verify_partial_receipt if partial_local else None)
            except (BadZipFile, OSError, ValueError, RuntimeError, RecursionError, NotImplementedError):
                messagebox.showerror("无法另存交接预设", "交接 ZIP 无法再次确认，请重新核对。", parent=window)
                return
            if destination is not None:
                if on_received_preset is not None:
                    on_received_preset(destination, reviewed_preset_digest)
                window.destroy()
                show_preset_preview(root, parent, destination, on_import=on_import)

        ttk.Button(panel, name="save_received_preset", text="另存交接预设…",
                   command=save).grid(row=3, columnspan=2, sticky="w", pady=(6, 0))

    dependency_issue = report.get("dependency_version")
    if dependency_issue is not None:
        from desktop.mod_preset_local_variant_ui import dependency_repair_choices, save_variant

        try:
            choices = dependency_repair_choices(report["pins"], dependency_issue, read_library(parent)[0])
        except (OSError, ValueError, RecursionError):
            choices = None
        if choices is not None:
            wrong_pin, options = choices

            def repair_dependency():
                def verify_receipt():
                    with open_source(archive_digest) as (source_folder, _):
                        current, current_digest = inspect_received_handoff_snapshot(source_folder, library)
                    profile.need(current == report and current_digest == reviewed_preset_digest,
                                 "交接内容已变化，请重新核对")

                try:
                    with open_source(archive_digest) as (source_folder, _):
                        derived = save_variant(window, library, source_folder / "preset.json", wrong_pin, options,
                                               required_version=dependency_issue["required_version"],
                                               verify_source=verify_receipt)
                except (BadZipFile, OSError, ValueError, RuntimeError):
                    messagebox.showerror("没有另存派生预设", "交接内容已变化，请重新核对。", parent=window)
                    return
                if derived is not None:
                    window.destroy()
                    show_preset_preview(root, parent, derived, on_import=on_import)

            ttk.Button(panel, name="repair_local_dependency", text="选择本地依赖并另存…",
                       command=repair_dependency).grid(row=4, columnspan=2, sticky="w", pady=(6, 0))

    if (valid and local_complete) or partial_local:
        offer_reviewed_preset()
    if valid and local and local["missing"]:
        destination = "新建本地 MOD 库并导入" if new_library else "导入当前本地 MOD 库"
        def confirm_import():
            if not messagebox.askyesno("导入匹配的 MOD",
                                       f"要{destination} {len(local['missing'])} 个精确条目吗？"
                                       "不会启用任何 MOD，也不会修改游戏。", parent=window):
                return
            created = None
            try:
                with open_source(archive_digest) as (source_folder, _):
                    if new_library:
                        _private_parent(parent)
                        library.mkdir(mode=0o700)
                        created = library.lstat()
                    imported = import_received_handoff(source_folder, library, report, confirmed=True)
            except (BadZipFile, OSError, ValueError, RuntimeError, RecursionError, NotImplementedError):
                if created is not None:
                    try:
                        # Do not remove a different folder or one that now contains records.
                        if os.path.samestat(created, library.lstat()):
                            library.rmdir()
                    except OSError:
                        pass
                messagebox.showerror("无法导入交接",
                                     "请重新检查交接 ZIP、依赖和本地库。", parent=window)
                return
            action.configure(state="disabled")
            panel.nametowidget("heading").configure(
                text=f"已导入 {imported} 项到本地 MOD 库。未启用任何 MOD。\n"
                     f"已验证的记录存放在：{library}\n"
                     + ("原交接 ZIP 未修改。" if single_file else "原 ZIP 仍在交接文件夹。")
                     + "可另存作者的精确版本与启停，无需回库重新选择。")
            offer_reviewed_preset()
            if not single_file and on_received_preset is not None:
                on_received_preset(Path(selected) / "preset.json", reviewed_preset_digest)
            if on_import is not None:
                on_import()
            if on_return is not None:
                def return_to_library():
                    window.destroy()
                    on_return()

                close.configure(text="返回本地 MOD 库", command=return_to_library)

        action = ttk.Button(panel, name="import_matches", text="导入匹配项…", command=confirm_import)
        action.grid(row=2, column=0, sticky="w")


def choose_handoff(window, library, preset, *, single_file=False):
    from tkinter import filedialog, messagebox

    if not messagebox.askyesno(
        "确认有权分享",
        "只可交接你自己制作或明确获准再分发的 MOD。MIRA 不判断授权。\n"
        "原 ZIP 会逐字节复制，不会更改其中的许可说明。你确认有权分享将要选择的所有包吗？",
        parent=window,
    ):
        return
    archives = filedialog.askopenfilenames(parent=window, title="选择每个精确条目的原始 MOD ZIP",
                                          filetypes=[("普通 MOD ZIP", "*.zip")])
    if not archives:
        return
    if single_file:
        destination = filedialog.asksaveasfilename(
            parent=window, title="导出单个 MOD 交接 ZIP", defaultextension=".mira-mod-handoff.zip",
            filetypes=[("MIRA MOD 交接 ZIP", "*.mira-mod-handoff.zip")], confirmoverwrite=False,
        )
    else:
        destination = filedialog.askdirectory(parent=window, title="选择新的空文件夹", mustexist=True)
    if not destination:
        return
    try:
        export = export_original_archive if single_file else export_original_packages
        count = export(library, preset, archives, destination, redistribution_confirmed=True)
    except FileExistsError:
        messagebox.showerror("无法导出交接文件", "文件已存在，未覆盖。请另选文件名。", parent=window)
        return
    except (BadZipFile, ValueError) as error:
        messagebox.showerror("无法导出交接文件", str(error), parent=window)
        return
    except (OSError, RecursionError, NotImplementedError):
        messagebox.showerror("无法导出交接文件", "请检查原 ZIP 和空文件夹；没有覆盖现有文件。", parent=window)
        return
    location = "保存文件" if single_file else "保存目录"
    receive = "接收者可直接使用「检查收到的交接 ZIP」，不用解压。\n" if single_file else ""
    messagebox.showinfo("已导出本地交接文件",
                        f"已复制预设和 {count} 个原始 ZIP。\n{location}：{destination}\n{receive}"
                        "未上传、未启用，也未修改游戏。", parent=window)


def choose_and_import(root, parent):
    from tkinter import filedialog, messagebox

    selected = filedialog.askopenfilename(parent=root, title="选择仅含数据的 MOD ZIP",
                                          filetypes=[("MOD ZIP", "*.zip")])
    if not selected:
        return
    try:
        library = _private_parent(parent) / LIBRARY_NAME
        library.mkdir(mode=0o700, exist_ok=True)
        _private_parent(library)
        result = import_package(Path(selected), library)
    except (BadZipFile, OSError, ValueError, RecursionError, NotImplementedError) as error:
        messagebox.showerror("未能导入 MOD", str(error), parent=root)
        return
    messagebox.showinfo("MOD 已导入预览库",
                        f"{result['id']} · 版本 {result['version']}\n未启用，未写入游戏。", parent=root)
    return result


def add_mod_import_button(parent_widget, root, private_parent):
    """Add an opt-in button; a Windows caller must supply a user-private ACL."""
    from tkinter import ttk

    ttk.Button(parent_widget, text="本地 MOD 库", name="local_mod_library",
               command=lambda: show_library(root, private_parent)).pack(side="left", padx=(0, 8))
    return ttk.Button(parent_widget, text="导入 MOD", name="import_mod",
                      command=lambda: choose_and_import(root, private_parent))
