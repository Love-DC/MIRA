"""Test the real bundled composition logic and Tk widgets (with a display)."""

import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import tkinter as tk
import unittest
from unittest.mock import Mock, patch

from composer_ui import Composer, DEFAULT_PARENT, NO_FOG, inspect, preview_args, save_new_selection, save_selection


class ComposerTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name)
        self.parent = folder / "parent.json"
        shutil.copyfile(DEFAULT_PARENT, self.parent)
        self.original = self.parent.read_bytes()
        self.child = folder / "my & version.json"
        self.engine = folder / "trusted Godot.exe"
        self.engine.touch()
        self.engine.chmod(0o700)

    def test_paired_creator_exports_only_unsaved_supported_changes(self):
        from assembly_mod_profile import import_assembly_mod
        from zipfile import ZipFile
        root, ui = self.make_window(paired_root=self.parent.parent)
        root.update()
        self.assertTrue(ui.export_mod_button.winfo_viewable())
        _, plain = self.make_window()
        self.assertFalse(hasattr(plain, "export_mod_button"))
        target = self.parent.parent / "creator.zip"
        library = self.parent.parent / "library"
        library.mkdir(mode=0o700)
        with patch("composer_ui.ModExportIDDialog") as mod_id, \
                patch("composer_ui.simpledialog.askinteger", return_value=2), \
                patch("composer_ui.filedialog.asksaveasfilename") as picker:
            ui.export_mod_button.invoke()
            self.assertIn("没有可导出", ui.status.get())
            ui.scout_names = ("A", "B")
            ui.export_mod_button.invoke()
            self.assertIn("请用「分享作品", ui.status.get())
            mod_id.assert_not_called()
            ui.fog.set(NO_FOG)
            ui._preview()
            mod_id.return_value.result = None
            ui.export_mod_button.invoke()
            picker.assert_not_called()
            mod_id.return_value.result = "studio.clear_fog"
            picker.return_value = ""
            ui.export_mod_button.invoke()
            self.assertFalse(target.exists())
            picker.return_value = str(self.parent.with_suffix(".mira-assembly.zip"))
            ui.export_mod_button.invoke()
            self.assertIn("不是", ui.status.get())
            picker.return_value = str(target)
            ui.export_mod_button.invoke()
            self.assertIn("未保存组合", ui.status.get())
            original = target.read_bytes()
            ui.export_mod_button.invoke()
            self.assertEqual(target.read_bytes(), original)
            self.assertIn("未覆盖", ui.status.get())
        self.assertEqual(self.parent.read_bytes(), self.original)
        self.assertIsNone(ui.saved_preview)
        chosen = import_assembly_mod(target, library)
        self.assertEqual((chosen.mod_id, chosen.version), ("studio.clear_fog", 2))
        with ZipFile(target) as package:
            payload = json.loads(package.read("studio.clear_fog.json"))
            self.assertEqual(payload["assembly_selection"], {"fog": None})
            self.assertNotIn("scout_names", payload)

    def test_creator_copies_the_explicit_export_reference_but_refuses_a_same_stamp_replacement(self):
        from assembly_mod_profile import export_assembly_mod, verify_package

        bundle, _player = self.make_paired_player()
        root, ui = self.make_window(paired_root=bundle)
        root.update()
        root.clipboard_clear()
        root.clipboard_append("原剪贴板")
        self.assertFalse(ui.copy_mod_reference_button.winfo_ismapped())
        target = self.parent.with_name("给朋友的模组.zip")
        ui.fog.set(NO_FOG)
        ui.fog.event_generate("<<ComboboxSelected>>")
        root.update()
        with (patch("composer_ui.ModExportIDDialog") as dialog,
              patch("composer_ui.simpledialog.askinteger", return_value=7),
              patch("composer_ui.filedialog.asksaveasfilename", return_value=str(target)),
              patch("composer_ui.subprocess.Popen") as player):
            dialog.return_value.result = "friend.first"
            ui.export_mod_button.invoke()
            root.update()
            self.assertTrue(ui.copy_mod_reference_button.winfo_ismapped())
            self.assertEqual(root.clipboard_get(), "原剪贴板")
            record = verify_package(target)
            ui.copy_mod_reference_button.invoke()
            self.assertEqual(root.clipboard_get(), f"id=friend.first\nversion=7\nsha256={record['sha256']}")
            self.assertNotIn(str(target.parent), root.clipboard_get())
            self.assertIn("仍需发送 ZIP", ui.status.get())

            # Replace the archive in place with another valid, same-length MOD;
            # identical path/stat metadata must not fool the exact reference.
            replacement = self.parent.with_name("replacement.zip")
            export_assembly_mod(replacement, "friend.other", 7, {"fog": None})
            attrs = target.stat()
            stamp = ui._mod_export_stamp(target)
            self.assertEqual(replacement.stat().st_size, attrs.st_size)
            target.write_bytes(replacement.read_bytes())
            os.utime(target, ns=(attrs.st_atime_ns, attrs.st_mtime_ns))
            self.assertEqual(ui._mod_export_stamp(target), stamp)
            root.clipboard_clear()
            root.clipboard_append("拒绝后保留")
            ui.copy_mod_reference_button.invoke()
            root.update()
            self.assertEqual(root.clipboard_get(), "拒绝后保留")
            self.assertIn("未复制版本标识", ui.status.get())
            self.assertFalse(ui.copy_mod_reference_button.winfo_ismapped())
            player.assert_not_called()
        self.assertEqual(self.parent.read_bytes(), self.original)
        self.assertFalse(self.child.exists())

    def test_author_optional_support_export_matches_a_fresh_recipient_workflow(self):
        from composer_ui import LocalModDialog
        from tools import mod_creator
        from zipfile import ZipFile

        folder = self.child.parent
        archive = folder / "main.zip"
        library = folder / "receiver-library"
        library.mkdir(mode=0o700)
        bundle, _player = self.make_paired_player()
        author_root, author = self.make_window(paired_root=bundle)
        author_root.geometry("481x439")
        author.fog.set(NO_FOG)
        author.fog.event_generate("<<ComboboxSelected>>")
        author_root.update()
        self.assertTrue(author.export_support_mod_button.winfo_viewable())
        self.assertLessEqual(author.export_support_mod_button.winfo_rootx() - author_root.winfo_rootx()
                             + author.export_support_mod_button.winfo_width(), author_root.winfo_width())

        def support_archive(stem, **fields):
            record = folder / (stem + ".json")
            record.write_text(json.dumps({"schema": 1, "id": "studio.core", "version": 2,
                                          "provider": "content", "default_enabled": False, **fields}),
                              encoding="utf-8")
            payload, descriptor = mod_creator.validate(record)
            destination = record.with_suffix(".zip")
            destination.write_bytes(mod_creator.archive(payload, descriptor))
            return destination, descriptor["sha256"]

        support, support_sha = support_archive("validated", work_time_factor=1.25)
        other_bytes = support_archive("other-same-version", work_time_factor=0.75)[0].read_bytes()
        wrong, _ = support_archive("not-a-leaf", requires={"studio.other": 1})
        original = support.read_bytes()

        def author_export(choice, *, mutate=False):
            def ask_version(*_args, **_kwargs):
                if mutate:
                    support.write_bytes(other_bytes)
                return 1
            with patch("composer_ui.filedialog.askopenfilename", return_value=choice), \
                    patch("composer_ui.ModExportIDDialog") as id_dialog, \
                    patch("composer_ui.simpledialog.askinteger", side_effect=ask_version), \
                    patch("composer_ui.filedialog.asksaveasfilename", return_value=str(archive)) as save:
                id_dialog.return_value.result = "studio.work"
                author.export_support_mod_button.invoke()
                if choice == str(support):
                    message = id_dialog.call_args.args[2]
                    self.assertIn("需要 studio.core 版本 2", message)
                    self.assertIn("不代表签名", message)
                    save.assert_called_once()
                else:
                    save.assert_not_called()

        author_export("")
        self.assertFalse(archive.exists())
        author_export(str(wrong))
        self.assertIn("不支持嵌套依赖", author.status.get())
        self.assertFalse(archive.exists())
        try:
            author_export(str(support), mutate=True)
            self.assertIn("在预览后已变化", author.status.get())
            self.assertFalse(archive.exists())
        finally:
            support.write_bytes(original)
        author_export(str(support))
        self.assertIn("请一并发送原支持 ZIP", author.status.get())
        self.assertTrue(archive.is_file())
        self.assertEqual(support.read_bytes(), original)
        self.assertEqual(list(library.iterdir()), [])
        with ZipFile(archive) as packed:
            data = json.loads(packed.read("studio.work.json"))
            self.assertEqual(data["requires"], {"studio.core": 2})
            self.assertEqual(data["assembly_selection"], {"fog": None})

        root, receiver = self.make_window(paired_root=bundle, mod_library=library)
        root.geometry("481x439")
        initial = receiver._draft_selection()
        with patch("composer_ui.filedialog.askopenfilename", return_value=str(archive)):
            receiver.import_mod_button.invoke()
        self.assertEqual(receiver._draft_selection(), initial)
        errors = []

        def inspect(support_mode, attempt=0):
            dialog = next((w for w in receiver.winfo_children() if isinstance(w, LocalModDialog)
                           and w.choose_dependency == support_mode), None)
            controls = (dialog, dialog.selector) if dialog is not None else ()
            if controls and support_mode:
                controls += (dialog.import_support_button,)
            mapped = controls and all(w.winfo_viewable() and w.winfo_width() > 1 for w in controls)
            if not mapped and attempt < 30:
                root.after(50, lambda: inspect(support_mode, attempt + 1))
                return
            if dialog is None:
                errors.append(AssertionError("receiver chooser did not appear"))
                root.destroy()
                return
            try:
                self.assertTrue(mapped, "recipient controls did not map")
                if support_mode:
                    self.assertEqual(dialog.choices, [])
                    with patch("composer_ui.filedialog.askopenfilename", return_value=str(support)):
                        dialog.import_support_button.invoke()
                    self.assertEqual(dialog.selector.current(), -1)
                    self.assertEqual([choice.sha256 for choice in dialog.choices], [support_sha])
                    dialog.selector.current(0)
                    dialog.selector.event_generate("<<ComboboxSelected>>")
                    self.assertIn("迷雾 基础→关闭", dialog.effect.get())
                    self.assertEqual(receiver._draft_selection(), initial)
                else:
                    self.assertIn("studio.core 版本 2", dialog.effect.get())
                    root.after(60, lambda: inspect(True))
                dialog.ok()
            except Exception as exc:
                errors.append(exc)
                dialog.cancel()

        with patch("composer_ui.subprocess.Popen") as launch:
            root.after(60, lambda: inspect(False))
            receiver.apply_mod_button.invoke()
            if errors:
                raise errors[0]
            self.assertEqual(receiver._draft_selection(), {**initial, "fog": None})
            self.assertEqual(support.read_bytes(), original)
            self.assertEqual(self.parent.read_bytes(), self.original)
            self.assertFalse(self.child.exists())
            launch.assert_not_called()

    def test_creator_export_checks_first_id_before_version_or_path(self):
        from composer_ui import ModExportIDDialog
        from tools import mod_creator
        from zipfile import ZipFile

        folder = self.child.parent
        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.geometry("481x439")
        ui = Composer(root, paired_root=folder)
        self.assertIsNone(ui.parent_path)
        ui.fog.set(NO_FOG)
        ui.fog.event_generate("<<ComboboxSelected>>")
        updated = ui._draft_selection()
        manifest = folder / "support.json"
        manifest.write_text(json.dumps({"schema": 1, "id": "studio.core", "version": 2,
                                        "provider": "content", "default_enabled": False}), encoding="utf-8")
        payload, record = mod_creator.validate(manifest)
        support = folder / "support.zip"
        support.write_bytes(mod_creator.archive(payload, record))
        valid = "a" * 20 + "." + "b" * 27
        self.assertEqual(len(valid), 48)

        def bytes_at_destination():
            return {p.name: p.read_bytes() for p in folder.iterdir() if p.is_file()}

        for linked, button in ((False, ui.export_mod_button), (True, ui.export_support_mod_button)):
            for cancel in (True, False):
                with self.subTest(linked=linked, cancel=cancel):
                    before = bytes_at_destination()
                    output = folder / ("linked.zip" if linked else "default.zip")
                    errors = []
                    with patch("composer_ui.filedialog.askopenfilename", return_value=str(support)) as choose, \
                            patch("composer_ui.simpledialog.askinteger", return_value=7) as version, \
                            patch("composer_ui.filedialog.asksaveasfilename", return_value=str(output)) as save:
                        def enter(attempt=0):
                            dialog = next((w for w in ui.winfo_children() if isinstance(w, ModExportIDDialog)), None)
                            entry = getattr(dialog, "entry", None)
                            ready = (dialog is not None and entry is not None and dialog.winfo_viewable()
                                     and entry.winfo_viewable() and entry.winfo_width() > 1)
                            if not ready and attempt < 30:
                                root.after(50, lambda: enter(attempt + 1))
                                return
                            if dialog is None:
                                errors.append(AssertionError("export ID dialog did not appear"))
                                root.destroy()
                                return
                            try:
                                self.assertTrue(ready, "export ID entry did not map")
                                invalid = ["我的无雾版本", "uf.clear", valid + "x"]
                                if linked:
                                    invalid.append("studio.core")
                                for value in invalid:
                                    entry.delete(0, "end")
                                    entry.insert(0, value)
                                    dialog.ok()
                                    self.assertTrue(dialog.winfo_exists())
                                    self.assertEqual(entry.get(), value)
                                    self.assertTrue(dialog.error.get())
                                    version.assert_not_called()
                                    save.assert_not_called()
                                if cancel:
                                    dialog.cancel()
                                else:
                                    entry.delete(0, "end")
                                    entry.insert(0, valid)
                                    self.assertEqual(entry.get(), valid)
                                    dialog.ok()
                            except Exception as error:
                                errors.append(error)
                                if dialog.winfo_exists():
                                    dialog.cancel()

                        root.after(60, enter)
                        button.invoke()
                        if errors:
                            raise errors[0]
                        self.assertEqual(choose.call_count, int(linked))
                        if cancel:
                            version.assert_not_called()
                            save.assert_not_called()
                            self.assertEqual(bytes_at_destination(), before)
                        else:
                            version.assert_called_once()
                            save.assert_called_once()
                            with ZipFile(output) as package:
                                data = json.loads(package.read(valid + ".json"))
                                self.assertEqual((data["id"], data["version"]), (valid, 7))
                                self.assertEqual(data["requires"], {"studio.core": 2} if linked else {})
                    self.assertEqual(ui._draft_selection(), updated)
                    self.assertIsNone(ui.saved_preview)
                    self.assertEqual(support.read_bytes(), before[support.name])

    def test_explicit_package_derivation_keeps_source_and_binds_original_fingerprint(self):
        from hashlib import sha256
        import share_assembly

        original_recipe = json.loads(self.original)
        package = self.child.with_name("source" + share_assembly.SUFFIX)
        output = self.child.with_name("derived" + share_assembly.SUFFIX)
        recipe = {**original_recipe, "routes": "creator.missing_routes"}
        raw = share_assembly._archive({share_assembly.RECIPE: json.dumps(recipe).encode()})
        package.write_bytes(raw)
        offer = share_assembly.inspect_missing_component(package)
        self.assertEqual((offer.slot, offer.missing_id), ("routes", "creator.missing_routes"))
        self.assertIn(original_recipe["routes"], offer.replacements)
        self.assertEqual(offer.source_sha256, sha256(raw).hexdigest())
        with self.assertRaises(ValueError):
            share_assembly.open_work(package, self.child.parent / "refused")
        with self.assertRaises(ValueError):
            share_assembly.derive_missing_component(
                package, output, slot="fog", replacement="none", expected_source_sha256=offer.source_sha256)
        self.assertFalse(output.exists())
        share_assembly.derive_missing_component(
            package, output, slot="routes", replacement=original_recipe["routes"],
                expected_source_sha256=offer.source_sha256)
        received = share_assembly.open_work(output, self.child.parent / "derived")
        self.assertEqual(json.loads(received.composition.read_bytes()), original_recipe)
        self.assertEqual(received.declared_upstream, sha256(raw).hexdigest())
        previous = output.read_bytes()
        with self.assertRaises(FileExistsError):
            share_assembly.derive_missing_component(
                package, output, slot="routes", replacement=original_recipe["routes"],
                expected_source_sha256=offer.source_sha256)
        self.assertEqual(output.read_bytes(), previous)
        self.assertEqual(package.read_bytes(), raw)

    def test_explicit_package_derivation_rejects_archive_path_before_output(self):
        from zipfile import ZipFile
        import share_assembly

        original = json.loads(self.original)
        package = self.child.with_name("unsafe" + share_assembly.SUFFIX)
        output = self.child.with_name("blocked" + share_assembly.SUFFIX)
        with ZipFile(package, "w") as archive:
            archive.writestr(share_assembly.RECIPE,
                             json.dumps({**original, "routes": "creator.missing_routes"}))
            archive.writestr("../lineage.json", b"{}")
        with self.assertRaises(ValueError):
            share_assembly.derive_missing_component(
                package, output, slot="routes", replacement=original["routes"], expected_source_sha256="0" * 64)
        self.assertFalse(output.exists())

    def test_package_recovery_offer_rejects_changed_source_and_offers_no_partial_fix(self):
        import share_assembly
        recipe = {**json.loads(self.original), "routes": "creator.first_missing"}
        package = self.child.with_name("source" + share_assembly.SUFFIX)
        output = self.child.with_name("blocked" + share_assembly.SUFFIX)

        def write(recipe):
            package.write_bytes(share_assembly._archive({share_assembly.RECIPE: json.dumps(recipe).encode()}))

        write(recipe)
        offer = share_assembly.inspect_missing_component(package)
        self.assertTrue(offer.replacements)
        write({**recipe, "routes": "creator.changed_missing"})
        with self.assertRaisesRegex(ValueError, "package changed"):
            share_assembly.derive_missing_component(
                package, output, slot=offer.slot, replacement=offer.replacements[0],
                expected_source_sha256=offer.source_sha256)
        self.assertFalse(output.exists())
        write({**recipe, "fog": "creator.second_missing"})
        incomplete = share_assembly.inspect_missing_component(package)
        self.assertEqual(incomplete.replacements, ())
        with self.assertRaises(ValueError):
            share_assembly.derive_missing_component(
                package, output, slot=incomplete.slot, replacement=offer.replacements[0],
                expected_source_sha256=incomplete.source_sha256)
        self.assertFalse(output.exists())

    def test_recovery_copy_cancel_and_save_leave_active_draft_untouched(self):
        from hashlib import sha256
        from types import SimpleNamespace
        import share_assembly

        original = json.loads(self.original)
        recipe = {**original, "routes": "creator.missing_routes"}
        package = self.child.with_name("received" + share_assembly.SUFFIX)
        output = self.child.with_name("recovered" + share_assembly.SUFFIX)
        raw = share_assembly._archive({share_assembly.RECIPE: json.dumps(recipe).encode()})
        package.write_bytes(raw)
        active = object()
        draft = {"changed": True}
        ui = SimpleNamespace(_recoverable_package=package, status=Mock(), parent_value=active,
                             saved_preview=object(), _draft_state=lambda: draft,
                             _clean_draft={}, _load=Mock(), _play=Mock())
        preview = ui.saved_preview
        with (patch("composer_ui.RecoverPackageDialog") as dialog,
              patch("composer_ui.filedialog.asksaveasfilename") as picker):
            dialog.return_value.result = None
            Composer._derive_recovery_copy(ui)
            picker.assert_not_called()
            self.assertFalse(output.exists())
            dialog.return_value.result = original["routes"]
            picker.return_value = ""
            Composer._derive_recovery_copy(ui)
            self.assertFalse(output.exists())
            picker.return_value = str(output)
            Composer._derive_recovery_copy(ui)
        self.assertIs(ui.parent_value, active)
        self.assertIs(ui.saved_preview, preview)
        self.assertEqual(draft, {"changed": True})
        self.assertEqual(package.read_bytes(), raw)
        ui._load.assert_not_called()
        ui._play.assert_not_called()
        received = share_assembly.open_work(output, self.child.parent / "reopened")
        self.assertEqual(received.declared_upstream, sha256(raw).hexdigest())
        self.assertEqual(json.loads(received.composition.read_bytes()), original)

    def test_cold_open_unavailable_component_offers_next_steps_and_keeps_draft(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        import share_assembly

        # Exercise both real parsers, without a Tk display or an existing saved preview.
        composition = {**json.loads(self.original), "routes": "creator.faster_routes"}
        payload = json.dumps(composition).encode("utf-8")
        self.child.write_bytes(payload)
        package = self.child.with_name("received" + share_assembly.SUFFIX)
        package.write_bytes(share_assembly._archive({share_assembly.RECIPE: payload}))
        original = {source: source.read_bytes() for source in (self.child, package)}
        draft = object()
        ui = SimpleNamespace(status=Mock(), parent_value=draft, _imports={})
        ui._load = lambda *args, **kwargs: Composer._load(ui, *args, **kwargs)
        ui._open_package = lambda *args, **kwargs: Composer._open_package(ui, *args, **kwargs)

        with patch("composer_ui.messagebox.askokcancel") as confirm:
            for source, label in ((self.child, "组合"), (package, "作品包")):
                with self.subTest(label=label):
                    with patch("composer_ui.filedialog.askopenfilename", return_value=str(source)):
                        Composer._open(ui)
                    message = ui.status.set.call_args.args[0]
                    self.assertIn(f"未打开{label}：当前创作者版本无法使用所需的寻路组件", message)
                    self.assertIn("从可信来源获取与作者相同的完整创作者版本", message)
                    self.assertIn("请作者用内置组件另存一份", message)
                    self.assertIn("当前草稿未改动", message)
                    self.assertIn("技术详情：routes: unknown provider", message)
                    self.assertIs(ui.parent_value, draft)
                    self.assertEqual(ui._imports, {})
                    self.assertEqual(source.read_bytes(), original[source])
            confirm.assert_not_called()

    def test_saved_play_reports_only_the_current_childs_early_nonzero_exit(self):
        from types import SimpleNamespace
        from unittest.mock import Mock

        status = SimpleNamespace(value="")
        status.get = lambda: status.value
        status.set = lambda message: setattr(status, "value", message)
        child = Mock()
        ui = SimpleNamespace(preview_configured=True, saved_preview=(self.parent, {}),
                             saved_names=(), godot=self.engine, paired_root=None,
                             preview_process=None, status=status, after=Mock(),
                             _saved_preview_timer=None, _preview_running=lambda: False)
        ui._cancel_saved_preview_timer = lambda: Composer._cancel_saved_preview_timer(ui)
        ui._start_preview = lambda *_: setattr(ui, "preview_process", child)
        ui._check_saved_preview_start = lambda *args: Composer._check_saved_preview_start(ui, *args)

        with patch("composer_ui.load_display_names", return_value=((), False)), \
                patch("composer_ui.preview_args", return_value=[str(self.engine)]):
            Composer._play(ui)
        delay, callback, process, pending = ui.after.call_args.args
        self.assertGreater(delay, 0)
        self.assertIs(process, child)
        self.assertEqual(status.get(), pending)

        for exit_code in (None, 0):
            child.poll.return_value = exit_code
            callback(process, pending)
            self.assertEqual(status.get(), pending)
        child.poll.return_value = 1
        ui.preview_process = Mock()
        callback(process, pending)
        self.assertEqual(status.get(), pending)
        ui.preview_process = child
        status.set("改动未保存。")
        callback(process, pending)
        self.assertEqual(status.get(), "改动未保存。")
        status.set(pending)
        callback(process, pending)
        self.assertIn("试玩播放器提前退出（退出码 1）", status.get())
        self.assertIn("作品和当前草稿未改动", status.get())
        self.assertIn("请检查配套播放器是否完整", status.get())
        self.assertEqual(self.parent.read_bytes(), self.original)

    def test_destroy_cancels_pending_saved_play_check_without_stopping_player(self):
        root, ui = self.make_window(godot=self.engine)
        with patch("tkinter.filedialog.asksaveasfilename", return_value=str(self.child)):
            ui.save_button.invoke()
        with patch("composer_ui.subprocess.Popen") as process:
            child = process.return_value
            child.poll.return_value = None
            ui.play_button.invoke()
            process.assert_called_once()
            timer = ui._saved_preview_timer
            self.assertIsNotNone(timer)
            self.assertIn(timer, root.tk.splitlist(root.tk.call("after", "info")))
            ui.destroy()
            self.assertNotIn(timer, root.tk.splitlist(root.tk.call("after", "info")))
            child.terminate.assert_not_called()
            child.kill.assert_not_called()
            child.wait.assert_not_called()
        self.assertTrue(self.child.exists())

    def test_backend_shares_cli_validation_and_refuses_overwriting(self):
        value, routes, fog, terrain = inspect(self.parent)
        self.assertEqual(value, json.loads(self.original))
        self.assertEqual(routes, ("external", "grid_astar"))
        self.assertEqual(fog, ("shadow_fog", "simple_fog", NO_FOG))
        self.assertEqual(terrain, ("canal_crossings", "chunk_map"))
        error = save_selection(self.parent, self.child, "simple_fog", NO_FOG)
        self.assertIn("expected routes.cardinal contract 1", error)
        self.assertFalse(self.child.exists())
        self.assertIsNone(save_selection(self.parent, self.child, "external", NO_FOG))
        after = self.child.read_bytes()
        self.assertEqual(json.loads(after), {**value, "routes": "external", "fog": None})
        self.assertIn("output already exists", save_selection(self.parent, self.child, "grid_astar", "simple_fog"))
        self.assertEqual(self.child.read_bytes(), after)
        self.assertEqual(self.parent.read_bytes(), self.original)

    def test_preview_arguments_are_local_fixed_and_refuse_modified_selection(self):
        save_selection(self.parent, self.child, "external", NO_FOG)
        saved = json.loads(self.child.read_bytes())
        args = preview_args(self.engine, self.child, saved)
        self.assertEqual(args, [str(self.engine), "--path", str(DEFAULT_PARENT.parent),
                                "--", "--composition", str(self.child)])
        for unconfigured in (None, Path("godot"), self.engine.with_suffix(".missing")):
            with self.subTest(engine=unconfigured), self.assertRaises(ValueError):
                preview_args(unconfigured, self.child, saved)
        self.child.write_text(json.dumps({**saved, "fog": "simple_fog"}), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "组合有变化"):
            preview_args(self.engine, self.child, saved)

    def test_parentless_save_requires_no_json_template_or_existing_parent(self):
        from compose_demo import new_selection

        original = json.loads(DEFAULT_PARENT.read_bytes())
        self.assertEqual(new_selection(), original)
        candidate = {**new_selection(), "routes": "external", "fog": None}
        with patch("composer_ui.compose._read_composition",
                   side_effect=AssertionError("parentless mode tried reading a JSON template")):
            self.assertIsNone(save_new_selection(self.child, candidate))
            self.assertIn("output already exists", save_new_selection(self.child, original))
        self.assertEqual(json.loads(self.child.read_bytes()), candidate)
        self.assertEqual(self.parent.read_bytes(), self.original)

    def make_window(self, *, godot=None, preview_available=True, paired_root=None, mod_library=None,
                    allow_library_choice=False, field_editor_factory=None):
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            if os.environ.get("MIRA_REQUIRE_COMPOSER_DISPLAY") == "1":
                raise
            self.skipTest(f"Tk display unavailable: {exc}")
        self.addCleanup(root.destroy)
        ui = Composer(root, self.parent, godot=godot, preview_available=preview_available,
                      paired_root=paired_root, mod_library=mod_library, allow_library_choice=allow_library_choice,
                      field_editor_factory=field_editor_factory)
        root.update()
        self.assertTrue(ui.winfo_viewable())
        return root, ui

    def test_save_and_share_start_beside_the_visible_work_not_the_extracted_recipe(self):
        from share_assembly import SUFFIX, pack

        _root, ui = self.make_window()
        with patch("tkinter.filedialog.asksaveasfilename", return_value="") as dialog:
            ui.save_button.invoke()
        self.assertEqual(dialog.call_args.kwargs["initialdir"], str(self.parent.parent))

        received_folder = self.parent.parent / "received"
        received_folder.mkdir()
        package = pack(self.parent, received_folder / ("friend" + SUFFIX))
        before = package.read_bytes()
        with patch("tkinter.filedialog.askopenfilename", return_value=str(package)):
            ui.open_button.invoke()
        self.assertNotEqual(ui.parent_path.parent, received_folder)
        for button in (ui.save_button, ui.share_button):
            with patch("tkinter.filedialog.asksaveasfilename", return_value="") as dialog:
                button.invoke()
            self.assertEqual(dialog.call_args.kwargs["initialdir"], str(received_folder))
        self.assertEqual(package.read_bytes(), before)
        self.assertEqual(list(received_folder.iterdir()), [package])

        ui.new_button.invoke()
        with patch("tkinter.filedialog.asksaveasfilename", return_value="") as dialog:
            ui.save_button.invoke()
        self.assertIsNone(dialog.call_args.kwargs["initialdir"])

    def test_edited_standalone_copy_keeps_its_last_output_directory_until_switch(self):
        root, ui = self.make_window(godot=self.engine)
        output_folder = self.parent.parent / "my versions"
        output_folder.mkdir()
        first = output_folder / "my-first.json"
        with patch("tkinter.filedialog.asksaveasfilename", return_value=str(first)):
            ui.save_button.invoke()
        self.assertTrue(first.is_file())
        before = first.read_bytes()
        original_fog = ui.fog.get()
        ui.fog.set(next(value for value in ui.fog["values"] if value != original_fog))
        ui.fog.event_generate("<<ComboboxSelected>>")
        root.update()
        self.assertTrue(ui.play_button.instate(["disabled"]))
        self.assertTrue(ui.share_button.instate(["disabled"]))
        with patch("tkinter.filedialog.asksaveasfilename", return_value="") as dialog:
            ui.save_button.invoke()
        self.assertEqual(dialog.call_args.kwargs["initialdir"], str(output_folder))
        self.assertEqual(first.read_bytes(), before)
        self.assertEqual(list(output_folder.iterdir()), [first])
        with (patch("tkinter.filedialog.askopenfilename", return_value=str(self.parent)),
              patch("tkinter.messagebox.askokcancel", return_value=True)):
            ui.open_button.invoke()
        with patch("tkinter.filedialog.asksaveasfilename", return_value="") as dialog:
            ui.save_button.invoke()
        self.assertEqual(dialog.call_args.kwargs["initialdir"], str(self.parent.parent))

    def test_local_saved_copy_becomes_playable_after_reverting_all_component_choices(self):
        root, ui = self.make_window(godot=self.engine)

        def choose(widget, value):
            widget.current(list(widget["values"]).index(value))
            widget.event_generate("<<ComboboxSelected>>")
            root.update()

        choose(ui.routes, "external")  # Save a copy distinctly different from the parent.
        with patch("tkinter.filedialog.asksaveasfilename", return_value=str(self.child)):
            ui.save_button.invoke()
        expected = self.child.read_bytes()
        saved_fog = ui.fog.get()
        choose(ui.routes, "grid_astar")
        choose(ui.fog, next(item for item in ui.fog["values"] if item != saved_fog))
        choose(ui.routes, "external")
        self.assertTrue(ui.play_button.instate(["disabled"]))
        self.assertTrue(ui.share_button.instate(["disabled"]))
        choose(ui.fog, saved_fog)
        self.assertTrue(ui.play_button.instate(["!disabled"]))
        self.assertTrue(ui.share_button.instate(["!disabled"]))
        self.assertEqual(ui.saved_preview[0], self.child)
        self.assertIn("无需另存", ui.status.get())

        # No invocation happens on revert, and an explicit click still reads
        # and checks the restored file rather than launching the parent.
        with patch("composer_ui.subprocess.Popen") as start:
            start.assert_not_called()
            ui.play_button.invoke()
            start.assert_called_once()
            self.assertIn(str(self.child), start.call_args.args[0])
            start.return_value.poll.return_value = 0
            self.child.write_bytes(self.original)
            start.reset_mock()
            ui.play_button.invoke()
            start.assert_not_called()
            self.assertTrue(ui.status.get().startswith("未启动试玩"))
        self.assertEqual(self.parent.read_bytes(), self.original)
        self.assertNotEqual(expected, self.child.read_bytes())
        ui.new_button.invoke()
        self.assertIsNone(ui.saved_preview)
        self.assertTrue(ui.play_button.instate(["disabled"]))

    def test_received_work_can_play_and_share_again_after_reverting_draft_choices(self):
        from share_assembly import SUFFIX, pack

        root, ui = self.make_window(godot=self.engine)
        package = pack(self.parent, self.parent.with_name("friend" + SUFFIX))
        before = package.read_bytes()
        with patch("tkinter.filedialog.askopenfilename", return_value=str(package)):
            ui.open_button.invoke()
        self.assertIsNotNone(ui.import_origin)
        saved = ui.saved_preview
        original_fog = ui.fog.get()
        changed_fog = next(option for option in ui.fog["values"] if option != original_fog)
        ui.fog.set(changed_fog)
        ui.fog.event_generate("<<ComboboxSelected>>")
        root.update()
        self.assertTrue(ui.play_button.instate(["disabled"]))
        self.assertTrue(ui.share_button.instate(["disabled"]))
        ui.fog.set(original_fog)
        ui.fog.event_generate("<<ComboboxSelected>>")
        root.update()
        self.assertTrue(ui.play_button.instate(["!disabled"]))
        self.assertTrue(ui.share_button.instate(["!disabled"]))
        self.assertEqual(ui.saved_preview, saved)
        self.assertIn("无需另存", ui.status.get())
        self.assertEqual(package.read_bytes(), before)
        self.assertFalse(self.child.exists())

    def test_window_close_protects_unsaved_draft_without_writing_files(self):
        from unittest.mock import patch

        root, ui = self.make_window(preview_available=False)
        before = self.parent.read_bytes()
        close = lambda: root.tk.call(root.protocol("WM_DELETE_WINDOW"))
        with patch.object(root, "destroy") as destroy, patch("composer_ui.messagebox.askokcancel") as confirm:
            close()
            confirm.assert_not_called()
            destroy.assert_called_once()
            destroy.reset_mock()

            ui.new_button.invoke()
            ui.fog.set(NO_FOG)
            ui.fog.event_generate("<<ComboboxSelected>>")
            with patch("composer_ui.ScoutNameDialog") as dialog:
                dialog.return_value.result = ("河风", "砾光")
                ui.names_button.invoke()
            root.update()
            invalid = self.child.with_name("invalid-draft.json")
            invalid.write_text("{broken", encoding="utf-8")
            with patch("composer_ui.filedialog.askopenfilename", return_value=str(invalid)):
                ui.open_button.invoke()
            self.assertIn("未打开组合", ui.status.get())

            confirm.return_value = False
            close()
            self.assertEqual(confirm.call_args.kwargs["default"], "cancel")
            destroy.assert_not_called()
            self.assertEqual(ui.fog.get(), NO_FOG)
            self.assertEqual(ui.scout_names, ("河风", "砾光"))
            self.assertEqual(self.parent.read_bytes(), before)
            self.assertFalse(self.child.exists())

            confirm.return_value = True
            close()
            destroy.assert_called_once()
            self.assertFalse(self.child.exists())
            destroy.reset_mock()
            confirm.reset_mock()
            with patch("composer_ui.filedialog.asksaveasfilename", return_value=str(self.child)):
                ui.save_button.invoke()
            saved = self.child.read_bytes()
            close()
            confirm.assert_not_called()
            destroy.assert_called_once()
            self.assertEqual(self.child.read_bytes(), saved)
            self.assertEqual(self.parent.read_bytes(), before)

    def test_new_preserves_dirty_draft_until_explicit_discard(self):
        root, ui = self.make_window()
        original = self.parent.read_bytes()
        ui.fog.set(NO_FOG)
        ui.fog.event_generate("<<ComboboxSelected>>")
        root.update()
        with patch("composer_ui.messagebox.askokcancel", return_value=False) as confirm:
            ui.new_button.invoke()
            self.assertEqual(confirm.call_args.kwargs["default"], "cancel")
            self.assertEqual(ui.parent_path, self.parent)
            self.assertEqual(ui.fog.get(), NO_FOG)
            self.assertFalse(self.child.exists())
        with patch("composer_ui.messagebox.askokcancel", return_value=True) as confirm:
            ui.new_button.invoke()
            confirm.assert_called_once()
            self.assertIsNone(ui.parent_path)
            self.assertEqual(ui._draft_state(), ui._clean_draft)
        self.assertEqual(self.parent.read_bytes(), original)
        self.assertFalse(self.child.exists())

    def test_open_validates_before_prompting_and_keeps_dirty_draft_on_cancel(self):
        from share_assembly import SUFFIX, pack

        root, ui = self.make_window()
        self.child.write_bytes(self.original)
        work = self.child.with_name("friend" + SUFFIX)
        pack(self.child, work)
        bad_work = self.child.with_name("broken" + SUFFIX)
        bad_work.write_bytes(b"not a work package")
        bad_json = self.child.with_name("invalid.json")
        bad_json.write_bytes(b"not JSON")
        originals = {p: p.read_bytes() for p in (self.parent, self.child, work, bad_work, bad_json)}
        ui.fog.set(NO_FOG)
        ui.fog.event_generate("<<ComboboxSelected>>")
        root.update()
        dirty = ui._draft_state()
        imports = dict(ui._imports)

        def open_path(path):
            with patch("composer_ui.filedialog.askopenfilename", return_value=str(path)):
                ui.open_button.invoke()

        with patch("composer_ui.messagebox.askokcancel", return_value=False) as confirm:
            for bad in (bad_work, bad_json):
                open_path(bad)
                self.assertIn("未打开", ui.status.get())
                confirm.assert_not_called()
                self.assertEqual(ui._draft_state(), dirty)
            for good in (work, self.child):
                open_path(good)
                self.assertEqual(confirm.call_args.kwargs["default"], "cancel")
                self.assertIn("当前草稿保留", ui.status.get())
                self.assertEqual(ui.parent_path, self.parent)
                self.assertEqual(ui._draft_state(), dirty)
                self.assertEqual(ui._imports, imports)
            self.assertEqual(confirm.call_count, 2)
            confirm.reset_mock(return_value=True)
            confirm.return_value = True
            open_path(work)
            confirm.assert_called_once()
            self.assertEqual(ui.active_package, work)
            self.assertEqual(ui._draft_state(), ui._clean_draft)
        self.assertEqual({p: p.read_bytes() for p in originals}, originals)

    def test_selected_bundled_component_sources_are_readable_without_granting_work_rights(self):
        root, ui = self.make_window(paired_root=self.parent.parent)
        root.geometry("481x439")
        for control, value in ((ui.routes, "external"), (ui.fog, "shadow_fog")):
            control.current(list(control["values"]).index(value))
            control.event_generate("<<ComboboxSelected>>")
        root.update()

        button = next(widget for widget in ui.preview_label.master.winfo_children()
                      if widget.winfo_name() == "component_sources")
        canvas = ui.detail_canvas
        canvas.yview_moveto(button.winfo_y() / button.master.winfo_height())
        root.update()
        center = (button.winfo_rootx() + button.winfo_width() // 2,
                  button.winfo_rooty() + button.winfo_height() // 2)
        self.assertIs(root.winfo_containing(*center), button)

        def view_notices():
            button.invoke()
            root.update()
            window = next(widget for widget in root.winfo_children() if isinstance(widget, tk.Toplevel))
            panel = next(widget for frame in window.winfo_children() for widget in frame.winfo_children()
                         if widget.winfo_name() == "component_source_text")
            self.assertEqual(str(panel.cget("state")), "disabled")
            result = panel.get("1.0", "end")
            window.destroy()
            return result

        with patch("composer_ui.subprocess.Popen") as process:
            visible = view_notices()
            self.assertIn("c399ce63f1ed4da8bdbf3e2bbed8173b048d1a5a", visible)
            self.assertIn("691243e65969a377a0a69a0ebd53ea00205d36f3", visible)
            self.assertIn("Permission is hereby granted", visible)
            self.assertIn("CC0 1.0", visible)
            self.assertIn("不代表整张地图或收到的作品可再发布", visible)

            with patch("composer_ui.compose.DEMO", self.parent.parent):
                missing = view_notices()
            self.assertEqual(missing.count("无法读取随附的来源公告"), 2)
            self.assertNotIn("c399ce63f1ed4da8bdbf3e2bbed8173b048d1a5a", missing)
            for control, value in ((ui.routes, "grid_astar"), (ui.fog, NO_FOG)):
                control.current(list(control["values"]).index(value))
                control.event_generate("<<ComboboxSelected>>")

            fallback = view_notices()
            self.assertNotIn("GridSearch", fallback)
            self.assertNotIn("Shadowcasting", fallback)
            self.assertIn("不推断许可", fallback)
            self.assertIn("未加载迷雾组件", fallback)
            process.assert_not_called()
        self.assertEqual(self.parent.read_bytes(), self.original)
        self.assertFalse(self.child.exists())

    def test_new_creator_explains_active_components_without_inferring_unused_sources(self):
        root, ui = self.make_window()
        root.geometry("481x439")
        ui.new_button.invoke()
        root.update()
        self.assertIsNone(ui.parent_path)
        self.assertIn("Godot AStarGrid2D", ui.preview.get())
        self.assertIn("不考虑遮挡", ui.preview.get())
        self.assertNotIn("CC0", ui.preview.get())
        self.assertNotIn("MIT", ui.preview.get())
        for control, selected in ((ui.terrain, "双闸水道"), (ui.routes, "external"),
                                  (ui.fog, "shadow_fog"), (ui.fog, NO_FOG)):
            control.current(list(control["values"]).index(selected))
            control.event_generate("<<ComboboxSelected>>")
            root.update()
            preview = ui.preview.get()
            if selected == "双闸水道":
                self.assertIn("两道水道", preview)
            elif selected == "external":
                self.assertIn("四向广度优先（GridSearch · MIT）", preview)
                self.assertNotIn("Godot AStarGrid2D", preview)
            elif selected == "shadow_fog":
                self.assertIn("阻挡物遮住视野（Albert Ford · CC0 1.0）", preview)
            else:
                self.assertIn("不加载迷雾组件", preview)
                self.assertNotIn("CC0", preview)
        self.assertEqual((ui._draft_selection()["terrain"], ui._draft_selection()["routes"],
                          ui._draft_selection()["fog"]), ("canal_crossings", "external", None))
        self.assertIsNone(ui.saved_preview)
        self.assertEqual(self.parent.read_bytes(), self.original)

    def test_real_window_changes_two_choices_and_writes_separate_child(self):
        root, ui = self.make_window()
        self.assertIn("地图 默认山脊", ui.preview.get())
        self.assertIn("grid_astar", ui.preview.get())
        for control, selection in ((ui.routes, "external"), (ui.fog, NO_FOG)):
            control.current(list(control["values"]).index(selection))
            control.event_generate("<<ComboboxSelected>>")
            root.update()
        self.assertIn("寻路 external、迷雾 关闭迷雾", ui.preview.get())
        with patch("tkinter.filedialog.asksaveasfilename", return_value=str(self.child)):
            ui.save_button.invoke()
        self.assertEqual(json.loads(self.child.read_bytes()),
                         {**json.loads(self.original), "routes": "external", "fog": None})
        self.assertIn("你的副本已另存", ui.status.get())
        self.assertTrue(ui.play_button.instate(["disabled"]))
        original_child = self.child.read_bytes()
        for conflict, contents in ((self.child, original_child), (self.parent, self.original)):
            with patch("tkinter.filedialog.asksaveasfilename", return_value=str(conflict)):
                ui.save_button.invoke()
            self.assertIn("未保存：output already exists", ui.status.get())
            self.assertEqual(conflict.read_bytes(), contents)

    def test_changed_parent_requires_new_preview(self):
        _root, ui = self.make_window()
        modified = {**json.loads(self.original), "fog": None}
        self.parent.write_text(json.dumps(modified), encoding="utf-8")
        with patch("tkinter.filedialog.asksaveasfilename", return_value=str(self.child)):
            ui.save_button.invoke()
        self.assertIn("父组合已变化", ui.status.get())
        self.assertFalse(self.child.exists())

    def test_standalone_saves_without_exposing_or_starting_preview(self):
        _, ui = self.make_window(godot=self.engine, preview_available=False)
        def label_text(widget):
            if widget.winfo_class() == "TLabel":
                yield str(widget.cget("text"))
            for child in widget.winfo_children():
                yield from label_text(child)

        labels = list(label_text(ui))
        self.assertTrue(any("仅保存组合" in label for label in labels))
        self.assertFalse(any("--godot" in label for label in labels))
        self.assertFalse(ui.play_button.winfo_ismapped())
        with (patch("composer_ui.subprocess.Popen") as process,
              patch("tkinter.filedialog.asksaveasfilename", return_value=str(self.child))):
            ui.save_button.invoke()
            ui.play_button.invoke()
            process.assert_not_called()
        self.assertTrue(self.child.is_file())
        self.assertTrue(ui.play_button.instate(["disabled"]))

    def make_paired_player(self):
        # Windows TEMP may be an 8.3 alias; frozen root is already resolved.
        bundle = self.child.parent.resolve() / "Package & Field"
        player = bundle / "assembly-player" / "MIRA-Assembly.exe"
        player.parent.mkdir(parents=True)
        player.write_bytes(b"fake fixed player for argument validation")
        player.chmod(0o700)
        return bundle, player

    def test_paired_authored_map_uses_fixed_player_and_never_changes_draft(self):
        bundle, player = self.make_paired_player()
        root, ui = self.make_window(paired_root=bundle)
        ui.routes.set("external")
        ui.fog.set(NO_FOG)
        before = ui._draft_state()
        board = "A...##" + "." * 761 + "B"
        raw = ("\r\n".join(board[i:i + 32] for i in range(0, len(board), 32)) + "\r\n").encode("ascii")
        field = bundle.parent / "authored map.txt"
        field.write_bytes(raw)
        bad = bundle.parent / "invalid map.txt"
        bad.write_bytes(raw.replace(b"B", b"A"))
        self.assertTrue(ui.authored_map_button.winfo_viewable())
        with patch("composer_ui.filedialog.askopenfilename", side_effect=["", str(bad), str(field)]), \
                patch("composer_ui.subprocess.Popen") as launch:
            ui.authored_map_button.invoke()
            ui.authored_map_button.invoke()
            launch.assert_not_called()
            self.assertIn("未试玩", ui.status.get())
            ui.authored_map_button.invoke()
            launch.assert_called_once()
            args = launch.call_args.args[0]
            self.assertEqual(args[:3], [str(player), "--", "--composition"])
            self.assertEqual(args[4:], ["--draft-preview", "--authored-board", board])
            self.assertNotIn(str(field), args)
            selection = Path(args[3])
            self.assertEqual(json.loads(selection.read_bytes())["routes"], "external")
            self.assertIsNone(json.loads(selection.read_bytes())["fog"])
            self.assertFalse(launch.call_args.kwargs["shell"])
            self.assertEqual(ui._draft_state(), before)
            self.assertEqual(field.read_bytes(), raw)
            self.assertEqual(self.parent.read_bytes(), self.original)
            launch.return_value.poll.return_value = 0
            ui._collect_draft_session(*ui._draft_session)
            self.assertFalse(selection.parent.parent.exists())
        root.update()

    def test_paired_preview_uses_fixed_player_without_editor_or_path_search(self):
        bundle, player = self.make_paired_player()
        self.child.write_bytes(self.original)
        value = json.loads(self.original)
        self.assertEqual(preview_args(self.engine, self.child, value, paired_root=bundle),
                         [str(player), "--", "--composition", str(self.child)])
        player.unlink()
        with self.assertRaisesRegex(ValueError, "配套播放器缺失"):
            preview_args(self.engine, self.child, value, paired_root=bundle)

    def test_paired_library_chooser_is_explicit_and_scoped_to_one_window(self):
        bundle, _player = self.make_paired_player()
        root, ui = self.make_window(paired_root=bundle, allow_library_choice=True)
        root.geometry("620x460")
        root.update()
        choose = ui.nametowidget("local_mod_actions.choose_local_library")
        apply = ui.apply_mod_button
        self.assertTrue(choose.winfo_ismapped())
        self.assertLessEqual(choose.winfo_rooty() + choose.winfo_height(),
                             root.winfo_rooty() + root.winfo_height())
        self.assertTrue(apply.instate(["disabled"]))
        original = ui._draft_selection()
        folder = self.parent.parent / "explicit private library"
        with (patch("composer_ui.filedialog.askdirectory") as dialog,
              patch("composer_ui.import_module") as adapter,
              patch("composer_ui.subprocess.Popen") as process):
            adapter.assert_not_called()
            dialog.return_value = ""
            choose.invoke()
            adapter.assert_not_called()
            self.assertIsNone(ui.mod_library)
            dialog.return_value = str(folder)
            adapter.return_value.private_library.side_effect = ValueError("not private")
            choose.invoke()
            self.assertIsNone(ui.mod_library)
            self.assertTrue(apply.instate(["disabled"]))
            adapter.return_value.private_library.side_effect = None
            adapter.return_value.private_library.return_value = folder
            choose.invoke()
            self.assertEqual(ui.mod_library, folder)
            self.assertTrue(apply.instate(["!disabled"]))
            self.assertEqual(ui._draft_selection(), original)
            dialog.return_value = ""
            choose.invoke()
            self.assertEqual(ui.mod_library, folder)
            self.assertEqual(ui._draft_selection(), original)
            process.assert_not_called()
        self.assertFalse(self.child.exists())

    def test_copy_needed_dependency_without_importing_enabling_or_applying(self):
        from assembly_mod_profile import export_assembly_mod, import_assembly_mod
        from composer_ui import LocalModDialog
        from tools import mod_creator

        folder = self.child.parent
        library = folder / "private"
        library.mkdir(mode=0o700)
        ordinary = folder / "plain.zip"
        export_assembly_mod(ordinary, "friends.clear", 1, {"fog": None})
        import_assembly_mod(ordinary, library)
        manifest = folder / "source.json"
        manifest.write_text(json.dumps({
            "schema": 1, "id": "friends.fog", "version": 1, "provider": "content",
            "default_enabled": False, "requires": {"friends.core": 2},
            "assembly_selection": {"fog": None},
        }), encoding="utf-8")
        payload, descriptor = mod_creator.validate(manifest)
        archive = folder / "requires.zip"
        archive.write_bytes(mod_creator.archive(payload, descriptor))
        main = import_assembly_mod(archive, library)
        record = library / (main.sha256 + ".json")
        snapshot = {path.name: path.read_bytes() for path in library.iterdir()}
        root, ui = self.make_window(godot=self.engine, mod_library=library)
        root.geometry("481x439")
        initial = ui._draft_selection()
        errors = []

        def exercise(phase="select", attempt=0):
            dialog = next((w for w in ui.winfo_children() if isinstance(w, LocalModDialog)), None)
            button = getattr(dialog, "copy_dependency_button", None)
            ready = (dialog is not None and button is not None and dialog.winfo_viewable()
                     and dialog.selector.winfo_viewable()
                     and (phase != "copy" or (button.winfo_viewable() and button.winfo_width() > 1)))
            if not ready and attempt < 30:
                root.after(50, lambda: exercise(phase, attempt + 1))
                return
            if dialog is None:
                errors.append(AssertionError("local MOD chooser did not appear"))
                root.destroy()
                return
            try:
                self.assertTrue(ready, "main or clipboard button did not map")
                if phase == "select":
                    self.assertEqual(button.winfo_manager(), "")
                    self.assertEqual(dialog.choices[dialog.selector.current()].mod_id, "friends.clear")
                    root.clipboard_clear()
                    root.clipboard_append("untouched until explicit action")
                    dialog.selector.current(next(i for i, pin in enumerate(dialog.choices) if pin == main))
                    dialog.selector.event_generate("<<ComboboxSelected>>")
                    root.after(50, lambda: exercise("copy"))
                    return

                self.assertEqual(root.clipboard_get(), "untouched until explicit action")
                self.assertTrue(button.bind("<Return>"))
                button.invoke()
                self.assertEqual(root.clipboard_get(), "id=friends.core\nversion=2")
                self.assertIn("未指定文件指纹", dialog.copy_status.get())
                # A once-valid selected main MOD must not keep authorizing copies.
                root.clipboard_clear()
                root.clipboard_append("do not replace")
                record.write_bytes(snapshot[record.name] + b" ")
                try:
                    button.invoke()
                    self.assertEqual(root.clipboard_get(), "do not replace")
                    self.assertIn("未复制", dialog.copy_status.get())
                finally:
                    record.write_bytes(snapshot[record.name])
                dialog.selector.current(0)
                dialog.selector.event_generate("<<ComboboxSelected>>")
                self.assertEqual(button.winfo_manager(), "")
            except Exception as exc:
                errors.append(exc)
            dialog.cancel()

        with patch("composer_ui.subprocess.Popen") as process:
            root.after(60, exercise)
            ui.apply_mod_button.invoke()
            if errors:
                raise errors[0]
            self.assertEqual(ui._draft_selection(), initial)
            self.assertEqual(self.parent.read_bytes(), self.original)
            self.assertFalse(self.child.exists())
            self.assertEqual({path.name: path.read_bytes() for path in library.iterdir()}, snapshot)
            process.assert_not_called()
    def test_undo_unsaved_mod_trial_restores_only_latest_fields_and_keeps_work(self):
        from assembly_mod_profile import export_assembly_mod, import_assembly_mod
        from composer_ui import LocalModDialog
        from scout_names import write_pair
        from share_assembly import SUFFIX, pack

        folder = self.child.parent
        library = folder / "selected-private"
        library.mkdir(mode=0o700)
        original = {**json.loads(self.original), "terrain": "canal_crossings", "schema": 2,
                    "relay_site": "split_relay", "routes": "external", "fog": "shadow_fog"}
        names = ("河风", "砾光")
        source = folder / "friend.json"
        write_pair(source, original, names)
        package = folder / ("friend" + SUFFIX)
        output = folder / ("my-copy" + SUFFIX)
        pack(source, package)
        source_bytes = package.read_bytes()
        for name, fields in (("first", {"routes": "grid_astar", "fog": None}),
                             ("second", {"fog": "simple_fog"})):
            archive = folder / (name + ".zip")
            export_assembly_mod(archive, "friends." + name, 1, fields)
            import_assembly_mod(archive, library)
        snapshot = {path.name: path.read_bytes() for path in library.iterdir()}
        bundle, _player = self.make_paired_player()
        root, ui = self.make_window(paired_root=bundle, mod_library=library, allow_library_choice=True)
        root.geometry("481x439")
        undo = ui.undo_mod_trial_button
        errors = []

        def open_friend():
            with (patch("composer_ui.filedialog.askopenfilename", return_value=str(package)),
                  patch("composer_ui.messagebox.askokcancel", return_value=True)):
                ui.open_button.invoke()
            root.update()
            self.assertEqual(ui._draft_selection(), original)
            self.assertEqual(undo.winfo_manager(), "")

        def choose(name, attempt=0):
            dialog = next((w for w in ui.winfo_children() if isinstance(w, LocalModDialog)), None)
            ready = dialog is not None and dialog.winfo_viewable() and dialog.selector.winfo_viewable()
            if not ready and attempt < 30:
                root.after(50, lambda: choose(name, attempt + 1))
                return
            if dialog is None:
                errors.append(AssertionError("MOD chooser did not appear"))
                root.destroy()
                return
            try:
                self.assertTrue(ready, "MOD chooser did not map")
                if name is None:
                    dialog.cancel()
                    return
                dialog.selector.current(next(i for i, item in enumerate(dialog.choices)
                                             if item.mod_id == "friends." + name))
                dialog.selector.event_generate("<<ComboboxSelected>>")
                dialog.ok()
            except Exception as exc:
                errors.append(exc)
                dialog.cancel()

        def choose_mod(name):
            root.after(60, lambda: choose(name))
            ui.apply_mod_button.invoke()
            if errors:
                raise errors[0]
            root.update()

        def trial_visible():
            self.assertTrue(undo.winfo_viewable())
            self.assertLessEqual(undo.winfo_rooty() - root.winfo_rooty() + undo.winfo_height(),
                                 root.winfo_height())

        with patch("composer_ui.subprocess.Popen") as launch:
            open_friend()
            identity = ui.import_origin.fingerprint
            choose_mod("first")
            trial_visible()
            self.assertTrue(ui.draft_play_button.winfo_viewable())
            self.assertIn("可点「试玩草稿（不保存进度）」，无需另存", ui.status.get())
            self.assertTrue(ui.play_button.instate(["disabled"]))
            with patch("composer_ui.filedialog.asksaveasfilename", return_value=""):
                ui.save_button.invoke()
            choose_mod(None)  # Canceling either dialog does not throw the current trial away.
            trial_visible()
            self.assertFalse(output.exists())
            self.assertEqual(ui._draft_selection(), {**original, "routes": "grid_astar", "fog": None})
            undo.invoke()
            self.assertEqual(ui._draft_selection(), original)
            self.assertTrue(ui.play_button.instate(["!disabled"]))
            self.assertEqual(undo.winfo_manager(), "")

            choose_mod("first")
            ui.relay_site.current(0)
            ui.relay_site.event_generate("<<ComboboxSelected>>")
            with patch("composer_ui.ScoutNameDialog") as names_dialog:
                names_dialog.return_value.result = ("河风", "新名字")
                ui.names_button.invoke()
            trial_visible()
            undo.invoke()
            self.assertEqual(ui._draft_selection(), {**original, "relay_site": "east_relay"})
            self.assertEqual(ui.scout_names, ("河风", "新名字"))
            self.assertEqual(ui.import_origin.fingerprint, identity)
            self.assertIn("其他草稿改动保留。可点「试玩草稿（不保存进度）」", ui.status.get())
            self.assertTrue(ui.play_button.instate(["disabled"]))

            choose_mod("first")
            ui.fog.set("simple_fog")
            ui.fog.event_generate("<<ComboboxSelected>>")
            selected = ui._draft_selection()
            self.assertEqual(undo.winfo_manager(), "")
            undo.invoke()
            self.assertEqual(ui._draft_selection(), selected)

            open_friend()
            choose_mod("first")
            choose_mod("second")
            undo.invoke()
            self.assertEqual(ui._draft_selection(), {**original, "routes": "grid_astar", "fog": None})
            self.assertEqual(undo.winfo_manager(), "")
            undo.invoke()
            self.assertIsNone(ui._draft_selection()["fog"])

            choose_mod("second")
            trial_visible()
            open_friend()  # Switching from a live trial must clear it.
            choose_mod("first")
            trial_visible()
            with patch("composer_ui.filedialog.asksaveasfilename", return_value=str(output)):
                ui.save_button.invoke()
            self.assertTrue(output.is_file())
            self.assertEqual(undo.winfo_manager(), "")
            self.assertEqual(ui._draft_selection(), {**original, "routes": "grid_astar", "fog": None})
            self.assertEqual(package.read_bytes(), source_bytes)
            self.assertEqual({path.name: path.read_bytes() for path in library.iterdir()}, snapshot)
            launch.assert_not_called()

    def test_single_dependency_requires_a_manually_chosen_exact_support_pin(self):
        from assembly_mod_profile import ImportedChoice, apply, apply_imported_choice, import_assembly_mod
        from composer_ui import LocalModDialog
        from mods.import_package import import_package
        from tools import mod_creator

        def package(stem, name, version, fields):
            data = {**fields, "schema": 1, "id": name, "version": version,
                    "provider": "content", "default_enabled": False}
            manifest = self.child.parent / (stem + ".json")
            manifest.write_text(json.dumps(data), encoding="utf-8")
            payload, entry = mod_creator.validate(manifest)
            path = manifest.with_suffix(".zip")
            path.write_bytes(mod_creator.archive(payload, entry))
            return path

        library = self.child.parent / "private"
        library.mkdir(mode=0o700)
        selected = package("main", "friends.fog", 1, {
            "requires": {"friends.core": 2}, "assembly_selection": {"fog": None},
        })
        main_pin = import_assembly_mod(selected, library)
        root, ui = self.make_window(godot=self.engine, mod_library=library)
        earlier = ui._draft_selection()
        errors = []
        digests = []

        def check_dialog(callback, is_support=False, attempt=0):
            dialog = next((w for w in ui.winfo_children() if isinstance(w, LocalModDialog)
                           and w.choose_dependency == is_support), None)
            if (dialog is None or not dialog.winfo_viewable()) and attempt < 30:
                root.after(50, lambda: check_dialog(callback, is_support, attempt + 1))
                return
            if dialog is None:
                errors.append(AssertionError("the expected MOD dialog did not appear"))
                root.destroy()
                return
            try:
                self.assertTrue(dialog.winfo_viewable())
                callback(dialog)
            except Exception as exc:
                errors.append(exc)
                dialog.cancel()

        def drive(main, dependency=None):
            def confirm_main(dialog):
                self.assertIn("需要 friends.core 版本 2", dialog.effect.get())
                self.assertIn("下一步导入", dialog.effect.get())
                self.assertNotIn("未安装", dialog.effect.get())
                self.assertEqual(dialog.choices, [main_pin])
                if dependency is not None:
                    root.after(60, lambda: check_dialog(dependency, True))
                main(dialog)
            root.after(60, lambda: check_dialog(confirm_main))
            ui.apply_mod_button.invoke()
            if errors:
                raise errors[0]

        def dismiss_empty(dialog):
            self.assertEqual(dialog.choices, [])
            self.assertEqual(dialog.selector.current(), -1)
            dialog.cancel()

        def no_default(dialog):
            self.assertEqual([pin.sha256 for pin in dialog.choices], sorted(digests))
            self.assertEqual(dialog.selector.current(), -1)
            dialog.ok()
            self.assertTrue(dialog.winfo_exists())
            self.assertIn("没有默认项", dialog.effect.get())
            self.assertEqual(ui._draft_selection(), earlier)

        def try_support(digest, *, tamper=None, cancel=False):
            def act(dialog):
                no_default(dialog)
                index = next(i for i, pin in enumerate(dialog.choices) if pin.sha256 == digest)
                dialog.selector.current(index)
                dialog.selector.event_generate("<<ComboboxSelected>>")
                self.assertIn("迷雾 基础→关闭", dialog.effect.get())
                self.assertIn(digest[:32] + "\n" + digest[32:], dialog.effect.get())
                self.assertEqual(ui._draft_selection(), earlier)
                if tamper is not None:
                    tamper.write_bytes(tamper.read_bytes() + b" ")
                if cancel:
                    dialog.cancel()
                else:
                    dialog.ok()
            return act

        def manifest_for(digest):
            return library / (digest + ".json")

        old = package("old", "friends.core", 1, {"work_time_factor": 0.5})
        nested = package("nested", "friends.core", 2, {"requires": {"friends.other": 1}})
        both = [package(stem, "friends.core", 2, {"work_time_factor": factor})
                for stem, factor in (("first", 0.5), ("second", 0.75))]
        with patch("composer_ui.subprocess.Popen") as launch:
            drive(lambda dialog: dialog.ok(), dismiss_empty)
            self.assertIn("未应用：此 MOD 需要 friends.core 版本 2", ui.status.get())
            # The narrower installed Creator importer is not widened: these support data
            # archives must already be in the opted-in library via the generic importer.
            with self.assertRaisesRegex(ValueError, "Assembly selection"):
                import_assembly_mod(both[0], library)
            wrong = import_package(old, library)
            nested_record = import_package(nested, library)
            drive(lambda dialog: dialog.ok(), dismiss_empty)
            self.assertIn("不支持嵌套依赖", ui.status.get())
            for record, reason in ((wrong, "必须为"), (nested_record, "嵌套依赖")):
                with self.assertRaisesRegex(ValueError, reason):
                    apply_imported_choice(library, mod_id=main_pin.mod_id, version=main_pin.version,
                                          sha256=main_pin.sha256, draft=earlier, dependency=ImportedChoice(
                                              record["id"], record["version"], record["sha256"]))
            compatible = import_package(both[0], library)
            digests.append(compatible["sha256"])
            drive(lambda dialog: dialog.ok(), try_support(digests[0], cancel=True))
            digests.append(import_package(both[1], library)["sha256"])
            snapshot = {path: path.read_bytes() for path in library.iterdir()}
            drive(lambda dialog: dialog.ok(), try_support(digests[1], cancel=True))
            for pin in (main_pin.sha256, digests[1]):
                path = manifest_for(pin)
                drive(lambda dialog: dialog.ok(), try_support(digests[1], tamper=path))
                self.assertIn("未应用本地 MOD", ui.status.get())
                self.assertEqual(ui._draft_selection(), earlier)
                path.write_bytes(snapshot[path])
            drive(lambda dialog: dialog.ok(), try_support(digests[1]))
            self.assertEqual(ui._draft_selection(), {**earlier, "fog": None})
            self.assertEqual({path: path.read_bytes() for path in library.iterdir()}, snapshot)
            self.assertEqual(self.parent.read_bytes(), self.original)
            self.assertFalse(self.child.exists())
            launch.assert_not_called()

        # The existing general profile path can still validate explicitly chosen dependency bytes.
        pins = {
            main_pin.mod_id: {"version": main_pin.version, "sha256": main_pin.sha256, "enabled": True},
            compatible["id"]: {"version": compatible["version"], "sha256": compatible["sha256"], "enabled": True},
        }
        profile = self.child.parent / "selected-pins.json"
        profile.write_text(json.dumps({"schema": 1, "pins": pins}), encoding="utf-8")
        self.assertEqual(apply(library, profile, self.parent, self.child), main_pin.mod_id)
        self.assertEqual(json.loads(self.child.read_bytes()), {**earlier, "fog": None})

    def test_receiver_imports_the_requested_support_zip_then_picks_it_manually(self):
        import hashlib
        from assembly_mod_profile import imported_choices
        from composer_ui import LocalModDialog
        from tools import mod_creator
        from zipfile import ZipFile

        folder = self.child.parent
        library = folder / "selected-private"
        library.mkdir(mode=0o700)

        def package(stem, name="friends.core", version=2, **fields):
            data = {"schema": 1, "id": name, "version": version,
                    "provider": "content", "default_enabled": False, **fields}
            payload = mod_creator.canonical(data)
            sha = hashlib.sha256(payload).hexdigest()
            path = folder / (stem + ".zip")
            path.write_bytes(mod_creator.archive(payload, {"id": name, "version": version, "sha256": sha,
                                                           "requires": data.get("requires", {}), "conflicts": []}))
            return path, sha

        main, _ = package("main", name="friends.fog", version=1,
                          requires={"friends.core": 2}, assembly_selection={"fog": None})
        first, first_sha = package("first")
        second, second_sha = package("second", work_time_factor=0.75)
        extra, _ = package("extra")
        with ZipFile(extra, "a") as archive:
            archive.writestr("not-supported.gd", "never run")
        rejected = [
            package("wrong-version", version=1)[0], package("wrong-id", name="friends.other")[0],
            package("nested", requires={"friends.extra": 1})[0],
            package("second-assembly", assembly_selection={"fog": None})[0],
            package("recipe", recipes=[{"unvalidated": "not imported"}])[0],
            package("unknown", script="not passed through")[0], extra,
        ]
        root, ui = self.make_window(godot=self.engine, mod_library=library)
        root.geometry("481x439")
        initial = ui._draft_selection()
        with patch("composer_ui.filedialog.askopenfilename", return_value=str(main)):
            ui.import_mod_button.invoke()
        self.assertEqual(len(imported_choices(library)), 1)
        errors = []

        def snapshot():
            return {path.name: path.read_bytes() for path in library.iterdir()}

        before = snapshot()

        def in_popup(step, support, attempt=0):
            dialog = next((w for w in ui.winfo_children() if isinstance(w, LocalModDialog)
                           and w.choose_dependency == support), None)
            controls = (dialog, dialog.selector) if dialog is not None else ()
            if support and dialog is not None:
                controls += (dialog.import_support_button,)
            mapped = controls and all(w.winfo_viewable() and w.winfo_width() > 1 for w in controls)
            if not mapped and attempt < 30:
                # A native Toplevel can become visible before Windows maps its ttk children.
                root.after(50, lambda: in_popup(step, support, attempt + 1))
                return
            if dialog is None:
                errors.append(AssertionError("the expected recipient dialog did not appear"))
                root.destroy()
                return
            try:
                self.assertTrue(mapped, "native recipient picker controls were not mapped: "
                                + str([(str(w), w.winfo_viewable(), w.winfo_width()) for w in controls]))
                step(dialog)
            except Exception as exc:
                errors.append(exc)
                dialog.cancel()

        def inspect_support(dialog):
            self.assertEqual(dialog.choices, [])
            self.assertTrue(dialog.import_support_button.winfo_viewable())
            self.assertLessEqual(dialog.winfo_reqwidth(), 481)

            def choose_file(path):
                with patch("composer_ui.filedialog.askopenfilename", return_value=path) as picker:
                    dialog.import_support_button.invoke()
                    picker.assert_called_once()
                    self.assertIs(picker.call_args.kwargs["parent"], dialog)
                    self.assertIn("friends.core", picker.call_args.kwargs["title"])

            choose_file("")
            self.assertEqual(snapshot(), before)
            for bad in rejected:
                with self.subTest(archive=bad.name):
                    choose_file(str(bad))
                    self.assertIn("未导入依赖 ZIP", dialog.copy_status.get())
                    self.assertEqual(snapshot(), before)
                    self.assertEqual(dialog.selector.current(), -1)
                    self.assertEqual(ui._draft_selection(), initial)
            choose_file(str(first))
            self.assertIn("未应用或启用", dialog.copy_status.get())
            self.assertEqual(dialog.selector.current(), -1)
            dialog.selector.current(0)
            dialog.selector.event_generate("<<ComboboxSelected>>")
            self.assertIn("迷雾 基础→关闭", dialog.effect.get())
            choose_file(str(second))
            self.assertEqual([choice.sha256 for choice in dialog.choices], sorted([first_sha, second_sha]))
            self.assertEqual(dialog.selector.current(), -1)
            # Repeat the same file while a version is selected. It is not overwritten
            # or duplicated and the user still has to make the next selection.
            dialog.selector.current(0)
            stored = snapshot()
            choose_file(str(second))
            self.assertEqual(snapshot(), stored)
            self.assertEqual(dialog.selector.current(), -1)
            dialog.ok()
            self.assertTrue(dialog.winfo_exists())
            self.assertEqual(ui._draft_selection(), initial)
            dialog.selector.current(next(i for i, pin in enumerate(dialog.choices) if pin.sha256 == second_sha))
            dialog.selector.event_generate("<<ComboboxSelected>>")
            self.assertIn(second_sha[:32] + "\n" + second_sha[32:], dialog.effect.get())
            self.assertIn("迷雾 基础→关闭", dialog.effect.get())
            self.assertEqual(ui._draft_selection(), initial)
            dialog.ok()

        def start(dialog):
            root.after(60, lambda: in_popup(inspect_support, True))
            dialog.ok()

        with patch("composer_ui.subprocess.Popen") as launch:
            root.after(60, lambda: in_popup(start, False))
            ui.apply_mod_button.invoke()
            if errors:
                raise errors[0]
            self.assertEqual(ui._draft_selection(), {**initial, "fog": None})
            self.assertEqual(self.parent.read_bytes(), self.original)
            self.assertFalse(self.child.exists())
            self.assertEqual(len(snapshot()), len(before) + 2)
            launch.assert_not_called()

    def test_local_mod_dialog_previews_exact_effect_and_rechecks_on_apply(self):
        from assembly_mod_profile import export_assembly_mod, import_assembly_mod
        from composer_ui import LocalModDialog
        from tkinter import ttk

        folder = self.child.parent / "private"
        folder.mkdir(mode=0o700)
        pins = {}
        for filename, fog in (("off.zip", None), ("shadow.zip", "shadow_fog")):
            package = folder.parent / filename
            export_assembly_mod(package, "studio.rule", 1, {"fog": fog})
            choice = import_assembly_mod(package, folder)
            pins[choice.sha256] = fog
        original_library = {path: path.read_bytes() for path in folder.iterdir()}
        source = {**json.loads(self.original), "terrain": "canal_crossings", "schema": 2,
                  "relay_site": "split_relay", "routes": "external"}
        self.parent.write_text(json.dumps(source), encoding="utf-8")
        source_bytes = self.parent.read_bytes()
        root, ui = self.make_window(godot=self.engine, mod_library=folder)
        root.geometry("545x440")
        root.update()
        before = ui._draft_selection()
        self.assertEqual(source, before)
        errors = []

        def selection_step(operation, attempt=0):
            dialog = next((widget for widget in ui.winfo_children() if isinstance(widget, LocalModDialog)), None)
            buttons = ([button for frame in dialog.winfo_children() for button in frame.winfo_children()
                        if isinstance(button, ttk.Button)] if dialog is not None else [])
            visible = (dialog is not None and len(buttons) == 3
                       and all(widget.winfo_viewable() and widget.winfo_width() > 1
                               for widget in (dialog, dialog.selector, *buttons)))
            if not visible and attempt < 30:
                # On Windows Tk may still be in wait_visibility while after()
                # callbacks can run. Focus traversal ignores unmapped widgets.
                root.after(50, lambda: selection_step(operation, attempt + 1))
                return
            if dialog is None:
                errors.append(AssertionError("the native local MOD picker did not appear"))
                root.destroy()
                return
            try:
                self.assertTrue(visible, "the native MOD picker and buttons did not map")
                self.assertTrue(dialog.effect.get().startswith("预计改动"))
                self.assertEqual([button.cget("text") for button in buttons],
                                 ["应用到草稿", "复制版本标识", "取消"])
                first_target = dialog.selector.tk_focusNext()
                copy_target = buttons[0].tk_focusNext()
                self.assertEqual((first_target, copy_target), (buttons[0], buttons[1]),
                                 f"fully mapped: active={dialog.focus_get()!s}; "
                                 f"selector next={first_target!s}; apply next={copy_target!s}")
                self.assertLessEqual(dialog.winfo_reqwidth(), 545)
                for index, choice in enumerate(dialog.choices):
                    dialog.selector.current(index)
                    dialog.selector.event_generate("<<ComboboxSelected>>")
                    fog = "关闭" if pins[choice.sha256] is None else "遮挡"
                    self.assertIn(f"迷雾 基础→{fog}", dialog.effect.get())
                    self.assertIn("寻路、地图、任务和姓名不变", dialog.effect.get())
                self.assertEqual(before, ui._draft_selection())
                index = next(i for i, item in enumerate(dialog.choices) if pins[item.sha256] is None)
                dialog.selector.current(index)
                dialog.selector.event_generate("<<ComboboxSelected>>")
                if operation == "cancel":
                    buttons[2].invoke()
                    return
                if operation == "tamper":
                    record = folder / (dialog.choices[index].sha256 + ".json")
                    record.write_bytes(original_library[record] + b" ")
                    dialog.selector.event_generate("<<ComboboxSelected>>")
                    self.assertIn("指纹不符", dialog.effect.get())
                    record.write_bytes(original_library[record])
                    dialog.selector.event_generate("<<ComboboxSelected>>")
                    self.assertIn("迷雾 基础→关闭", dialog.effect.get())
                    record.write_bytes(original_library[record] + b" ")  # Stale valid preview must not allow apply.
                buttons[0].invoke()
            except Exception as error:
                errors.append(error)
                dialog.cancel()

        with patch("composer_ui.subprocess.Popen") as processes:
            for operation in ("cancel", "tamper", "apply"):
                root.after(60, lambda action=operation: selection_step(action))
                ui.apply_mod_button.invoke()
                if errors:
                    raise errors[0]
                if operation == "tamper":
                    self.assertIn("未应用本地 MOD", ui.status.get())
                    for path, data in original_library.items():
                        path.write_bytes(data)
                expected = {**before, "fog": None} if operation == "apply" else before
                self.assertEqual(expected, ui._draft_selection())
                self.assertFalse(self.child.exists())
                self.assertEqual(self.parent.read_bytes(), source_bytes)
                self.assertEqual({path: path.read_bytes() for path in folder.iterdir()}, original_library)
                processes.assert_not_called()

    def test_local_preset_trial_requires_exact_pins_and_changes_only_the_draft(self):
        from assembly_mod_profile import export_assembly_mod, import_assembly_mod

        library = self.parent.parent / "preset library"
        library.mkdir(mode=0o700)
        main_zip = self.parent.with_name("main.zip")
        export_assembly_mod(main_zip, "example.nofog", 1, {"fog": None})
        pin = import_assembly_mod(main_zip, library)
        preset = self.parent.with_name("trial.json")
        def write_pin(digest):
            preset.write_text(json.dumps({"schema": 1, "pins": {pin.mod_id: {
                "version": pin.version, "sha256": digest, "enabled": True,
            }}}), encoding="utf-8")

        root, ui = self.make_window(godot=self.engine, mod_library=library)
        ui.fog.set("simple_fog")
        ui.fog.event_generate("<<ComboboxSelected>>")
        root.update()
        before = ui._draft_selection()
        library_bytes = {file: file.read_bytes() for file in library.iterdir()}
        with (patch("tkinter.filedialog.askopenfilename", return_value=str(preset)),
              patch("tkinter.messagebox.askokcancel") as confirm,
              patch("tkinter.messagebox.askyesno", return_value=False),
              patch("composer_ui.subprocess.Popen") as process):
            write_pin("0" * 64)
            ui.preset_trial_button.invoke()
            self.assertIn("未试用本地预设", ui.status.get())
            self.assertEqual(ui._draft_selection(), before)
            confirm.assert_not_called()
            write_pin(pin.sha256)
            preset_bytes = preset.read_bytes()
            confirm.return_value = False
            ui.preset_trial_button.invoke()
            self.assertEqual(ui._draft_selection(), before)
            confirm.return_value = True
            ui.preset_trial_button.invoke()
            self.assertEqual(ui._draft_selection(), {**before, "fog": None})
            self.assertIn("尚未保存或启用", ui.status.get())
            process.assert_not_called()
            ui.undo_mod_trial_button.invoke()
            self.assertEqual(ui._draft_selection(), before)
        self.assertEqual(preset.read_bytes(), preset_bytes)
        self.assertEqual(self.parent.read_bytes(), self.original)
        self.assertFalse(self.child.exists())
        self.assertEqual({file: file.read_bytes() for file in library.iterdir()}, library_bytes)

    def test_paired_preset_choice_explicitly_plays_fixed_player_without_changing_draft(self):
        from unittest.mock import Mock
        from assembly_mod_profile import export_assembly_mod, import_assembly_mod
        from composer_ui import PresetActionDialog

        folder = self.parent.parent
        library = folder / "preset library"
        library.mkdir(mode=0o700)
        package = folder / "route fog MOD.zip"
        export_assembly_mod(package, "studio.direct_preview", 7, {"routes": "external", "fog": None})
        pin = import_assembly_mod(package, library)
        preset = folder / "received-preset.json"
        preset_bytes = json.dumps({"schema": 1, "pins": {pin.mod_id: {
            "version": pin.version, "sha256": pin.sha256, "enabled": True,
        }}}).encode("utf-8")
        preset.write_bytes(preset_bytes)
        before = {path: path.read_bytes() for path in (package, preset, self.parent, *library.iterdir())}
        bundle, player = self.make_paired_player()
        root, ui = self.make_window(paired_root=bundle, mod_library=library)
        draft, last_saved = ui._draft_selection(), ui.saved_preview
        instance = Mock()
        instance.poll.return_value = None
        errors = []

        def pick(name, *, change=False, attempt=0):
            dialog = next((child for child in root.winfo_children() if isinstance(child, PresetActionDialog)), None)
            if dialog is None:
                if attempt < 25:
                    root.after(40, lambda: pick(name, change=change, attempt=attempt + 1))
                else:
                    errors.append(AssertionError("verified preset dialog did not open"))
                    for child in root.winfo_children():
                        if isinstance(child, tk.Toplevel):
                            child.destroy()
                return
            try:
                self.assertEqual(dialog.initial_focus.winfo_name(), "cancel_preset")
                self.assertIn(pin.sha256, dialog.description)
                self.assertIn("GridSearch", dialog.description)
                self.assertIn("战争迷雾：关闭", dialog.description)
                if change:
                    preset.write_bytes(preset_bytes + b"\n")
                button = next(widget for frame in dialog.winfo_children() for widget in frame.winfo_children()
                              if widget.winfo_name() == name)
                button.invoke()
            except Exception as error:
                errors.append(error)
                dialog.cancel()

        with (patch("tkinter.filedialog.askopenfilename", return_value=str(preset)),
              patch("composer_ui.subprocess.Popen", return_value=instance) as spawn):
            root.after(60, lambda: pick("cancel_preset"))
            ui.preset_trial_button.invoke()
            spawn.assert_not_called()
            root.after(60, lambda: pick("play_temporary", change=True))
            ui.preset_trial_button.invoke()
            spawn.assert_not_called()
            self.assertIn("确认前", ui.status.get())
            preset.write_bytes(preset_bytes)
            root.after(60, lambda: pick("play_temporary"))
            ui.preset_trial_button.invoke()
            if errors:
                raise errors[0]
            spawn.assert_called_once()
            args = spawn.call_args.args[0]
            self.assertEqual(Path(args[0]), player)
            self.assertEqual(args[-1], "--draft-preview")
            scratch = Path(args[-2])
            self.assertEqual(json.loads(scratch.read_bytes()), {**draft, "routes": "external", "fog": None})
            self.assertEqual(ui._draft_selection(), draft)
            self.assertEqual(ui.saved_preview, last_saved)
            self.assertIsNone(ui.mod_trial)
            instance.poll.return_value = 0
            ui._collect_draft_session(instance, scratch)
            self.assertFalse(scratch.exists())
        self.assertEqual({path: path.read_bytes() for path in before}, before)
        self.assertFalse(self.child.exists())

    def test_creator_leaves_a_verified_all_disabled_preset_inactive(self):
        from assembly_mod_profile import export_assembly_mod, import_assembly_mod

        library = self.parent.parent / "local disabled mods"
        library.mkdir(mode=0o700)
        package = self.parent.with_name("route-mod.zip")
        export_assembly_mod(package, "maker.disabled", 2, {"routes": "external", "fog": None})
        pin = import_assembly_mod(package, library)
        received = self.parent.with_name("朋友的预设.json")
        received.write_text(json.dumps({"schema": 1, "pins": {
            pin.mod_id: {"version": pin.version, "sha256": pin.sha256, "enabled": False},
        }}), encoding="utf-8")

        root, ui = self.make_window(godot=self.engine, mod_library=library)
        root.update()
        start = ui._draft_selection()
        previous = ui.saved_preview
        before = {file: file.read_bytes() for file in (received, package, *library.iterdir())}
        with (patch("tkinter.filedialog.askopenfilename", return_value=str(received)),
              patch("tkinter.messagebox.askokcancel") as confirm,
              patch("tkinter.messagebox.askyesno", return_value=False) as offer_missing,
              patch("composer_ui.subprocess.Popen") as player):
            ui.preset_trial_button.invoke()
            self.assertIn("全部停用", ui.status.get())
            self.assertIn("当前草稿未改、未保存，也未启动试玩", ui.status.get())
            self.assertNotIn("另导出", ui.status.get())
            self.assertNotIn(str(received), ui.status.get())
            self.assertEqual(ui._draft_selection(), start)
            self.assertEqual(ui.saved_preview, previous)
            self.assertIsNone(ui.mod_trial)
            confirm.assert_not_called()
            offer_missing.assert_not_called()
            player.assert_not_called()

            record = library / (pin.sha256 + ".json")
            record.unlink()  # Remove only the isolated fixture to test that validation runs first.
            ui.preset_trial_button.invoke()
            self.assertIn("缺少 1 个精确 MOD", ui.status.get())
            self.assertNotIn("全部停用", ui.status.get())
            offer_missing.assert_called_once()
            confirm.assert_not_called()
            player.assert_not_called()
            self.assertEqual(ui._draft_selection(), start)
            record.write_bytes(before[record])

        self.assertTrue(ui.preset_trial_button.instate(["!disabled"]))
        self.assertEqual({file: file.read_bytes() for file in before}, before)
        self.assertEqual(self.parent.read_bytes(), self.original)
        self.assertFalse(self.child.exists())

    def test_creator_keeps_saved_draft_when_a_verified_preset_has_wrong_or_disabled_dependency(self):
        from mods.import_package import import_package
        from tools import mod_creator

        home = self.parent.parent
        library = home / "preset-dependencies"
        library.mkdir(mode=0o700)
        pins = {}
        for name, version, extra in (
            ("maker.main", 1, {"requires": {"maker.support": 1}, "assembly_selection": {"fog": None}}),
            ("maker.support", 1, {}),
            ("maker.support", 2, {}),
        ):
            manifest = home / "record.json"
            manifest.write_text(json.dumps({
                "schema": 1, "id": name, "version": version, "provider": "content",
                "default_enabled": False, **extra,
            }), encoding="utf-8")
            payload, metadata = mod_creator.validate(manifest)
            package = home / "record.zip"
            package.write_bytes(mod_creator.archive(payload, metadata))
            match = import_package(package, library)
            pins[(name, version)] = {"version": version, "sha256": match["sha256"], "enabled": True}

        root, ui = self.make_window(godot=self.engine, mod_library=library)
        ui.routes.set("external")
        ui.routes.event_generate("<<ComboboxSelected>>")
        root.update()
        with patch("tkinter.filedialog.asksaveasfilename", return_value=str(self.child)):
            ui.save_button.invoke()
        self.assertTrue(self.child.is_file())
        existing_save = ui.saved_preview
        self.assertIsNotNone(existing_save)
        prior = ui._draft_selection()
        filenames = []
        for label, support in (
            ("private-disabled.json", {**pins["maker.support", 1], "enabled": False}),
            ("private-wrong.json", pins["maker.support", 2]),
            ("private-correct.json", pins["maker.support", 1]),
        ):
            preset = home / label
            preset.write_text(json.dumps({"schema": 1, "pins": {
                "maker.main": pins["maker.main", 1],
                "maker.support": support,
            }}), encoding="utf-8")
            filenames.append(preset)
        original = {path: path.read_bytes() for path in (self.child, *filenames, *library.iterdir())}

        with (patch("tkinter.filedialog.askopenfilename", side_effect=[str(path) for path in filenames]),
              patch("tkinter.messagebox.askokcancel", return_value=False) as confirm,
              patch("tkinter.messagebox.askyesno") as offer_missing,
              patch("composer_ui.subprocess.Popen") as launch):
            ui.preset_trial_button.invoke()
            disabled = ui.status.get()
            self.assertIn("没有启用依赖 maker.support 版本 1", disabled)
            self.assertIn("本地 MOD 库", disabled)
            self.assertIn("草稿和已保存的组合未改", disabled)
            self.assertNotIn("请先导入", disabled)
            ui.preset_trial_button.invoke()
            wrong = ui.status.get()
            self.assertIn("maker.main 需要 maker.support 版本 1", wrong)
            self.assertIn("选择了版本 2", wrong)
            self.assertIn("草稿和已保存的组合未改", wrong)
            self.assertNotIn("请先导入", wrong)
            for line in (disabled, wrong):
                self.assertNotIn(str(home), line)
                self.assertNotIn("private-", line)
            self.assertEqual(ui._draft_selection(), prior)
            self.assertEqual(ui.saved_preview, existing_save)
            confirm.assert_not_called()
            offer_missing.assert_not_called()
            launch.assert_not_called()
            ui.preset_trial_button.invoke()
            confirm.assert_called_once()  # Correct pins remain usable, but this test declines the change.
            self.assertEqual(ui._draft_selection(), prior)
            self.assertEqual(ui.saved_preview, existing_save)
            launch.assert_not_called()
        self.assertEqual({path: path.read_bytes() for path in original}, original)
        self.assertEqual(self.parent.read_bytes(), self.original)
        self.assertEqual(set(library.iterdir()), set(original) - {self.child, *filenames})

    def test_creator_explains_an_exact_but_incompatible_two_selection_preset(self):
        from assembly_mod_profile import export_assembly_mod, import_assembly_mod

        library = self.parent.parent / "locally exact mods"
        library.mkdir(mode=0o700)
        pins = {}
        for identifier, selection in (("example.external", {"routes": "external"}),
                                      ("example.nofog", {"fog": None})):
            package = self.parent.with_name(identifier + ".zip")
            export_assembly_mod(package, identifier, 1, selection)
            pin = import_assembly_mod(package, library)
            pins[pin.mod_id] = {"version": pin.version, "sha256": pin.sha256, "enabled": True}
        preset = self.parent.with_name("两套组装选项.json")
        preset.write_text(json.dumps({"schema": 1, "pins": pins}), encoding="utf-8")
        preset_bytes = preset.read_bytes()
        library_bytes = {file: file.read_bytes() for file in library.iterdir()}
        root, ui = self.make_window(godot=self.engine, mod_library=library)
        root.update()
        before = ui._draft_selection()
        with (patch("tkinter.filedialog.askopenfilename", return_value=str(preset)),
              patch("tkinter.messagebox.askokcancel") as confirm,
              patch("tkinter.messagebox.askyesno") as offer_missing,
              patch("composer_ui.subprocess.Popen") as player):
            ui.preset_trial_button.invoke()
            self.assertIn("本地 MOD 已齐", ui.status.get())
            self.assertIn("另导出一份只选一套组装选项", ui.status.get())
            self.assertNotIn("先导入", ui.status.get())
            self.assertEqual(ui._draft_selection(), before)
            confirm.assert_not_called()
            offer_missing.assert_not_called()
            player.assert_not_called()
        self.assertEqual(self.parent.read_bytes(), self.original)
        self.assertEqual(preset.read_bytes(), preset_bytes)
        self.assertEqual({file: file.read_bytes() for file in library.iterdir()}, library_bytes)

    def test_creator_filters_long_mod_choices_without_silently_applying_a_variant(self):
        from types import SimpleNamespace
        from assembly_mod_profile import ImportedChoice
        from composer_ui import LocalModDialog

        root, ui = self.make_window()
        first = ImportedChoice("studio.shared", 3, "a" * 12 + "1" * 52)
        second = ImportedChoice("studio.shared", 3, "a" * 12 + "2" * 52)
        other = [ImportedChoice(f"studio.other_{i}", 1, f"{i:02x}" * 32) for i in range(6)]
        outcome = []

        def exercise():
            dialog = next(w for w in ui.winfo_children() if isinstance(w, LocalModDialog))
            try:
                self.assertTrue(dialog.search_entry.winfo_viewable())
                self.assertEqual(dialog.selector.current(), -1)
                dialog.search_entry.insert(0, "not present")
                self.assertEqual(tuple(dialog.selector["values"]), ())
                self.assertIn("没有匹配", dialog.effect.get())
                self.assertFalse(dialog.validate())

                dialog.search_entry.delete(0, "end")
                dialog.search_entry.insert(0, "studio.shared 111111")
                self.assertEqual(len(dialog.selector["values"]), 1)
                self.assertEqual(dialog.selector.current(), -1)
                dialog.selector.current(0)
                dialog.selector.event_generate("<<ComboboxSelected>>")
                self.assertIn(first.sha256, dialog.effect.get())

                dialog.search_entry.delete(0, "end")
                dialog.search_entry.insert(0, "STUDIO.SHARED 222222")
                self.assertEqual(len(dialog.selector["values"]), 1)
                self.assertEqual(dialog.selector.current(), -1)
                self.assertFalse(dialog.validate())
                dialog.selector.current(0)
                dialog.selector.event_generate("<<ComboboxSelected>>")
                self.assertIn(second.sha256, dialog.effect.get())
                dialog.copy_version_reference()
                self.assertEqual(root.clipboard_get(),
                                 f"id=studio.shared\nversion=3\nsha256={second.sha256}")
                dialog.ok()
            except Exception as error:
                outcome.append(error)
                dialog.cancel()

        with patch.object(ui, "_mod_adapter", return_value=SimpleNamespace(dependency_request=lambda *_: None)):
            root.after(200, exercise)
            dialog = LocalModDialog(ui, [first, *other, second], lambda pin: pin.sha256)
        if outcome:
            raise outcome[0]
        self.assertEqual(dialog.result, second)

    def test_missing_preset_pin_can_copy_exact_reference_without_changing_draft(self):
        root, ui = self.make_window(mod_library=self.parent.parent)
        before = ui._draft_selection()
        digest = "1" * 64
        preset = self.parent.with_name("missing-preset.json")
        preset.write_text(json.dumps({"schema": 1, "pins": {"example.missing": {
            "version": 2, "sha256": digest, "enabled": True,
        }}}), encoding="utf-8")
        expected = f"example.missing · 版本 2\nSHA-256: {digest}"
        with (patch("tkinter.filedialog.askopenfilename", return_value=str(preset)),
              patch("tkinter.messagebox.askyesno", return_value=True) as offer,
              patch("tkinter.messagebox.askokcancel") as trial,
              patch("composer_ui.subprocess.Popen") as process):
            ui.preset_trial_button.invoke()
            self.assertIn(expected, offer.call_args.args[1])
            self.assertEqual(root.clipboard_get(), expected)
            self.assertIn("当前草稿未改", ui.status.get())
            trial.assert_not_called()
            process.assert_not_called()
        self.assertEqual(ui._draft_selection(), before)
        self.assertFalse(self.child.exists())

    def test_explicit_local_mod_choice_changes_only_the_in_memory_draft(self):
        from types import SimpleNamespace
        from scout_names import write_pair
        from share_assembly import SUFFIX, pack

        bundle, _player = self.make_paired_player()
        _root, ordinary = self.make_window(paired_root=bundle)
        self.assertNotIn("local_mod_actions", ordinary.children)

        folder = self.child.parent / "private imported library"
        root, ui = self.make_window(godot=self.engine, mod_library=folder)
        root.geometry("620x460")
        mod_button = ui.nametowidget("local_mod_actions.apply_local_mod")
        seed = self.child.with_name("named input.json")
        value = {**json.loads(self.original), "terrain": "canal_crossings", "schema": 2, "relay_site": "split_relay"}
        write_pair(seed, value, ("河风", "砾光"))
        intake = seed.with_name("source" + SUFFIX)
        pack(seed, intake)
        before = intake.read_bytes()
        with patch("tkinter.filedialog.askopenfilename", return_value=str(intake)):
            ui.open_button.invoke()
        root.update()
        self.assertTrue(mod_button.winfo_ismapped())
        self.assertLessEqual(mod_button.winfo_rooty() + mod_button.winfo_height(),
                             root.winfo_rooty() + root.winfo_height())
        parent = ui.parent_path
        receipt = ui.import_origin
        original = ui._draft_selection()
        self.assertTrue(ui.play_button.instate(["!disabled"]))
        choice = SimpleNamespace(mod_id="example.local", version="1.0.0", sha256="0" * 64)
        with (patch("composer_ui.import_module") as adaptation,
              patch("composer_ui.LocalModDialog") as dialog,
              patch("composer_ui.subprocess.Popen") as processes,
              patch("tkinter.filedialog.asksaveasfilename") as saved):
            helper = adaptation.return_value
            helper.imported_choices.return_value = (choice,)
            dialog.return_value.result = None
            mod_button.invoke()
            helper.apply_imported_choice.assert_not_called()
            self.assertEqual(ui._draft_selection(), original)
            self.assertTrue(ui.play_button.instate(["!disabled"]))
            dialog.return_value.result = choice
            helper.apply_imported_choice.side_effect = ValueError("pin changed")
            mod_button.invoke()
            self.assertEqual(ui._draft_selection(), original)
            self.assertTrue(ui.play_button.instate(["!disabled"]))
            self.assertIn("未应用本地 MOD", ui.status.get())
            helper.apply_imported_choice.side_effect = None
            helper.apply_imported_choice.return_value = original
            mod_button.invoke()
            self.assertTrue(ui.play_button.instate(["!disabled"]))
            helper.apply_imported_choice.return_value = {**original, "routes": "external", "fog": None}
            mod_button.invoke()
            helper.apply_imported_choice.assert_called_with(
                folder, mod_id=choice.mod_id, version=choice.version, sha256=choice.sha256, draft=original,
            )
            processes.assert_not_called()
            saved.assert_not_called()
        self.assertEqual(ui._draft_selection(), {**original, "routes": "external", "fog": None})
        self.assertEqual(ui.scout_names, ("河风", "砾光"))
        self.assertEqual(ui.parent_path, parent)
        self.assertIs(ui.import_origin, receipt)
        self.assertTrue(ui.play_button.instate(["disabled"]))
        self.assertEqual(intake.read_bytes(), before)
        self.assertFalse(self.child.exists())

    def test_mod_draft_preview_hint_does_not_promise_an_unconfigured_player(self):
        _root, ui = self.make_window(preview_available=False)
        self.assertFalse(hasattr(ui, "draft_play_button"))
        self.assertIn("此工具未配置试玩", ui._mod_draft_preview_hint())
        self.assertNotIn("无需另存", ui._mod_draft_preview_hint())

    def test_explicit_draft_preview_is_volatile_for_paired_and_source_engines(self):
        from unittest.mock import Mock
        from scout_names import read_optional

        bundle, _player = self.make_paired_player()
        for paired in (True, False):
            with self.subTest(paired=paired):
                root, ui = self.make_window(paired_root=bundle if paired else None,
                                            godot=None if paired else self.engine)
                root.geometry("481x439")
                ui.fog.set(NO_FOG)
                ui.routes.set("external")
                ui.routes.event_generate("<<ComboboxSelected>>")
                root.update()
                self.assertIn("可点「试玩草稿（不保存进度）」，无需另存", ui.status.get())
                with patch("composer_ui.ScoutNameDialog") as names_dialog:
                    names_dialog.return_value.result = ("河风", "砾光")
                    ui.names_button.invoke()
                root.update()
                self.assertIn("可点「试玩草稿（不保存进度）」，无需另存", ui.status.get())
                self.assertTrue(ui.draft_play_button.winfo_viewable())
                self.assertLessEqual(ui.draft_play_button.winfo_rooty() - root.winfo_rooty()
                                     + ui.draft_play_button.winfo_height(), root.winfo_height())
                self.assertTrue(ui.play_button.instate(["disabled"]))
                expected = ui._draft_selection()
                processes = [Mock(), Mock()]
                for process in processes:
                    process.poll.return_value = None
                with patch("composer_ui.subprocess.Popen", side_effect=processes) as launch, \
                        patch("composer_ui.filedialog.asksaveasfilename") as save_picker:
                    launch.assert_not_called()
                    ui.draft_play_button.invoke()
                    args = launch.call_args.args[0]
                    self.assertEqual(args[-4], "--")
                    self.assertEqual(args[-3], "--composition")
                    self.assertEqual(args[-1], "--draft-preview")
                    selection = Path(args[-2])
                    self.assertEqual(json.loads(selection.read_bytes()), expected)
                    self.assertEqual(read_optional(selection), ("河风", "砾光"))
                    self.assertEqual(ui._draft_selection(), expected)
                    self.assertTrue(ui.play_button.instate(["disabled"]))
                    self.assertEqual(self.parent.read_bytes(), self.original)
                    self.assertFalse(self.child.exists())
                    self.assertIsNone(ui.saved_preview)
                    ui.draft_play_button.invoke()
                    launch.assert_called_once()
                    save_picker.assert_not_called()
                    # Only remove known files; preserve anything we did not place.
                    foreign = selection.parent / "leave-me.txt"
                    foreign.write_text("not an owned receipt", encoding="utf-8")
                    processes[0].poll.return_value = 0
                    ui._collect_draft_session(processes[0], selection)
                    self.assertFalse(selection.exists())
                    self.assertIsNone(ui._draft_session)
                    self.assertIsNone(ui._draft_timer)
                    self.assertEqual(foreign.read_text(encoding="utf-8"), "not an owned receipt")
                    foreign.unlink()
                    foreign.parent.rmdir()
                    foreign.parent.parent.rmdir()
                    # Closing Creator while its second draft window is running only
                    # terminates that draft child and removes the owned temporary files.
                    ui.draft_play_button.invoke()
                    remaining = Path(launch.call_args.args[0][-2])
                    self.assertTrue(remaining.is_file())
                    ui.destroy()
                    processes[0].terminate.assert_not_called()
                    processes[1].terminate.assert_called_once()
                    self.assertIsNone(ui._draft_timer)
                    self.assertFalse(remaining.exists())
                    self.assertFalse(remaining.parent.parent.exists())

    def test_hosted_editor_draw_save_play_and_two_window_close(self):
        editor_path = Path(__file__).resolve().parents[3] / "examples" / "assembly-authored-field"
        with patch.object(sys, "path", [str(editor_path), *sys.path]):
            from hosted_field_editor import open_hosted_field_editor

        bundle, _player = self.make_paired_player()
        root, ui = self.make_window(paired_root=bundle, field_editor_factory=open_hosted_field_editor)
        root.geometry("481x439")
        root.update()
        edit = ui.edit_map_button
        self.assertTrue(edit.winfo_viewable())
        x = edit.winfo_rootx() + edit.winfo_width() // 2
        y = edit.winfo_rooty() + edit.winfo_height() // 2
        self.assertIs(root.winfo_containing(x, y), edit)
        ui.routes.set("external")
        ui.fog.set(NO_FOG)
        edit.invoke()
        editor = ui._field_editor
        child = editor.winfo_toplevel()
        root.update()
        self.assertTrue(child.winfo_viewable())
        self.assertEqual((editor.routes.get(), editor.fog.get()), ("external", "none"))
        editor.routes.set("grid_astar")
        editor.fog.set("shadow_fog")
        ui.fog.set("simple_fog")
        edit.invoke()
        self.assertIs(ui._field_editor, editor)
        self.assertEqual((editor.routes.get(), editor.fog.get()), ("grid_astar", "shadow_fog"))
        self.assertEqual((ui.routes.get(), ui.fog.get()), ("external", "simple_fog"))
        map_path = self.parent.with_name("own-board.txt")
        editor.new_blank_button.invoke()
        self.assertEqual((editor.routes.get(), editor.fog.get()), ("grid_astar", "shadow_fog"))
        editor.tool.set("#")
        editor.canvas.event_generate("<ButtonPress-1>", x=27, y=27)
        editor.canvas.event_generate("<ButtonRelease-1>", x=27, y=27)
        root.update()
        self.assertEqual(editor.field.rows[1][1], "#")
        with patch("tkinter.filedialog.asksaveasfilename", return_value=str(map_path)):
            editor.save_button.invoke()
        self.assertTrue(map_path.is_file())
        before = map_path.read_bytes()
        editor.routes.set("external")
        editor.fog.set("none")
        with patch.object(ui, "_start_volatile_preview") as play:
            editor.play_button.invoke()
            play.assert_called_once()
            self.assertEqual(play.call_args.kwargs["board"], before.decode("ascii").replace("\n", ""))
            self.assertEqual(play.call_args.args[0]["routes"], "external")
            self.assertIsNone(play.call_args.args[0]["fog"])
            self.assertNotIn(str(map_path), repr(play.call_args))
        editor.field.paint(1, 1, ".")
        changed_fog = NO_FOG if ui.fog.get() != NO_FOG else "simple_fog"
        ui.fog.set(changed_fog)
        close = lambda: root.tk.call(root.protocol("WM_DELETE_WINDOW"))
        with patch("tkinter.messagebox.askokcancel", side_effect=[False, True, False, True, True]) as ask:
            close()
            self.assertEqual(ask.call_count, 1)
            self.assertTrue(child.winfo_exists())
            close()
            self.assertEqual(ask.call_count, 3)
            self.assertTrue(child.winfo_exists())
            self.assertTrue(root.winfo_exists())
            self.assertEqual(editor.field.rows[1][1], ".")
            self.assertEqual(ui.fog.get(), changed_fog)
            self.assertEqual(map_path.read_bytes(), before)
            # Test cleanup destroys Tk normally; intercept only the final commit.
            with patch.object(root, "destroy") as destroy:
                close()
                destroy.assert_called_once()
            self.assertEqual(ask.call_count, 5)

    def test_hosted_field_work_saves_and_plays_only_exact_derivative(self):
        editor_path = Path(__file__).resolve().parents[3] / "examples" / "assembly-authored-field"
        with patch.object(sys, "path", [str(editor_path), *sys.path]):
            from hosted_field_editor import open_hosted_field_editor

        bundle, _player = self.make_paired_player()
        root, ui = self.make_window(paired_root=bundle, field_editor_factory=open_hosted_field_editor)
        root.update()
        ui.routes.set("external")
        ui.fog.set(NO_FOG)
        ui.edit_map_button.invoke()
        editor = ui._field_editor
        root.update()
        self.assertIsNotNone(editor)
        self.assertTrue(editor.save_work_button.winfo_viewable())
        a = self.parent.with_name("a.mira-field.json")
        b = self.parent.with_name("b.mira-field.json")
        with patch("tkinter.filedialog.asksaveasfilename", return_value=str(a)):
            editor.save_work_button.invoke()
        original = editor.work_io.read_work(a)
        before = a.read_bytes()
        with patch("tkinter.filedialog.askopenfilename", return_value=str(a)) as picker:
            editor.open_button.invoke()
            picker.assert_called_once()
        self.assertEqual(editor.work_parent_text.get(), "无直接父件（原始作品）")
        self.assertTrue(editor.play_button.instate(["disabled"]))  # No TXT/draft bypass.
        editor.fog.set("shadow_fog")
        self.assertTrue(editor.play_work_button.instate(["disabled"]))
        with patch("tkinter.filedialog.asksaveasfilename", return_value=str(a)):
            editor.save_work_button.invoke()
        self.assertEqual(a.read_bytes(), before)
        with patch("tkinter.filedialog.asksaveasfilename", return_value=str(b)):
            editor.save_work_button.invoke()
        child = editor.work_io.read_work(b)
        child_before = b.read_bytes()
        self.assertEqual(editor.work_parent_text.get(), f"直接父件 SHA-256：{original.fingerprint}")
        self.assertEqual(child.direct_parent_sha256, original.fingerprint)
        with (patch("tkinter.filedialog.askopenfilename") as picker,
              patch.object(ui, "_start_volatile_preview") as player):
            editor.play_work_button.invoke()
            picker.assert_not_called()  # No external Python or Godot selection.
            player.assert_called_once()
            self.assertEqual(player.call_args.args[0]["routes"], "external")
            self.assertEqual(player.call_args.args[0]["fog"], "shadow_fog")
            self.assertEqual(player.call_args.kwargs, {"board": child.board.decode("ascii").replace("\n", "")})
            self.assertNotIn(str(b), repr(player.call_args))
            self.assertEqual(a.read_bytes(), before)
            self.assertEqual(b.read_bytes(), child_before)
            player.reset_mock()
            b.write_bytes(before)
            editor.play_work_button.invoke()
            player.assert_not_called()
            self.assertIn("未启动试玩", editor.player_status.get())

        b.write_bytes(child_before)
        children = [Mock() for _ in range(3)]
        for proc in children:
            proc.poll.return_value = None
        with patch("composer_ui.subprocess.Popen", side_effect=children) as launch:
            failed, clean, replaced = children

            def launch_and_get_session(proc):
                editor.play_work_button.invoke()
                self.assertIn("已请求", editor.player_status.get())
                session = ui._draft_session
                self.assertIsNotNone(session)
                self.assertIs(session[0], proc)
                return session

            session = launch_and_get_session(failed)
            failed.poll.return_value = 7
            ui._collect_draft_session(*session)
            self.assertIn("退出码 7", editor.player_status.get())
            self.assertIn("重新试玩", editor.player_status.get())

            session = launch_and_get_session(clean)
            clean.poll.return_value = 0
            ui._collect_draft_session(*session)
            self.assertNotIn("异常结束", editor.player_status.get())

            session = launch_and_get_session(replaced)
            with patch("tkinter.filedialog.askopenfilename", return_value=str(a)):
                editor.open_button.invoke()
            self.assertIn("已验证并打开", editor.status.get())
            self.assertIn("可点「试玩已保存场地作品", editor.status.get())
            after_open = editor.player_status.get()
            replaced.poll.return_value = 9
            ui._collect_draft_session(*session)
            self.assertEqual(editor.player_status.get(), after_open)
            self.assertEqual(launch.call_count, 3)
        self.assertEqual(a.read_bytes(), before)
        self.assertEqual(b.read_bytes(), child_before)

    def test_home_open_routes_one_received_field_work_without_a_second_picker_or_autoplay(self):
        editor_path = Path(__file__).resolve().parents[3] / "examples" / "assembly-authored-field"
        with patch.object(sys, "path", [str(editor_path), *sys.path]):
            from hosted_field_editor import open_hosted_field_editor, read_bundled_field
            from field_work_data import FieldWork

        bundle, _player = self.make_paired_player()
        root, ui = self.make_window(paired_root=bundle, field_editor_factory=open_hosted_field_editor)
        root.geometry("481x439")
        root.update()
        button = ui.open_button
        self.assertIn("场地", button.cget("text"))
        self.assertIs(root.winfo_containing(button.winfo_rootx() + button.winfo_width() // 2,
                                            button.winfo_rooty() + button.winfo_height() // 2), button)
        a = self.parent.with_name("received.mira-field.json")
        fake = self.parent.with_name("invalid.mira-field.json")
        original = FieldWork(read_bundled_field(), "external", "none", None)
        a.write_bytes(original.payload())
        fake.write_bytes(b"{}")
        selection = (ui.parent_path, ui._draft_state())
        with (patch("tkinter.filedialog.askopenfilename", return_value=str(a)) as picker,
              patch("composer_ui.subprocess.Popen") as start):
            button.invoke()
            picker.assert_called_once()
            self.assertIn(("收到的场地作品", "*.mira-field.json"), picker.call_args.kwargs["filetypes"])
            start.assert_not_called()
        editor = ui._field_editor
        self.assertEqual((editor.field.bytes(), editor.routes.get(), editor.fog.get()),
                         (original.board, "external", "none"))
        self.assertTrue(editor.play_work_button.instate(["!disabled"]))
        self.assertEqual((ui.parent_path, ui._draft_state()), selection)

        editor.fog.set("shadow_fog")
        with (patch("tkinter.filedialog.askopenfilename", return_value=str(fake)) as picker,
              patch("tkinter.messagebox.askokcancel") as ask):
            button.invoke()
            picker.assert_called_once()
            ask.assert_not_called()
        self.assertIs(ui._field_editor, editor)
        self.assertIn("地图未打开", editor.status.get())
        self.assertEqual(editor.fog.get(), "shadow_fog")
        with (patch("tkinter.filedialog.askopenfilename", return_value=str(a)) as picker,
              patch("tkinter.messagebox.askokcancel", return_value=False) as ask):
            button.invoke()
            picker.assert_called_once()
            ask.assert_called_once()
        self.assertEqual(editor.fog.get(), "shadow_fog")
        self.assertEqual(a.read_bytes(), original.payload())
        self.assertEqual((ui.parent_path, ui._draft_state()), selection)

        _other_root, source = self.make_window(godot=self.engine)
        self.assertNotIn("场地", source.open_button.cget("text"))
        with patch("tkinter.filedialog.askopenfilename", return_value=str(a)) as picker:
            source.open_button.invoke()
            self.assertNotIn(("收到的场地作品", "*.mira-field.json"), picker.call_args.kwargs["filetypes"])
        self.assertIn("需要带配套地图编辑器", source.status.get())

    def test_fixed_sample_starts_without_dialog_or_editing_the_current_work(self):
        bundle, engine = self.make_paired_player()
        root, ui = self.make_window(paired_root=bundle)
        root.geometry("620x460")
        root.update_idletasks()
        self.assertTrue(ui.sample_button.winfo_ismapped())
        self.assertLessEqual(ui.sample_button.winfo_rootx() + ui.sample_button.winfo_width(),
                             root.winfo_rootx() + root.winfo_width())
        self.assertTrue(ui.play_button.instate(["disabled"]))
        draft = (ui.terrain.get(), ui.routes.get(), ui.fog.get(), ui.parent_path)
        with (patch("composer_ui.subprocess.Popen") as proc,
              patch("tkinter.filedialog.askopenfilename") as opened,
              patch("tkinter.filedialog.asksaveasfilename") as saved):
            proc.assert_not_called()
            proc.return_value.poll.return_value = None
            ui.sample_button.invoke()
            self.assertIn("示例不保存进度", ui.status.get())
            ui.sample_button.invoke()
            self.assertIn("试玩已在运行", ui.status.get())
            expected = proc.call_args.args[0]
            self.assertEqual(expected, [str(engine), "--", "--sample"])
            self.assertFalse(proc.call_args.kwargs["shell"])
            proc.assert_called_once()
            opened.assert_not_called()
            saved.assert_not_called()
        self.assertEqual((ui.terrain.get(), ui.routes.get(), ui.fog.get(), ui.parent_path), draft)
        self.assertIsNone(ui.saved_preview)
        self.assertFalse(self.child.exists())
        self.assertEqual(self.parent.read_bytes(), self.original)
        other_root, source_ui = self.make_window(godot=self.engine)
        other_root.update_idletasks()
        self.assertFalse(source_ui.sample_button.winfo_ismapped())

    def test_paired_player_starts_only_after_explicit_click(self):
        bundle, player = self.make_paired_player()
        _, ui = self.make_window(paired_root=bundle)
        self.assertTrue(ui.play_button.winfo_ismapped())
        with (patch("composer_ui.subprocess.Popen") as process,
              patch("tkinter.filedialog.asksaveasfilename", return_value=str(self.child))):
            ui.play_button.invoke()
            ui.save_button.invoke()
            process.assert_not_called()
            ui.play_button.invoke()
            process.assert_called_once()
            self.assertFalse(process.call_args.kwargs["shell"])
            self.assertEqual(process.call_args.kwargs["cwd"], player.parent)
            self.assertEqual(process.call_args.args[0],
                             [str(player), "--", "--composition", str(self.child)])

    def test_open_existing_plays_original_without_rewriting_then_edits_require_save(self):
        bundle, player = self.make_paired_player()
        root, ui = self.make_window(paired_root=bundle)
        original = {**json.loads(self.original), "routes": "external", "fog": None}
        self.child.write_text(json.dumps(original), encoding="utf-8")
        before = self.child.read_bytes()
        fork = self.child.with_name("new fork.json")
        self.assertIn("默认模板", ui.parent_label.get())
        self.assertTrue(ui.play_button.instate(["disabled"]))
        with patch("composer_ui.subprocess.Popen") as process:
            with patch("tkinter.filedialog.askopenfilename", return_value=str(self.child)):
                ui.open_button.invoke()
            process.assert_not_called()
            self.assertIn("已有组合", ui.parent_label.get())
            self.assertTrue(ui.play_button.instate(["!disabled"]))
            ui.play_button.invoke()
            self.assertEqual(process.call_args.args[0],
                             [str(player), "--", "--composition", str(self.child)])
            self.assertEqual(before, self.child.read_bytes())
            process.return_value.poll.return_value = 0
            ui.fog.set("simple_fog")
            ui.fog.event_generate("<<ComboboxSelected>>")
            root.update()
            self.assertTrue(ui.play_button.instate(["disabled"]))
            self.assertIn("改动未保存", ui.status.get())
            ui.play_button.invoke()
            process.assert_called_once()
            with patch("tkinter.filedialog.asksaveasfilename", return_value=str(fork)):
                ui.save_button.invoke()
            ui.play_button.invoke()
            self.assertEqual(process.call_count, 2)
            self.assertEqual(process.call_args.args[0][-1], str(fork))
            self.assertEqual(json.loads(fork.read_bytes()), {**original, "fog": "simple_fog"})
            self.assertEqual(before, self.child.read_bytes())

    def test_failed_reopen_or_externally_changed_original_does_not_start(self):
        bundle, _ = self.make_paired_player()
        _, ui = self.make_window(paired_root=bundle)
        self.child.write_bytes(self.original)
        with patch("composer_ui.subprocess.Popen") as process:
            with patch("tkinter.filedialog.askopenfilename", return_value=str(self.child)):
                ui.open_button.invoke()
            self.assertTrue(ui.play_button.instate(["!disabled"]))
            self.child.write_text(json.dumps({**json.loads(self.original), "fog": None}),
                                  encoding="utf-8")
            ui.play_button.invoke()
            process.assert_not_called()
            self.assertIn("组合有变化", ui.status.get())
            with patch("tkinter.filedialog.askopenfilename",
                       return_value=str(self.child.with_name("missing.json"))):
                ui.open_button.invoke()
            self.assertIn("未打开组合", ui.status.get())
            self.assertTrue(ui.play_button.instate(["!disabled"]))
            ui.play_button.invoke()
            process.assert_not_called()
            self.assertIn("组合有变化", ui.status.get())

    def test_compact_work_details_scroll_without_hiding_save_play_or_mod_actions(self):
        from scout_names import write_pair
        from share_assembly import SUFFIX, pack

        bundle, _player = self.make_paired_player()
        root, ui = self.make_window(paired_root=bundle, allow_library_choice=True)
        root.geometry("481x439")
        callback_errors = []
        root.report_callback_exception = lambda _kind, error, _trace: callback_errors.append(error)
        source = self.child.with_name("双闸练习.json")
        incoming = self.child.with_name("朋友的分站配方" + SUFFIX)
        output = self.child.with_name("同伴版本" + SUFFIX)
        library = self.child.parent / "private"
        library.mkdir(mode=0o700)
        value = {**json.loads(self.original), "terrain": "canal_crossings", "schema": 2, "relay_site": "split_relay"}
        write_pair(source, value, ("森林边缘侦察员", "水闸下游侦察员"))
        pack(source, incoming)
        original_bytes = incoming.read_bytes()

        def controls_visible():
            root.update()
            for widget in (ui.save_button, ui.play_button, ui.apply_mod_button, ui.import_mod_button,
                           ui.export_mod_button, ui.preset_trial_button, ui.authored_map_button):
                self.assertTrue(widget.winfo_viewable())
                x = widget.winfo_rootx() - root.winfo_rootx()
                y = widget.winfo_rooty() - root.winfo_rooty()
                self.assertGreaterEqual(min(x, y), 0)
                self.assertLessEqual(x + widget.winfo_width(), root.winfo_width())
                self.assertLessEqual(y + widget.winfo_height(), root.winfo_height())
                self.assertLessEqual(widget.winfo_reqwidth(), widget.winfo_width())

        self.assertEqual(ui._terrain_id(), "chunk_map")
        controls_visible()
        preset, authored = ui.preset_trial_button, ui.authored_map_button
        self.assertLess(preset.winfo_rootx() + preset.winfo_width(), authored.winfo_rootx())
        for button in (preset, authored):
            x = button.winfo_rootx() + button.winfo_width() // 2
            y = button.winfo_rooty() + button.winfo_height() // 2
            self.assertIs(root.winfo_containing(x, y), button)
        with patch("composer_ui.filedialog.askopenfilename", return_value=str(incoming)):
            ui.open_button.invoke()
        controls_visible()
        self.assertIn("森林边缘侦察员", ui.preview.get())
        self.assertIn("分站值守", ui.preview.get())
        # Scroll the actual detail viewport with mouse, then with the keyboard.
        canvas = ui.detail_canvas
        self.assertLess(canvas.yview()[1], 1.0)
        canvas.event_generate("<MouseWheel>", delta=-120)
        root.update()
        self.assertGreater(canvas.yview()[0], 0.0)
        root.focus_force()
        root.update()
        root.event_generate("<Control-Prior>")
        root.update()
        self.assertEqual(canvas.yview()[0], 0.0)
        root.event_generate("<Control-Next>")
        root.update()
        self.assertGreater(canvas.yview()[0], 0.0)
        controls_visible()
        choose_library = ui.nametowidget("local_mod_actions.choose_local_library")
        with patch("composer_ui.filedialog.askdirectory", return_value=str(library)):
            choose_library.invoke()
        self.assertEqual(choose_library.tk_focusNext(), ui.apply_mod_button)
        self.assertEqual(ui.apply_mod_button.tk_focusNext(), ui.import_mod_button)
        self.assertEqual(ui.import_mod_button.tk_focusNext(), ui.export_mod_button)
        self.assertEqual(ui.export_mod_button.tk_focusNext(), ui.export_support_mod_button)
        self.assertEqual(ui.export_support_mod_button.tk_focusNext(), ui.preset_trial_button)
        ui.fog.set(NO_FOG)
        ui.fog.event_generate("<<ComboboxSelected>>")
        controls_visible()
        self.assertTrue(ui.play_button.instate(["disabled"]))
        with patch("composer_ui.filedialog.askopenfilename", return_value="") as import_picker:
            ui.import_mod_button.invoke()
            import_picker.assert_called_once()
        with patch("composer_ui.ModExportIDDialog") as export_prompt:
            export_prompt.return_value.result = None
            ui.export_mod_button.invoke()
            export_prompt.assert_called_once()
        with patch("composer_ui.filedialog.asksaveasfilename", return_value=""):
            ui.save_button.invoke()
        self.assertFalse(output.exists())
        self.assertEqual(list(library.iterdir()), [])
        with patch("composer_ui.filedialog.asksaveasfilename", return_value=str(output)):
            ui.save_button.invoke()
        controls_visible()
        self.assertTrue(output.is_file())
        self.assertEqual(incoming.read_bytes(), original_bytes)
        self.assertTrue(ui.play_button.instate(["!disabled"]))
        with patch("composer_ui.subprocess.Popen") as process:
            ui.play_button.invoke()
            process.assert_called_once()
        root.geometry("620x460")
        controls_visible()
        self.assertEqual(callback_errors, [])

    def test_choose_map_save_and_play_from_official_catalog(self):
        bundle, player = self.make_paired_player()
        root, ui = self.make_window(paired_root=bundle)
        self.assertEqual(ui.terrain.get(), "默认山脊")
        self.assertEqual(tuple(ui.terrain["values"]), ("双闸水道", "默认山脊"))
        root.geometry("620x460")
        preview_label = ui.preview_label

        def assert_unclipped():
            root.update()
            for widget in (preview_label, ui.status_label, ui.save_button):
                self.assertTrue(widget.winfo_viewable())
                self.assertGreaterEqual(widget.winfo_width(), widget.winfo_reqwidth())
                self.assertGreaterEqual(widget.winfo_height(), widget.winfo_reqheight())
                self.assertLessEqual(widget.winfo_rooty() - root.winfo_rooty() + widget.winfo_height(),
                                     root.winfo_height())
                self.assertLessEqual(widget.winfo_rootx() - root.winfo_rootx() + widget.winfo_width(),
                                     root.winfo_width())

        self.assertIn("可自由练习移动，没有任务目标", ui.preview.get())
        self.assertNotIn("金色中继区", ui.preview.get())
        assert_unclipped()
        ui.terrain.current(0)
        ui.terrain.event_generate("<<ComboboxSelected>>")
        root.update()
        self.assertIn("地图 双闸水道", ui.preview.get())
        self.assertIn("两道水道各有一个闸口", ui.preview.get())
        self.assertIn("金色中继区的不同格", ui.preview.get())
        self.assertNotIn("没有任务目标", ui.preview.get())
        self.assertIn("未保存", ui.status.get())
        self.assertFalse(ui.save_button.instate(["disabled"]))
        assert_unclipped()
        with (patch("composer_ui.subprocess.Popen") as process,
              patch("tkinter.filedialog.asksaveasfilename", return_value=str(self.child))):
            ui.save_button.invoke()
            process.assert_not_called()
            ui.play_button.invoke()
            process.assert_called_once()
            self.assertEqual(process.call_args.args[0],
                             [str(player), "--", "--composition", str(self.child)])
        self.assertEqual(json.loads(self.child.read_bytes()),
                         {**json.loads(self.original), "terrain": "canal_crossings"})
        self.assertEqual(self.parent.read_bytes(), self.original)

    def test_legacy_open_relay_edit_and_v2_save_use_only_fixed_sites(self):
        bundle, _player = self.make_paired_player()
        root, ui = self.make_window(paired_root=bundle)
        legacy_choice = {**json.loads(self.original), "terrain": "canal_crossings"}
        legacy = self.child.with_name("old canal.json")
        legacy.write_text(json.dumps(legacy_choice), encoding="utf-8")
        original = legacy.read_bytes()
        self.assertFalse(ui.relay_site.winfo_ismapped())
        with patch("composer_ui.subprocess.Popen") as process:
            with patch("tkinter.filedialog.askopenfilename", return_value=str(legacy)):
                ui.open_button.invoke()
            root.update()
            self.assertTrue(ui.relay_site.winfo_ismapped())
            self.assertEqual(tuple(ui.relay_site["values"]), ("东侧中继站", "下游中继站", "分站值守"))
            self.assertEqual(ui.relay_site.get(), "东侧中继站")
            process.assert_not_called()
            ui.play_button.invoke()
            self.assertEqual(process.call_args.args[0][-1], str(legacy))
            self.assertEqual(legacy.read_bytes(), original)
            process.return_value.poll.return_value = 0

            v1_copy = self.child.with_name("same v1.json")
            with patch("tkinter.filedialog.asksaveasfilename", return_value=str(v1_copy)):
                ui.save_button.invoke()
            self.assertEqual(json.loads(v1_copy.read_bytes()), legacy_choice)

            ui.relay_site.current(1)
            ui.relay_site.event_generate("<<ComboboxSelected>>")
            root.update()
            self.assertTrue(ui.play_button.instate(["disabled"]))
            with patch("tkinter.filedialog.asksaveasfilename", return_value=str(legacy)):
                ui.save_button.invoke()
            self.assertEqual(legacy.read_bytes(), original)
            self.assertTrue(ui.play_button.instate(["disabled"]))
            with patch("tkinter.filedialog.asksaveasfilename", return_value=str(self.child)):
                ui.save_button.invoke()
            self.assertEqual(json.loads(self.child.read_bytes()),
                             {**legacy_choice, "schema": 2, "relay_site": "lower_relay"})
            ui.play_button.invoke()
            self.assertEqual(process.call_args.args[0][-1], str(self.child))
            self.assertEqual(process.call_count, 2)

            with patch("tkinter.filedialog.askopenfilename", return_value=str(self.child)):
                ui.open_button.invoke()
            self.assertEqual(ui.relay_site.get(), "下游中继站")
            ui.relay_site.current(0)
            ui.relay_site.event_generate("<<ComboboxSelected>>")
            root.update()
            east = self.child.with_name("new east.json")
            with patch("tkinter.filedialog.asksaveasfilename", return_value=str(east)):
                ui.save_button.invoke()
            self.assertEqual(json.loads(east.read_bytes()),
                             {**legacy_choice, "schema": 2, "relay_site": "east_relay"})
            ui.terrain.current(list(ui.terrain["values"]).index("默认山脊"))
            ui.terrain.event_generate("<<ComboboxSelected>>")
            root.update()
            self.assertFalse(ui.relay_site.winfo_ismapped())
            self.assertTrue(ui.play_button.instate(["disabled"]))
            ridge = self.child.with_name("back to ridge.json")
            with patch("tkinter.filedialog.asksaveasfilename", return_value=str(ridge)):
                ui.save_button.invoke()
            self.assertEqual(json.loads(ridge.read_bytes()), json.loads(self.original))
        self.assertEqual(legacy.read_bytes(), original)

    def test_open_then_new_then_save_and_play_with_visible_compact_status(self):
        bundle, _player = self.make_paired_player()
        root, ui = self.make_window(paired_root=bundle)
        root.geometry("620x460")
        with patch("tkinter.filedialog.askopenfilename", return_value=str(self.parent)):
            ui.open_button.invoke()
        self.assertIn("已有组合", ui.parent_label.get())
        self.assertEqual(ui.save_button["text"], "另存为新组合…")
        self.assertTrue(ui.play_button.instate(["!disabled"]))

        with (patch("composer_ui.subprocess.Popen") as process,
              patch("composer_ui.compose._read_composition",
                    side_effect=AssertionError("new mode tried reading an existing JSON"))):
            ui.new_button.invoke()
            self.assertIsNone(ui.parent_path)
            self.assertIn("无父文件", ui.parent_label.get())
            self.assertEqual(ui.save_button["text"], "保存新组合…")
            self.assertTrue(ui.play_button.instate(["disabled"]))
            self.assertIn("固定组件", ui.preview.get())
            for chooser, option in (
                (ui.terrain, "双闸水道"), (ui.routes, "external"), (ui.fog, "shadow_fog"),
                (ui.relay_site, "下游中继站"),
            ):
                chooser.current(list(chooser["values"]).index(option))
                chooser.event_generate("<<ComboboxSelected>>")
                root.update()
            with patch("tkinter.filedialog.asksaveasfilename", return_value=str(self.parent)):
                ui.save_button.invoke()
            self.assertIn("未保存", ui.status.get())
            self.assertEqual(self.parent.read_bytes(), self.original)
            with patch("tkinter.filedialog.asksaveasfilename", return_value=str(self.child)):
                ui.save_button.invoke()
            root.update()
            process.assert_not_called()
            self.assertIn("新组合已保存", ui.status.get())
            self.assertTrue(ui.play_button.instate(["!disabled"]))
            top = ui.status_label.winfo_rooty() - root.winfo_rooty()
            self.assertGreaterEqual(top, 0)
            self.assertLess(top + ui.status_label.winfo_height(), root.winfo_height())
        expected = {**json.loads(self.original), "schema": 2, "terrain": "canal_crossings",
                    "routes": "external", "fog": "shadow_fog", "relay_site": "lower_relay"}
        self.assertEqual(json.loads(self.child.read_bytes()), expected)
        with patch("composer_ui.subprocess.Popen") as process:
            ui.play_button.invoke()
            process.assert_called_once()
            self.assertEqual(process.call_args.args[0][-1], str(self.child))

    def test_hiding_relay_when_switching_maps_drops_explicit_or_inherited_site(self):
        baseline = json.loads(self.original)
        for version in (1, 2):
            with self.subTest(version=version):
                old = self.child.with_name(f"original v{version}.json")
                new = self.child.with_name(f"new ridge from v{version}.json")
                original = {**baseline, "terrain": "canal_crossings", "schema": version}
                if version == 2:
                    original["relay_site"] = "lower_relay"
                old.write_text(json.dumps(original), encoding="utf-8")
                before = old.read_bytes()
                root, ui = self.make_window(godot=self.engine)
                with patch("tkinter.filedialog.askopenfilename", return_value=str(old)):
                    ui.open_button.invoke()
                if version == 1:
                    ui.relay_site.current(1)
                    ui.relay_site.event_generate("<<ComboboxSelected>>")
                    root.update()
                self.assertEqual(ui.relay_site.get(), "下游中继站")
                ui.terrain.current(list(ui.terrain["values"]).index("默认山脊"))
                ui.terrain.event_generate("<<ComboboxSelected>>")
                root.update()
                self.assertFalse(ui.relay_site.winfo_ismapped())
                self.assertTrue(ui.play_button.instate(["disabled"]))
                with patch("tkinter.filedialog.asksaveasfilename", return_value=str(new)):
                    ui.save_button.invoke()
                self.assertEqual(json.loads(new.read_bytes()), baseline)
                self.assertEqual(old.read_bytes(), before)

    def test_name_dialog_cancel_preserves_original_and_confirmation_saves_pair(self):
        from scout_names import attachment_for, read_optional, write_pair

        bundle, _player = self.make_paired_player()
        _root, ui = self.make_window(paired_root=bundle)
        old = self.child.with_name("existing named draft.json")
        write_pair(old, json.loads(self.original), ("河风", "砾光"))
        old_sidecar = attachment_for(old)
        original = (old.read_bytes(), old_sidecar.read_bytes())
        with patch("tkinter.filedialog.askopenfilename", return_value=str(old)):
            ui.open_button.invoke()
        self.assertEqual(ui.scout_names, ("河风", "砾光"))
        self.assertTrue(ui.play_button.instate(["!disabled"]))
        with patch("composer_ui.ScoutNameDialog") as dialog:
            dialog.return_value.result = None
            ui.names_button.invoke()
            self.assertTrue(ui.play_button.instate(["!disabled"]))
            self.assertEqual(ui.scout_names, ("河风", "砾光"))
            self.assertEqual((old.read_bytes(), old_sidecar.read_bytes()), original)
            dialog.return_value.result = ("雨行", "岩灯")
            ui.names_button.invoke()
        self.assertTrue(ui.play_button.instate(["disabled"]))
        self.assertIn("雨行 / 岩灯", ui.preview.get())
        with (patch("tkinter.filedialog.asksaveasfilename", return_value=str(self.child)),
              patch("composer_ui.subprocess.Popen") as process):
            ui.save_button.invoke()
            process.assert_not_called()
            self.assertEqual(self.child.read_bytes(), original[0])
            self.assertEqual(read_optional(self.child), ("雨行", "岩灯"))
            ui.play_button.invoke()
            process.assert_called_once()
            self.assertEqual(process.call_args.args[0][-1], str(self.child))
        self.assertEqual((old.read_bytes(), old_sidecar.read_bytes()), original)

    def test_share_one_work_open_play_and_remix_without_touching_the_package(self):
        from hashlib import sha256
        from scout_names import attachment_for
        from share_assembly import LINEAGE, SUFFIX
        from zipfile import ZipFile

        bundle, _player = self.make_paired_player()
        author_root, author = self.make_window(paired_root=bundle)
        author_root.geometry("620x460")
        author.new_button.invoke()
        for control, choice in (
            (author.terrain, "双闸水道"), (author.routes, "external"),
            (author.fog, NO_FOG), (author.relay_site, "分站值守"),
        ):
            control.current(list(control["values"]).index(choice))
            control.event_generate("<<ComboboxSelected>>")
            author_root.update()
        self.assertTrue(author.share_button.instate(["disabled"]))
        with patch("composer_ui.ScoutNameDialog") as dialog:
            dialog.return_value.result = ("河风", "砾光")
            author.names_button.invoke()
        with patch("tkinter.filedialog.asksaveasfilename", return_value=str(self.child)):
            author.save_button.invoke()
        self.assertTrue(author.share_button.instate(["!disabled"]))
        changed_attachment = attachment_for(self.child)
        attachment_bytes = changed_attachment.read_bytes()
        changed_attachment.write_text('{"scout_names":["Different","Draft"]}', encoding="utf-8")
        refused = self.child.with_name("refuse externally changed work" + SUFFIX)
        with patch("tkinter.filedialog.asksaveasfilename", return_value=str(refused)):
            author.share_button.invoke()
        self.assertIn("已变化", author.status.get())
        self.assertFalse(refused.exists())
        changed_attachment.write_bytes(attachment_bytes)
        package = self.child.with_name(("这是一份很长的共享作品名称" * 5) + " & sent work" + SUFFIX)
        with patch("tkinter.filedialog.asksaveasfilename", return_value=str(package)):
            author.share_button.invoke()
        self.assertIn("只需分享这一个文件", author.status.get())
        self.assertTrue(package.is_file())
        originals = {p: p.read_bytes() for p in (self.child, attachment_for(self.child), package)}
        source = sha256(originals[package]).hexdigest()
        with ZipFile(package) as archive:
            self.assertNotIn(LINEAGE, archive.namelist())

        reader_root, reader = self.make_window(paired_root=bundle)
        reader_root.geometry("620x460")

        def visible_source_line(composer):
            label = composer.origin_label
            self.assertTrue(label.winfo_viewable())
            return str(label.getvar(label.cget("textvariable")))

        def check_visible_workflow():
            reader_root.update_idletasks()
            for widget in (reader.open_button, reader.save_button, reader.share_button,
                           reader.play_button, reader.origin_label, reader.status_label):
                x = widget.winfo_rootx() - reader_root.winfo_rootx()
                y = widget.winfo_rooty() - reader_root.winfo_rooty()
                self.assertGreaterEqual(x, 0)
                self.assertGreaterEqual(y, 0)
                self.assertLessEqual(x + widget.winfo_width(), reader_root.winfo_width())
                self.assertLessEqual(y + widget.winfo_height(), reader_root.winfo_height())
                self.assertLessEqual(widget.winfo_reqwidth(), widget.winfo_width())
                self.assertLessEqual(widget.winfo_reqheight(), widget.winfo_height())

        with (patch("tkinter.filedialog.askopenfilename", return_value=str(package)),
              patch("composer_ui.subprocess.Popen") as process):
            reader.open_button.invoke()
            reader_root.update()
            self.assertIn("共享作品", reader.parent_label.get())
            self.assertIn("可直接试玩", reader.status.get())
            self.assertIn("原包不变", reader.status.get())
            self.assertIn(f"本包指纹：{source[:12]} · 上游自述：未声明", visible_source_line(reader))
            check_visible_workflow()
            self.assertIn("分站值守（每站各一人）", reader.preview.get())
            self.assertIn("河风 / 砾光", reader.preview.get())
            process.assert_not_called()
            imported = reader.parent_path
            self.assertEqual(imported.name, "composition.json")
            self.assertTrue(reader.share_button.instate(["!disabled"]))
            reader.play_button.invoke()
            self.assertEqual(process.call_args.args[0][-1], str(imported))
            process.return_value.poll.return_value = 0
            reader.fog.set("simple_fog")
            reader.fog.event_generate("<<ComboboxSelected>>")
            reader_root.update()
            self.assertTrue(reader.share_button.instate(["disabled"]))
            self.assertTrue(reader.play_button.instate(["disabled"]))
            self.assertIn("另存自己的副本", reader.status.get())
            self.assertIn(f"本包指纹：{source[:12]} · 上游自述：未声明", visible_source_line(reader))
            check_visible_workflow()
            self.assertEqual(reader.save_button["text"], "另存作品包…")
            with patch("tkinter.filedialog.asksaveasfilename", return_value=str(package)):
                reader.save_button.invoke()
            self.assertIn("未保存作品包", reader.status.get())
            self.assertEqual(package.read_bytes(), originals[package])
            remix = package.with_name(("我另存的作品名称" * 8) + " & new remix" + SUFFIX)
            staging = []

            def tracked_temp(*args, **kwargs):
                folder = real_temp(*args, **kwargs)
                staging.append(Path(folder.name))
                return folder

            real_temp = tempfile.TemporaryDirectory
            with (patch("tkinter.filedialog.asksaveasfilename", return_value=str(remix)) as save_dialog,
                  patch("composer_ui.tempfile.TemporaryDirectory", side_effect=tracked_temp)):
                reader.save_button.invoke()
            self.assertEqual(save_dialog.call_args.kwargs["initialfile"],
                             package.name[:-len(SUFFIX)] + "-改编" + SUFFIX)
            self.assertEqual(len(staging), 1)
            self.assertFalse(staging[0].exists())
            self.assertIn(f"你的作品包已另存：{remix.name}", reader.status.get())
            self.assertIn("未启动试玩", reader.status.get())
            self.assertIn(f"上游自述：{source[:12]}", visible_source_line(reader))
            check_visible_workflow()
            with ZipFile(remix) as archive:
                recipe = archive.read("composition.json")
                self.assertEqual(json.loads(recipe)["fog"], "simple_fog")
                self.assertEqual(json.loads(recipe)["relay_site"], "split_relay")
                self.assertEqual(archive.read("composition.json.names.json"), originals[attachment_for(self.child)])
                self.assertEqual(json.loads(archive.read(LINEAGE)), {"upstream_sha256": source})
            self.assertEqual(process.call_count, 1)

        # C receives either the recipe alone or the one package generated by the
        # named command. No files from A's or B's profile are present alongside them.
        c_root, recipient = self.make_window(paired_root=bundle)
        c_root.geometry("620x460")
        c_folder = self.child.parent / "C clean profile"
        c_folder.mkdir()
        raw = c_folder / "bare recipe.json"
        raw.write_bytes(recipe)
        with patch("tkinter.filedialog.askopenfilename", return_value=str(raw)):
            recipient.open_button.invoke()
        self.assertEqual(recipient.scout_names, ())
        self.assertNotIn("河风", recipient.preview.get())
        self.assertIsNone(recipient.import_origin)
        self.assertNotIn("上游自述", visible_source_line(recipient))
        reexported_raw = self.child.with_name("reopened bare recipe" + SUFFIX)
        with patch("tkinter.filedialog.asksaveasfilename", return_value=str(reexported_raw)):
            recipient.share_button.invoke()
        with ZipFile(reexported_raw) as archive:
            self.assertNotIn(LINEAGE, archive.namelist())

        bundle_to_c = c_folder / ("named work" + SUFFIX)
        # Reopening B in a clean window with A unavailable retains the durable claim.
        unavailable = package.with_name("A original is unavailable.zip")
        package.rename(unavailable)
        try:
            cold_root, cold_b = self.make_window(paired_root=bundle)
            with patch("tkinter.filedialog.askopenfilename", return_value=str(remix)):
                cold_b.open_button.invoke()
            self.assertEqual(cold_b.import_origin.declared_upstream, source)
            self.assertIn(f"上游自述：{source[:12]}", visible_source_line(cold_b))
            with patch("tkinter.filedialog.asksaveasfilename", return_value=str(bundle_to_c)) as save_dialog:
                cold_b.share_button.invoke()
            self.assertEqual(save_dialog.call_args.kwargs["initialfile"],
                             remix.name[:-len(SUFFIX)] + "-副本" + SUFFIX)
            self.assertEqual(bundle_to_c.read_bytes(), remix.read_bytes())
        finally:
            unavailable.rename(package)
        self.assertEqual(set(c_folder.iterdir()), {raw, bundle_to_c})
        with patch("tkinter.filedialog.askopenfilename", return_value=str(bundle_to_c)):
            recipient.open_button.invoke()
        self.assertEqual(recipient.scout_names, ("河风", "砾光"))
        received = sha256(bundle_to_c.read_bytes()).hexdigest()
        self.assertNotEqual(source, received)
        with ZipFile(bundle_to_c) as archive:
            self.assertEqual(json.loads(archive.read(LINEAGE)), {"upstream_sha256": source})
        self.assertIn(f"本包指纹：{received[:12]} · 上游自述：{source[:12]}", visible_source_line(recipient))
        self.assertEqual(recipient.import_origin.fingerprint, received)
        self.assertEqual(recipient.import_origin.declared_upstream, source)
        self.assertIn("分站值守（每站各一人）", recipient.preview.get())
        self.assertIn("河风 / 砾光", recipient.preview.get())
        self.assertEqual(raw.read_bytes(), recipe)
        with patch("tkinter.filedialog.askopenfilename", return_value=str(raw)):
            recipient.open_button.invoke()
        self.assertIsNone(recipient.import_origin)
        self.assertNotIn("上游自述", visible_source_line(recipient))

        self.assertEqual({p: p.read_bytes() for p in originals}, originals)
        # Discard only the two imported temp files, not even an unrelated file placed beside them.
        extra = imported.with_name("user kept this.txt")
        extra.write_bytes(b"must not remove")
        self.addCleanup(shutil.rmtree, imported.parent.parent, True)
        reader.event_generate("<Destroy>")
        self.assertEqual(extra.read_bytes(), b"must not remove")
        self.assertFalse(imported.exists())

    def test_imported_work_only_compares_changed_play_effects_in_compact_window(self):
        from scout_names import write_pair
        from share_assembly import RECIPE, SUFFIX, pack
        from zipfile import ZipFile

        bundle, _ = self.make_paired_player()
        root, ui = self.make_window(paired_root=bundle)
        root.geometry("620x460")
        work = self.parent.with_name("friend-source.json")
        value = {**json.loads(self.original), "terrain": "canal_crossings",
                 "routes": "external", "fog": "shadow_fog"}
        write_pair(work, value, ("河风", "砾光"))
        package = self.parent.with_name(("朋友传来的双闸作品" * 6) + SUFFIX)
        pack(work, package)
        before = package.read_bytes()
        with patch("tkinter.filedialog.askopenfilename", return_value=str(package)):
            ui.open_button.invoke()
        self.assertNotIn("相对原作", ui.preview.get())
        self.assertFalse(ui.copy_changes_button.winfo_ismapped())
        root.clipboard_clear()
        root.clipboard_append("clipboard sentinel")

        def select(control, label):
            control.current(list(control["values"]).index(label))
            control.event_generate("<<ComboboxSelected>>")
            root.update()

        select(ui.routes, "grid_astar")
        self.assertIn("相对原作：寻路 GridSearch→原生 A*", ui.preview.get())
        self.assertTrue(ui.preview_label.winfo_ismapped())
        self.assertTrue(ui.copy_changes_button.winfo_ismapped())
        self.assertEqual(root.clipboard_get(), "clipboard sentinel")
        ui.copy_changes_button.invoke()
        copied = "草稿玩法改动（相对当前打开的作品，尚未保存）：寻路 GridSearch→原生 A*"
        self.assertEqual(root.clipboard_get(), copied)
        self.assertIn("没有保存或发送", ui.status.get())
        self.assertIsNone(ui.saved_preview)
        select(ui.routes, "external")
        self.assertNotIn("相对原作", ui.preview.get())
        self.assertFalse(ui.copy_changes_button.winfo_ismapped())
        ui.copy_changes_button.invoke()
        self.assertEqual(root.clipboard_get(), copied)
        self.assertEqual(ui.saved_preview[1]["routes"], "external")
        select(ui.relay_site, "分站值守")
        select(ui.fog, NO_FOG)
        self.assertIn("相对原作：中继 东侧单站→双站各一人；迷雾 遮挡→关闭", ui.preview.get())
        for widget in (ui.preview_label, ui.save_button, ui.share_button, ui.play_button):
            x = widget.winfo_rootx() - root.winfo_rootx()
            y = widget.winfo_rooty() - root.winfo_rooty()
            self.assertGreaterEqual(min(x, y), 0)
            self.assertLessEqual(x + widget.winfo_width(), root.winfo_width())
            self.assertLessEqual(y + widget.winfo_height(), root.winfo_height())
            self.assertLessEqual(widget.winfo_reqwidth(), widget.winfo_width())
            self.assertLessEqual(widget.winfo_reqheight(), widget.winfo_height())

        select(ui.terrain, "默认山脊")
        self.assertIn("地图 双闸水道→默认山脊；中继 东侧单站→无任务", ui.preview.get())
        select(ui.terrain, "双闸水道")
        select(ui.relay_site, "东侧中继站")
        select(ui.fog, "shadow_fog")
        self.assertNotIn("相对原作", ui.preview.get())
        select(ui.relay_site, "分站值守")
        select(ui.fog, NO_FOG)
        mine = self.parent.with_name("my-copy" + SUFFIX)
        with patch("tkinter.filedialog.asksaveasfilename", return_value=str(mine)):
            ui.save_button.invoke()
        with ZipFile(mine) as archive:
            self.assertEqual(json.loads(archive.read(RECIPE)),
                             {**value, "schema": 2, "fog": None, "relay_site": "split_relay"})
        self.assertEqual(package.read_bytes(), before)
        self.assertNotIn("相对原作", ui.preview.get())
        root.update()
        self.assertFalse(ui.copy_changes_button.winfo_ismapped())
        ui.copy_changes_button.invoke()
        self.assertEqual(root.clipboard_get(), copied)

        recipient_root, recipient = self.make_window(paired_root=bundle)
        with patch("tkinter.filedialog.askopenfilename", return_value=str(mine)):
            recipient.open_button.invoke()
        recipient_root.update()
        self.assertIsNotNone(recipient.import_origin.declared_upstream)
        self.assertNotIn("相对原作", recipient.preview.get())
        self.assertFalse(recipient.copy_changes_button.winfo_ismapped())

    def test_same_window_switches_save_format_only_after_valid_open_or_new(self):
        from share_assembly import SUFFIX, pack

        bundle, _ = self.make_paired_player()
        root, ui = self.make_window(paired_root=bundle)
        root.geometry("620x460")
        package = self.parent.with_name("valid work" + SUFFIX)
        pack(self.parent, package)
        bad_package = self.parent.with_name("bad work" + SUFFIX)
        bad_json = self.parent.with_name("bad.json")
        bad_package.write_bytes(b"not a package")
        bad_json.write_bytes(b"not JSON")

        def open_path(path):
            with patch("tkinter.filedialog.askopenfilename", return_value=str(path)):
                ui.open_button.invoke()

        def expect_save(label, extension):
            self.assertEqual(ui.save_button["text"], label)
            self.assertTrue(ui.save_button.instate(["!disabled"]))
            with patch("tkinter.filedialog.asksaveasfilename", return_value="") as dialog:
                ui.save_button.invoke()
            self.assertEqual(dialog.call_args.kwargs["defaultextension"], extension)

        with patch("composer_ui.subprocess.Popen") as play:
            open_path(package)
            old_origin = ui.import_origin
            old_preview = ui.saved_preview
            old_names = ui.scout_names
            original = package.read_bytes()
            expect_save("另存作品包…", SUFFIX)
            for bad in (bad_package, bad_json):
                open_path(bad)
                self.assertIs(ui.import_origin, old_origin)
                self.assertEqual(ui.active_package, package)
                self.assertIn("未打开", ui.status.get())
                self.assertEqual(ui.saved_preview, old_preview)
                self.assertEqual(ui.scout_names, old_names)
                self.assertTrue(ui.play_button.instate(["!disabled"]))
                self.assertTrue(ui.share_button.instate(["!disabled"]))
                self.assertEqual(package.read_bytes(), original)
                expect_save("另存作品包…", SUFFIX)
            open_path(self.parent)
            self.assertIsNone(ui.import_origin)
            self.assertIsNone(ui.active_package)
            expect_save("另存为新组合…", ".json")
            open_path(package)
            expect_save("另存作品包…", SUFFIX)
            ui.new_button.invoke()
            self.assertIsNone(ui.import_origin)
            self.assertIsNone(ui.active_package)
            expect_save("保存新组合…", ".json")
            play.assert_not_called()

    def test_wrong_work_or_mod_picker_preserves_draft_library_and_files(self):
        from share_assembly import pack

        library = self.parent.parent / "private-library"
        library.mkdir(mode=0o700)
        ordinary = self.parent.parent / "unknown.ZIP"
        ordinary.write_bytes(b"Do not try reading this as JSON or assume it is a data MOD")
        packaged = pack(self.parent, self.parent.parent / "friend.MIRA-ASSEMBLY.ZIP")
        before = {p: p.read_bytes() for p in (ordinary, packaged, self.parent)}
        _root, ui = self.make_window(godot=self.engine, mod_library=library)
        with patch("tkinter.filedialog.askopenfilename", return_value=str(self.parent)):
            ui.open_button.invoke()
        ui.fog.set(NO_FOG)
        ui.fog.event_generate("<<ComboboxSelected>>")
        saved_before = ui.saved_preview
        draft_before = ui._draft_selection()
        imports_before = dict(ui._imports)
        with (patch.object(ui, "_load") as load,
              patch.object(ui, "_open_package") as open_package,
              patch.object(ui, "_mod_adapter") as adapter,
              patch("composer_ui.subprocess.Popen") as play):
            with patch("tkinter.filedialog.askopenfilename", return_value=str(ordinary)):
                ui.open_button.invoke()
            self.assertIn("如果它是数据 MOD，请用「导入本地 MOD ZIP…」", ui.status.get())
            with patch("tkinter.filedialog.askopenfilename", return_value=str(packaged)):
                ui.import_mod_button.invoke()
            self.assertIn("请用「打开组合或作品包…」", ui.status.get())
            load.assert_not_called()
            open_package.assert_not_called()
            adapter.assert_not_called()
            play.assert_not_called()
        self.assertEqual(ui._draft_selection(), draft_before)
        self.assertEqual(ui.saved_preview, saved_before)
        self.assertEqual(ui._imports, imports_before)
        self.assertEqual(ui.parent_path, self.parent)
        self.assertEqual(ui.mod_library, library)
        self.assertEqual(list(library.iterdir()), [])
        self.assertEqual({p: p.read_bytes() for p in before}, before)

    def test_plain_data_mod_guides_to_mira_library_without_importing_or_playing_in_creator(self):
        from mods.import_package import import_package
        from tools import mod_creator

        home = self.parent.parent
        library = home / "preview-library"
        library.mkdir(mode=0o700)
        manifest = home / "plant.json"
        fixture = {
            "schema": 1, "id": "maker.farm", "version": 4, "provider": "content",
            "default_enabled": False, "plants": [{"name": "fern"}],
        }
        manifest.write_text(json.dumps(fixture), encoding="utf-8")
        payload, metadata = mod_creator.validate(manifest)
        package = home / "朋友发来的农作物.zip"
        package.write_bytes(mod_creator.archive(payload, metadata))
        original_zip = package.read_bytes()
        # This ZIP has valid JSON and structure but mismatches its original catalog's digest.
        manifest.write_text(json.dumps({**fixture, "plants": [{"name": "changed"}]}), encoding="utf-8")
        changed, _ = mod_creator.validate(manifest)
        mismatched = home / "mismatched.zip"
        mismatched.write_bytes(mod_creator.archive(changed, metadata))
        _root, ui = self.make_window(godot=self.engine, mod_library=library)
        before = ui._draft_selection()
        saved = ui.saved_preview

        with (patch("tkinter.filedialog.askopenfilename", side_effect=[str(mismatched), str(package)]),
              patch("tkinter.messagebox.askokcancel") as apply,
              patch("tkinter.messagebox.askyesno") as offer,
              patch("composer_ui.subprocess.Popen") as player):
            ui.import_mod_button.invoke()
            self.assertIn("摘要", ui.status.get())
            self.assertNotIn("数据校验通过", ui.status.get())
            self.assertEqual(list(library.iterdir()), [])
            ui.import_mod_button.invoke()
            status = ui.status.get()
            self.assertIn("数据校验通过，但没有 Assembly 组装选项", status)
            self.assertIn("MIRA「本地 MOD 库」", status)
            self.assertIn("按发布者说明在适用的游戏中使用", status)
            self.assertIn("未导入或加载", status)
            self.assertNotIn("损坏", status)
            self.assertNotIn(package.name, status)
            self.assertEqual(list(library.iterdir()), [])
            self.assertEqual(ui._draft_selection(), before)
            apply.assert_not_called()
            offer.assert_not_called()
            player.assert_not_called()

        # The user's explicit standard-library import is a different action from trying it in Creator.
        added = import_package(package, library)
        preset = home / "received-data-only-preset.json"
        preset.write_text(json.dumps({"schema": 1, "pins": {added["id"]: {
            "version": added["version"], "sha256": added["sha256"], "enabled": True,
        }}}), encoding="utf-8")
        untouched = {path: path.read_bytes() for path in (preset, *library.iterdir())}
        with (patch("tkinter.filedialog.askopenfilename", return_value=str(preset)),
              patch("tkinter.messagebox.askokcancel") as apply,
              patch("tkinter.messagebox.askyesno") as offer,
              patch("composer_ui.subprocess.Popen") as player):
            ui.preset_trial_button.invoke()
            status = ui.status.get()
            self.assertIn("数据校验通过，但没有 Assembly 组装选项", status)
            self.assertIn("MIRA「本地 MOD 库」", status)
            self.assertIn("未加载或启动", status)
            self.assertNotIn("另导出", status)
            self.assertNotIn(preset.name, status)
            self.assertEqual(ui._draft_selection(), before)
            self.assertEqual(ui.saved_preview, saved)
            apply.assert_not_called()
            offer.assert_not_called()
            player.assert_not_called()
        self.assertEqual(package.read_bytes(), original_zip)
        self.assertEqual({path: path.read_bytes() for path in untouched}, untouched)
        self.assertEqual(set(library.iterdir()), set(untouched) - {preset})
        self.assertEqual(self.parent.read_bytes(), self.original)
        self.assertFalse(self.child.exists())

    def test_damaged_archive_in_mod_picker_has_distinct_error_without_writes(self):
        library = self.parent.parent / "private-library"
        library.mkdir(mode=0o700)
        damaged = self.parent.parent / "malformed.zip"
        damaged.write_bytes(b"not ZIP data")
        _root, ui = self.make_window(godot=self.engine, mod_library=library)
        draft_before = ui._draft_selection()
        with patch("tkinter.filedialog.askopenfilename", return_value=str(damaged)):
            ui.import_mod_button.invoke()
        self.assertIn("ZIP 已损坏", ui.status.get())
        self.assertNotIn("打开组合或作品包", ui.status.get())
        self.assertEqual(ui._draft_selection(), draft_before)
        self.assertEqual(list(library.iterdir()), [])
        self.assertEqual(damaged.read_bytes(), b"not ZIP data")

    def test_recipient_can_explicitly_copy_exact_work_lineage_then_leave_package(self):
        from hashlib import sha256
        from share_assembly import SUFFIX, pack

        folder = self.parent.parent
        upstream = folder / ("original" + SUFFIX)
        remix = folder / ("received remix" + SUFFIX)
        pack(self.parent, upstream)
        source_hash = sha256(upstream.read_bytes()).hexdigest()
        pack(self.parent, remix, direct_upstream=source_hash)
        remix_bytes = remix.read_bytes()
        remix_hash = sha256(remix_bytes).hexdigest()
        self.assertNotEqual(remix_hash, source_hash)
        bundle, _ = self.make_paired_player()
        root, recipient = self.make_window(paired_root=bundle)
        root.geometry("680x640")
        copy = recipient.copy_lineage_button
        root.update()
        self.assertFalse(copy.winfo_ismapped())
        root.clipboard_clear()
        root.clipboard_append("do not copy automatically")
        with patch("composer_ui.subprocess.Popen") as launch:
            with patch("tkinter.filedialog.askopenfilename", return_value=str(upstream)):
                recipient.open_button.invoke()
            root.update()
            self.assertEqual(root.clipboard_get(), "do not copy automatically")
            self.assertTrue(copy.winfo_ismapped())
            copy.invoke()
            self.assertEqual(root.clipboard_get(), f"work_sha256={source_hash}")

            # An offline recipient needs only B's package to copy its declared A reference.
            upstream.unlink()
            with patch("tkinter.filedialog.askopenfilename", return_value=str(remix)):
                recipient.open_button.invoke()
            root.update()
            self.assertTrue(copy.winfo_ismapped())
            copy.invoke()
            expected = f"work_sha256={remix_hash}\ndeclared_parent_sha256={source_hash}"
            self.assertEqual(root.clipboard_get(), expected)
            self.assertIn("不是签名", recipient.status.get())
            self.assertEqual(remix.read_bytes(), remix_bytes)
            with patch("tkinter.filedialog.askopenfilename", return_value=str(self.parent)):
                recipient.open_button.invoke()
            root.update()
            self.assertFalse(copy.winfo_ismapped())
            copy.invoke()
            self.assertEqual(root.clipboard_get(), expected)
            self.assertEqual(self.parent.read_bytes(), self.original)
            launch.assert_not_called()

    @unittest.skipUnless(os.name == "nt", "requires Windows Explorer action")
    def test_can_reveal_the_last_explicit_share_without_opening_its_archive(self):
        from share_assembly import SUFFIX

        _, ui = self.make_window()
        root = ui.winfo_toplevel()
        with patch("tkinter.filedialog.askopenfilename", return_value=str(self.parent)):
            ui.open_button.invoke()
        destination = self.parent.with_name("shared" + SUFFIX)
        with patch("tkinter.filedialog.asksaveasfilename", return_value=str(destination)), \
             patch("os.startfile") as launch:
            ui.share_button.invoke()
            launch.assert_not_called()
            self.assertTrue(destination.is_file())
            self.assertIn("Ctrl+Shift+E", ui.status.get())
            self.assertTrue(root.bind("<Control-Shift-KeyPress-E>"))
            saved = ui.saved_preview
            self.assertEqual(ui._reveal_shared_folder(), "break")
            launch.assert_called_once_with(str(destination.parent), "open")
            self.assertIs(ui.saved_preview, saved)
            destination.unlink()
            self.assertEqual(ui._reveal_shared_folder(), "break")
            self.assertIn("未打开文件夹", ui.status.get())
            launch.assert_called_once()

    @unittest.skipUnless(os.name == "nt", "requires Windows Explorer action")
    def test_can_find_just_saved_remix_without_making_another_package(self):
        from share_assembly import SUFFIX, pack

        source = pack(self.parent, self.parent.with_name("friend" + SUFFIX))
        remix = self.parent.with_name("my remix" + SUFFIX)
        original = source.read_bytes()
        root, ui = self.make_window()
        with patch("tkinter.filedialog.askopenfilename", return_value=str(source)):
            ui.open_button.invoke()
        root.update()
        self.assertFalse(ui.reveal_work_output_button.winfo_ismapped())
        choice = NO_FOG if ui.fog.get() != NO_FOG else "simple_fog"
        ui.fog.set(choice)
        ui.fog.event_generate("<<ComboboxSelected>>")
        with patch("os.startfile") as launch, patch("composer_ui.subprocess.Popen") as player:
            with patch("tkinter.filedialog.asksaveasfilename", return_value=str(remix)):
                ui.save_button.invoke()
            launch.assert_not_called()
            player.assert_not_called()
            root.update()
            self.assertTrue(ui.reveal_work_output_button.winfo_ismapped())
            self.assertIn("只需分享这一个文件", ui.status.get())
            saved = remix.read_bytes()
            self.assertEqual(ui._shared_result[0], remix)
            ui.reveal_work_output_button.invoke()
            launch.assert_called_once_with(str(remix.parent), "open")
            for rejected in ("", str(source)):
                with patch("tkinter.filedialog.asksaveasfilename", return_value=rejected):
                    ui.save_button.invoke()
                self.assertEqual(ui._shared_result[0], remix)
            self.assertEqual(source.read_bytes(), original)
            self.assertEqual(remix.read_bytes(), saved)
            self.assertEqual(set(remix.parent.glob("*" + SUFFIX)), {source, remix})
            replacement = remix.with_name("changed.tmp")
            replacement.write_bytes(b"not the output that was saved")
            os.replace(replacement, remix)
            ui.reveal_work_output_button.invoke()
            launch.assert_called_once()
            self.assertIn("未打开文件夹", ui.status.get())
            ui.new_button.invoke()
            root.update()
            self.assertFalse(ui.reveal_work_output_button.winfo_ismapped())
            self.assertIsNone(ui._shared_result)

    def test_bad_package_preserves_old_local_play_and_share_targets(self):
        bundle, _ = self.make_paired_player()
        _root, ui = self.make_window(paired_root=bundle)
        with patch("tkinter.filedialog.askopenfilename", return_value=str(self.parent)):
            ui.open_button.invoke()
        self.assertTrue(ui.share_button.instate(["!disabled"]))
        self.assertTrue(ui.play_button.instate(["!disabled"]))
        prior_preview = ui.saved_preview
        prior_bytes = self.parent.read_bytes()
        bad = self.child.with_name("bad.mira-assembly.zip")
        bad.write_bytes(b"not a work package")
        with patch("tkinter.filedialog.askopenfilename", return_value=str(bad)):
            ui.open_button.invoke()
        self.assertIn("未打开作品包", ui.status.get())
        self.assertEqual(ui.parent_path, self.parent)
        self.assertEqual(ui.saved_preview, prior_preview)
        self.assertEqual(self.parent.read_bytes(), prior_bytes)
        self.assertTrue(ui.share_button.instate(["!disabled"]))
        self.assertTrue(ui.play_button.instate(["!disabled"]))

    def test_play_requires_opt_in_save_and_its_own_click(self):
        _, ui = self.make_window(godot=self.engine)
        self.assertTrue(ui.play_button.instate(["disabled"]))
        with patch("composer_ui.subprocess.Popen") as process:
            with patch("tkinter.filedialog.asksaveasfilename", return_value=str(self.child)):
                ui.save_button.invoke()
            process.assert_not_called()
            self.assertTrue(ui.play_button.instate(["!disabled"]))
            ui.play_button.invoke()
            self.assertFalse(process.call_args.kwargs["shell"])
            self.assertEqual(process.call_args.args[0][-2:], ["--composition", str(self.child)])
            process.return_value.poll.return_value = None
            ui.play_button.invoke()
            process.assert_called_once()
            previous = ui.routes.get()
            ui.routes.current(next(i for i, value in enumerate(ui.routes["values"]) if value != previous))
            ui.routes.event_generate("<<ComboboxSelected>>")
            self.assertTrue(ui.play_button.instate(["disabled"]))
            process.assert_called_once()
