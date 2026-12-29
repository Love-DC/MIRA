import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from desktop.mod_import_ui import LIBRARY_NAME, choose_and_import, show_library
from mods.import_package import import_package
from mods.library_profiles import plan_library, review_library_preset
from mods.preset_handoff import import_received_handoff, inspect_received_handoff
from tools.mod_creator import archive, validate


class ModImportUITests(unittest.TestCase):
    def test_over_limit_preset_explains_why_collecting_packages_wont_help(self):
        from desktop.mod_import_ui import show_preset_preview

        parent = Path(self.enterContext(TemporaryDirectory()))
        preset = parent / "preset.json"
        pins = {f"studio.mod{i}": {"version": 1, "sha256": f"{i:064x}", "enabled": True}
                for i in range(33)}
        preset.write_text(json.dumps({"schema": 1, "pins": pins}))
        with patch("tkinter.messagebox.showerror") as error:
            show_preset_preview(None, parent, preset)
        error.assert_called_once()
        self.assertIn("32", error.call_args.args[1])
        self.assertIn("停用项", error.call_args.args[1])
        self.assertFalse((parent / LIBRARY_NAME).exists())

    @unittest.skipUnless(os.environ.get("MIRA_TEST_TK") == "1", "requires native Tk test display")
    def test_library_imports_consecutive_zips_into_fresh_window_and_preserves_live_marks(self):
        import tkinter as tk

        parent = Path(self.enterContext(TemporaryDirectory()))
        packages = []
        for name in ("studio.middle", "studio.alpha", "studio.aardvark"):
            manifest = parent / f"{name}.json"
            manifest.write_text(json.dumps({
                "schema": 1, "id": name, "version": 1, "default_enabled": False, "provider": "content",
            }), encoding="utf-8")
            payload, entry = validate(manifest)
            package = parent / f"{name}.zip"
            package.write_bytes(archive(payload, entry))
            packages.append((package, entry["sha256"]))
        root = tk.Tk()
        self.addCleanup(root.destroy)
        show_library(root, parent)
        root.update()
        window = next(child for child in root.winfo_children() if isinstance(child, tk.Toplevel))
        body = window.nametowidget("library")
        listing = body.nametowidget("records")
        button = body.nametowidget("import_single_zip")

        def click_import():
            x, y = button.winfo_width() // 2, button.winfo_height() // 2
            for event in ("<Enter>", "<ButtonPress-1>", "<ButtonRelease-1>"):
                button.event_generate(event, x=x, y=y)
                root.update()

        self.assertEqual(listing.size(), 0)
        with (patch.object(root, "report_callback_exception") as callback_error,
              patch("tkinter.filedialog.askopenfilename", side_effect=[str(path) for path, _ in packages]),
              patch("tkinter.messagebox.showinfo") as receipt):
            click_import()
            self.assertEqual(listing.size(), 1)
            self.assertEqual(listing.curselection(), ())
            click_import()
            callback_error.assert_not_called()
            self.assertEqual(listing.size(), 2)
            self.assertEqual(listing.curselection(), ())

            listing.selection_set(0, 1)
            listing.activate(0)
            listing.selection_anchor(1)
            click_import()
            callback_error.assert_not_called()
            self.assertEqual(receipt.call_count, 3)
        self.assertEqual(listing.curselection(), (1, 2))
        self.assertEqual(listing.index("active"), 1)
        self.assertEqual(listing.index("anchor"), 2)
        self.assertEqual(tuple(row.split(" · ")[0] for row in listing.get(0, "end")),
                         tuple(digest[:12] for _, digest in reversed(packages)))

    @unittest.skipUnless(os.environ.get("MIRA_TEST_TK") == "1", "requires native Tk test display")
    def test_library_saves_item_and_building_author_templates_from_empty_library(self):
        import tkinter as tk

        from tools.mod_creator import template_payload

        parent = Path(self.enterContext(TemporaryDirectory()))
        vault = parent / LIBRARY_NAME
        root = tk.Tk()
        self.addCleanup(root.destroy)
        show_library(root, parent)
        window = next(child for child in root.winfo_children() if isinstance(child, tk.Toplevel))
        window.geometry("430x400")
        root.update()
        button = window.nametowidget("library.new_mod_template")
        x, y = button.winfo_width() // 2, button.winfo_height() // 2
        self.assertIs(window.winfo_containing(button.winfo_rootx() + x, button.winfo_rooty() + y), button)
        self.assertFalse(vault.exists())

        def template(kind, mod_id):
            button.invoke()
            root.update()
            modal = next(child for child in window.winfo_children() if isinstance(child, tk.Toplevel))
            panel = modal.nametowidget("mod_template")
            panel.nametowidget("kind").current(kind)
            panel.nametowidget("mod_id").insert(0, mod_id)
            return panel

        item, building = parent / "items.json", parent / "buildings.json"
        for index, (file, key) in enumerate(((item, "items"), (building, "buildings"))):
            mod_id = "studio." + key
            panel = template(index, mod_id)
            with patch("tkinter.filedialog.asksaveasfilename", return_value=str(file)):
                panel.nametowidget("save_template").invoke()
            self.assertEqual(file.read_bytes(), template_payload(mod_id, key))
            self.assertEqual(json.loads(file.read_bytes())[key], [])
            self.assertFalse(json.loads(file.read_bytes())["default_enabled"])

        panel = template(0, "studio.another")
        with patch("tkinter.filedialog.asksaveasfilename", side_effect=[str(item), ""]):
            save = panel.nametowidget("save_template")
            save.invoke()
            self.assertIn("未覆盖", panel.nametowidget("problem").cget("text"))
            self.assertEqual(item.read_bytes(), template_payload("studio.items", "items"))
            save.invoke()
        panel.nametowidget("cancel_template").invoke()
        self.assertEqual(set(parent.iterdir()), {item, building})
        self.assertFalse(vault.exists())

    @unittest.skipUnless(os.environ.get("MIRA_TEST_TK") == "1", "requires native Tk test display")
    def test_library_inspects_one_zip_before_import_without_creating_any_vault(self):
        import tkinter as tk

        parent = Path(self.enterContext(TemporaryDirectory()))
        source = parent / "author-private-name.json"
        source.write_text(json.dumps({
            "schema": 1, "id": "studio.loom", "version": 2, "default_enabled": False,
            "provider": "content", "requires": {"studio.flax": 1},
            "plants": [{"private_leaf": "never print nested content"}],
        }), encoding="utf-8")
        payload, descriptor = validate(source)
        valid = parent / "朋友发来的工作坊.zip"
        invalid = parent / "坏包.zip"
        valid.write_bytes(archive(payload, descriptor))
        invalid.write_bytes(b"not a ZIP")
        original = {p.name: p.read_bytes() for p in parent.iterdir()}
        root = tk.Tk()
        self.addCleanup(root.destroy)
        show_library(root, parent)
        root.update()
        window = next(w for w in root.winfo_children() if isinstance(w, tk.Toplevel))
        button = window.nametowidget("library.inspect_single_zip")
        self.assertTrue(button.winfo_viewable())
        self.assertFalse((parent / LIBRARY_NAME).exists())

        with (patch("tkinter.filedialog.askopenfilename", side_effect=["", str(invalid), str(valid)]),
              patch("tkinter.messagebox.showerror") as error):
            button.invoke()
            error.assert_not_called()
            self.assertFalse(any(isinstance(w, tk.Toplevel) for w in window.winfo_children()))
            button.invoke()
            error.assert_called_once()
            self.assertFalse(any(isinstance(w, tk.Toplevel) for w in window.winfo_children()))
            button.invoke()

        root.update()
        preview = next(w for w in window.winfo_children() if isinstance(w, tk.Toplevel))
        panel = preview.nametowidget("zip_preview")
        visible = panel.nametowidget("result").get("1.0", "end")
        self.assertIn("studio.loom · 版本 2", visible)
        self.assertIn(descriptor["sha256"], visible)
        self.assertIn("声明依赖：studio.flax 版本 1", visible)
        self.assertNotIn(str(parent), visible)
        self.assertNotIn(valid.name, visible)
        self.assertNotIn("never print", visible)
        self.assertIn("未导入或启用", panel.nametowidget("heading").cget("text"))
        self.assertEqual(window.nametowidget("library.records").size(), 0)
        self.assertFalse((parent / LIBRARY_NAME).exists())
        self.assertEqual({p.name: p.read_bytes() for p in parent.iterdir()}, original)

    @unittest.skipUnless(os.environ.get("MIRA_TEST_TK") == "1", "requires native Tk test display")
    def test_library_stages_selected_mod_manifest_by_original_id(self):
        import tkinter as tk

        parent = Path(self.enterContext(TemporaryDirectory()))
        lib = parent / LIBRARY_NAME
        lib.mkdir(mode=0o700)
        mod_id = "studio.dune_reed"
        originals = {}
        for version in (1, 2):
            source = parent / f"original-{version}.json"
            source.write_text(json.dumps({"schema": 1, "id": mod_id, "version": version,
                                          "default_enabled": False, "provider": "content",
                                          "plants": [{"name": "Dune Reed"}]}), encoding="utf-8")
            payload, spec = validate(source)
            package = parent / f"mod-{version}.zip"
            package.write_bytes(archive(payload, spec))
            import_package(package, lib)
            originals[version] = (payload, lib / (spec["sha256"] + ".json"))
        root = tk.Tk()
        self.addCleanup(root.destroy)
        show_library(root, parent)
        root.update()
        window = next(child for child in root.winfo_children() if isinstance(child, tk.Toplevel))
        body = window.nametowidget("library")
        listing = body.nametowidget("records")
        export = body.nametowidget("stage_manifest")

        def select(first, last=None):
            listing.selection_clear(0, "end")
            listing.selection_set(first, last)
            listing.event_generate("<<ListboxSelect>>")
            root.update()

        self.assertTrue(export.instate(["disabled"]))
        select(0, 1)
        self.assertTrue(export.instate(["disabled"]))
        select(1)  # same ID, distinct version; exact selected record wins.
        self.assertTrue(export.winfo_viewable())
        self.assertFalse(export.instate(["disabled"]))

        window.geometry("430x400")
        window.lift()
        root.update()
        receive = body.nametowidget("review_handoff_zip")
        self.assertEqual(window.winfo_width(), 430)
        self.assertEqual(receive.winfo_y(), export.winfo_y())
        self.assertLess(receive.winfo_x() + receive.winfo_width(), export.winfo_x())

        def click(button):
            x, y = button.winfo_width() // 2, button.winfo_height() // 2
            self.assertGreaterEqual(button.winfo_width(), button.winfo_reqwidth())
            self.assertGreaterEqual(button.winfo_rootx(), window.winfo_rootx())
            self.assertLessEqual(button.winfo_rootx() + button.winfo_width(),
                                 window.winfo_rootx() + window.winfo_width())
            self.assertLessEqual(button.winfo_rooty() + button.winfo_height(),
                                 window.winfo_rooty() + window.winfo_height())
            self.assertIs(window.winfo_containing(button.winfo_rootx() + x, button.winfo_rooty() + y), button)
            for event in ("<Enter>", "<ButtonPress-1>", "<ButtonRelease-1>"):
                button.event_generate(event, x=x, y=y)
                root.update()

        with patch("tkinter.filedialog.askopenfilename", return_value="") as choose_zip:
            click(receive)
            choose_zip.assert_called_once()
            self.assertEqual(list(parent.glob("mira-mod-export-*")), [])

        with patch("tkinter.messagebox.showinfo") as info, patch("tkinter.messagebox.showerror") as error:
            click(export)
            info.assert_called_once()
            self.assertIn(mod_id + ".json", info.call_args.args[1])
            self.assertIn("未安装或启用", info.call_args.args[1])
            copies = list(parent.glob("mira-mod-export-*/*.json"))
            self.assertEqual(len(copies), 1)
            self.assertEqual(copies[0].name, mod_id + ".json")
            expected, local = originals[2]
            self.assertEqual(copies[0].read_bytes(), expected)
            self.assertEqual(local.read_bytes(), expected)
            local.write_bytes(expected + b" ")
            export.invoke()
            error.assert_called_once()
            self.assertEqual(list(parent.glob("mira-mod-export-*/*.json")), copies)
            self.assertEqual(copies[0].read_bytes(), expected)

    @unittest.skipUnless(os.name == "nt" and os.environ.get("MIRA_TEST_TK") == "1",
                         "requires native Windows Tk test display")
    def test_library_opens_only_the_latest_unchanged_staged_manifest_folder(self):
        import tkinter as tk

        parent = Path(self.enterContext(TemporaryDirectory()))
        library = parent / LIBRARY_NAME
        library.mkdir(mode=0o700)
        source = parent / "source.json"
        source.write_text('{"schema":1,"id":"maker.test","version":1,"default_enabled":false,"provider":"content"}',
                          encoding="utf-8")
        raw, descriptor = validate(source)
        original = parent / "original.zip"
        original.write_bytes(archive(raw, descriptor))
        import_package(original, library)
        root = tk.Tk()
        self.addCleanup(root.destroy)
        show_library(root, parent)
        root.update()
        window = next(child for child in root.winfo_children() if isinstance(child, tk.Toplevel))
        body = window.nametowidget("library")
        listing = body.nametowidget("records")
        save = body.nametowidget("stage_manifest")
        reveal = body.nametowidget("open_staged_manifest_folder")
        self.assertFalse(reveal.winfo_viewable())
        listing.selection_set(0)
        listing.event_generate("<<ListboxSelect>>")
        root.update()
        with patch("tkinter.messagebox.showinfo"), patch("tkinter.messagebox.showerror") as error, \
             patch("desktop.mod_import_ui.os.startfile") as explorer:
            save.invoke()
            root.update()
            explorer.assert_not_called()
            staged, = parent.glob("mira-mod-export-*/maker.test.json")
            self.assertTrue(reveal.winfo_viewable())
            x, y = reveal.winfo_width() // 2, reveal.winfo_height() // 2
            self.assertIs(window.winfo_containing(reveal.winfo_rootx() + x, reveal.winfo_rooty() + y), reveal)
            for event in ("<Enter>", "<ButtonPress-1>", "<ButtonRelease-1>"):
                reveal.event_generate(event, x=x, y=y)
                root.update()
            explorer.assert_called_once_with(str(staged.parent), "open")
            self.assertEqual(staged.read_bytes(), raw)
            record = library / (descriptor["sha256"] + ".json")
            record.write_bytes(raw + b" ")
            explorer.reset_mock()
            reveal.invoke()
            root.update()
            explorer.assert_not_called()
            self.assertFalse(reveal.winfo_viewable())
            error.assert_called_once()
            save.invoke()
            root.update()
            explorer.assert_not_called()
            self.assertFalse(reveal.winfo_viewable())
            self.assertEqual(list(parent.glob("mira-mod-export-*/maker.test.json")), [staged])

    @unittest.skipUnless(os.environ.get("MIRA_TEST_TK") == "1", "requires native Tk test display")
    def test_library_single_zip_import_reveals_exact_row_without_replacing_selection_or_keyboard_anchor(self):
        import tkinter as tk

        parent = Path(self.enterContext(TemporaryDirectory()))
        library = parent / LIBRARY_NAME
        library.mkdir(mode=0o700)

        def make(name, factor):
            source = parent / "source.json"
            source.write_text(json.dumps({"schema": 1, "id": name, "version": 1, "default_enabled": False,
                                          "provider": "content", "work_time_factor": factor}), encoding="utf-8")
            raw, descriptor = validate(source)
            output = parent / "selection.zip"
            output.write_bytes(archive(raw, descriptor))
            return output, descriptor["sha256"]

        for index in range(24):
            existing, _ = make(f"maker.mod{index:02d}", 1)
            import_package(existing, library)
        original, original_digest = make("studio.finale", 1)
        import_package(original, library)
        candidate, candidate_digest = make("studio.finale", 2)
        self.assertNotEqual(original_digest, candidate_digest)
        offered = parent / "offered.zip"
        candidate.rename(offered)

        root = tk.Tk()
        self.addCleanup(root.destroy)
        show_library(root, parent)
        root.update()
        window = next(child for child in root.winfo_children() if isinstance(child, tk.Toplevel))
        body = window.nametowidget("library")
        listing = body.nametowidget("records")
        add = body.nametowidget("import_single_zip")
        listing.selection_set(1)
        listing.selection_set(3)
        listing.activate(3)
        listing.selection_anchor(1)
        listing.event_generate("<<ListboxSelect>>")
        root.update()
        prior = tuple(listing.get(index) for index in listing.curselection())
        active = listing.get(listing.index("active"))
        anchor = listing.get(listing.index("anchor"))
        self.assertIsNone(listing.bbox(listing.size() - 1))

        def click():
            for event in ("<Enter>", "<ButtonPress-1>", "<ButtonRelease-1>"):
                add.event_generate(event, x=8, y=8)
                root.update()

        with patch("tkinter.filedialog.askopenfilename", return_value=str(offered)), \
             patch("tkinter.messagebox.showinfo") as receipt:
            click()
            receipt.assert_called_once()
        matched = next(index for index, row in enumerate(listing.get(0, "end"))
                       if row.startswith(candidate_digest[:12]))
        self.assertIsNotNone(listing.bbox(matched))
        self.assertNotIn(matched, listing.curselection())
        self.assertEqual(tuple(listing.get(index) for index in listing.curselection()), prior)
        self.assertEqual(listing.get(listing.index("active")), active)
        self.assertEqual(listing.get(listing.index("anchor")), anchor)
        self.assertEqual(listing.size(), 26)

        listing.yview_moveto(0)
        root.update()
        viewport = listing.yview()
        with patch("tkinter.filedialog.askopenfilename", return_value=""):
            click()
        bad = parent / "not-a-mod.zip"
        bad.write_bytes(b"invalid package")
        with patch("tkinter.filedialog.askopenfilename", return_value=str(bad)), \
             patch("tkinter.messagebox.showerror") as warning:
            click()
            warning.assert_called_once()
        self.assertEqual(listing.yview(), viewport)
        self.assertEqual(tuple(listing.get(index) for index in listing.curselection()), prior)

    def test_dialog_selection_reaches_real_import(self):
        with TemporaryDirectory() as tmp:
            parent = Path(tmp)
            source = parent / "source.json"
            source.write_text('{"schema":1,"id":"maker.test","version":1,"default_enabled":false,"provider":"content"}')
            package = parent / "source.zip"
            payload, entry = validate(source)
            package.write_bytes(archive(payload, entry))
            with patch("tkinter.filedialog.askopenfilename", return_value=str(package)), \
                 patch("tkinter.messagebox.showinfo") as info:
                choose_and_import(None, parent)
            self.assertIn("未启用", info.call_args.args[1])
            self.assertEqual((parent / "frontier-hub-mod-preview" / (entry["sha256"] + ".json")).read_bytes(), payload)

    def test_cancel_creates_nothing(self):
        with TemporaryDirectory() as tmp:
            with patch("tkinter.filedialog.askopenfilename", return_value=""):
                choose_and_import(None, Path(tmp))
            self.assertEqual(list(Path(tmp).iterdir()), [])

    @unittest.skipUnless(os.name == "posix", "test POSIX privacy permissions")
    def test_nonprivate_parent_rejected(self):
        with TemporaryDirectory() as tmp:
            parent = Path(tmp)
            parent.chmod(0o755)
            with patch("tkinter.filedialog.askopenfilename", return_value="source.zip"), \
                 patch("tkinter.messagebox.showerror") as error:
                choose_and_import(None, parent)
            error.assert_called_once()
            self.assertEqual(list(parent.iterdir()), [])

    @unittest.skipUnless(os.environ.get("MIRA_TEST_TK") == "1", "requires native Tk test display")
    def test_library_copies_the_exact_selected_manifest_digest(self):
        import json
        import tkinter as tk

        def click(control, x, y):
            control.update()
            self.assertTrue(control.winfo_ismapped())
            control.event_generate("<Enter>", x=x, y=y)
            control.event_generate("<ButtonPress-1>", x=x, y=y)
            control.update()
            control.event_generate("<ButtonRelease-1>", x=x, y=y)
            control.update()

        parent = Path(self.enterContext(TemporaryDirectory()))
        library = parent / LIBRARY_NAME
        library.mkdir(mode=0o700)
        expected = []
        for factor in (1, 2):
            source = parent / f"manifest-{factor}.json"
            source.write_text(json.dumps({"schema": 1, "id": "maker.same", "version": 1,
                                          "default_enabled": False, "provider": "content",
                                          "work_time_factor": factor}), encoding="utf-8")
            payload, descriptor = validate(source)
            package = parent / f"manifest-{factor}.zip"
            package.write_bytes(archive(payload, descriptor))
            self.assertEqual(import_package(package, library), descriptor)
            expected.append(descriptor["sha256"])
        expected.sort()
        self.assertNotEqual(expected[0][:12], expected[1][:12])
        before = {path.name: path.read_bytes() for path in library.iterdir()}

        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.clipboard_clear()
        root.clipboard_append("not copied")
        show_library(root, parent)
        root.update()
        window = next(child for child in root.winfo_children() if isinstance(child, tk.Toplevel))
        body = window.nametowidget("library")
        listing = body.nametowidget("records")
        copy = body.nametowidget("actions.copy_digest")
        detail = body.nametowidget("digest")
        self.assertEqual(listing.size(), 2)
        self.assertTrue(copy.instate(["disabled"]))
        self.assertEqual(root.clipboard_get(), "not copied")

        for index, digest in enumerate(expected):
            self.assertIn(f"{digest[:12]} · maker.same · 版本 1", listing.get(index))
            x, y, _, height = listing.bbox(index)
            click(listing, x + 2, y + height // 2)
            self.assertEqual(listing.curselection(), (index,))
            self.assertIn(digest, detail.cget("text"))
            self.assertFalse(copy.instate(["disabled"]))
            click(copy, 8, 8)
            self.assertEqual(root.clipboard_get(), digest)

        self.assertEqual({path.name: path.read_bytes() for path in library.iterdir()}, before)

    @unittest.skipUnless(os.environ.get("MIRA_TEST_TK") == "1", "requires native Tk test display")
    def test_library_exports_a_reopenable_preset_without_enabling_mods(self):
        import json
        import tkinter as tk

        def click(widget, index=None, state=0):
            widget.update()
            self.assertTrue(widget.winfo_ismapped())
            if index is None:
                x, y = 8, 8
            else:
                left, top, _, height = widget.bbox(index)
                x, y = left + 2, top + height // 2
            for event in ("<Enter>", "<ButtonPress-1>", "<ButtonRelease-1>"):
                widget.event_generate(event, x=x, y=y, state=state)
                widget.update()

        parent = Path(self.enterContext(TemporaryDirectory()))
        lib = parent / LIBRARY_NAME
        lib.mkdir(mode=0o700)
        digests = {}
        for name, version, deps in [
            ("maker.a_loom", 1, {"maker.z_flax": 1}),
            ("maker.z_flax", 1, {}),
            ("maker.z_flax", 2, {}),
        ]:
            source = parent / "source.json"
            source.write_text(json.dumps({"schema": 1, "id": name, "version": version,
                                          "default_enabled": False, "provider": "content",
                                          "requires": deps}), encoding="utf-8")
            payload, descriptor = validate(source)
            package = parent / "source.zip"
            package.write_bytes(archive(payload, descriptor))
            import_package(package, lib)
            digests[name, version] = descriptor["sha256"]

        before = {path.name: path.read_bytes() for path in lib.iterdir()}
        root = tk.Tk()
        self.addCleanup(root.destroy)
        show_library(root, parent)
        root.update()
        window = next(child for child in root.winfo_children() if isinstance(child, tk.Toplevel))
        body = window.nametowidget("library")
        listing = body.nametowidget("records")
        export = body.nametowidget("actions.export_preset")
        check = body.nametowidget("actions.check_preset")
        status = body.nametowidget("status")
        destination = parent / "my-preset.json"
        self.assertTrue(export.instate(["disabled"]))
        self.assertTrue(check.instate(["disabled"]))
        with patch("tkinter.filedialog.asksaveasfilename", return_value=str(destination)) as picker:
            click(listing, 0)
            click(check)
            self.assertIn("maker.z_flax 的版本 1", status.cget("text"))
            self.assertFalse(destination.exists())
            picker.assert_not_called()
            click(export)
            self.assertIn("maker.z_flax", status.cget("text"))
            picker.assert_not_called()

            click(listing, 2, state=0x4)
            self.assertEqual(listing.curselection(), (0, 2))
            click(check)
            self.assertIn("maker.a_loom 需要依赖 maker.z_flax 的版本 1", status.cget("text"))
            self.assertIn("当前选的是版本 2", status.cget("text"))
            self.assertIn("请手动改选", status.cget("text"))
            click(export)
            self.assertIn("当前选的是版本 2", status.cget("text"))
            self.assertEqual(listing.curselection(), (0, 2))
            self.assertFalse(destination.exists())
            picker.assert_not_called()

            click(listing, 2, state=0x4)
            click(listing, 1, state=0x4)
            click(listing, 2, state=0x4)
            self.assertEqual(listing.curselection(), (0, 1, 2))
            click(check)
            self.assertIn("只能选择一个", status.cget("text"))
            picker.assert_not_called()
            click(export)
            self.assertIn("只能选择一个", status.cget("text"))
            picker.assert_not_called()

            click(listing, 2, state=0x4)
            self.assertEqual(listing.curselection(), (0, 1))
            click(check)
            self.assertIn("已核对 2 项", status.cget("text"))
            self.assertIn("不代表游戏一定支持", status.cget("text"))
            self.assertIn("未启用", status.cget("text"))
            self.assertFalse(destination.exists())
            picker.assert_not_called()
            self.assertEqual({path.name: path.read_bytes() for path in lib.iterdir()}, before)
            click(export)
            picker.assert_called_once()
            self.assertIn("未启用", status.cget("text"))
            result = plan_library(lib, destination)
            self.assertEqual(
                [(row["id"], row["sha256"]) for row in result["ordered"]],
                [(name, digests[name, 1]) for name in ("maker.z_flax", "maker.a_loom")],
            )
            previous = destination.read_bytes()
            reopen = body.nametowidget("preview_exported_preset")
            click(reopen)
            preview = next(child for child in window.winfo_children() if isinstance(child, tk.Toplevel))
            self.assertTrue(preview.nametowidget("preset_preview.actions.handoff").winfo_ismapped())
            self.assertEqual(destination.read_bytes(), previous)
            preview.destroy()
            destination.write_bytes(previous + b"\n")
            with patch("tkinter.messagebox.showerror") as changed:
                click(reopen)
                changed.assert_called_once()
                self.assertFalse(reopen.winfo_ismapped())
            destination.write_bytes(previous)
            click(export)
            self.assertIn("未覆盖", status.cget("text"))
            self.assertEqual(destination.read_bytes(), previous)
            picker.return_value = str(lib / "not-inside.json")
            click(export)
            self.assertFalse((lib / "not-inside.json").exists())
        self.assertEqual({path.name: path.read_bytes() for path in lib.iterdir()}, before)

    @unittest.skipUnless(os.environ.get("MIRA_TEST_TK") == "1", "requires native Tk test display")
    def test_library_reedits_received_flags_in_new_preset_without_loading_mods(self):
        import tkinter as tk

        from desktop.mod_import_ui import show_preset_preview

        parent = Path(self.enterContext(TemporaryDirectory()))
        library = parent / LIBRARY_NAME
        library.mkdir(mode=0o700)
        pins = {}
        for name, version, enabled in (("maker.loom", 2, True), ("maker.flax", 4, False)):
            manifest = parent / "source.json"
            manifest.write_text(json.dumps({
                "schema": 1, "id": name, "version": version,
                "default_enabled": False, "provider": "content",
            }), encoding="utf-8")
            payload, entry = validate(manifest)
            package = parent / "source.zip"
            package.write_bytes(archive(payload, entry))
            import_package(package, library)
            pins[name] = {"version": version, "sha256": entry["sha256"], "enabled": enabled}
        source, target = parent / "原预设.json", parent / "只改启停.json"
        selection = {"schema": 1, "pins": pins}
        source.write_text(json.dumps(selection), encoding="utf-8")
        original = source.read_bytes()
        vault = {file: file.read_bytes() for file in library.iterdir()}
        root = tk.Tk()
        self.addCleanup(root.destroy)
        show_preset_preview(root, parent, source)
        root.update()
        preview = next(w for w in root.winfo_children() if isinstance(w, tk.Toplevel))
        action = preview.nametowidget("preset_preview.edit_received_preset")
        self.assertTrue(action.winfo_viewable())
        failures = []

        def drive(cancel=False, tries=0):
            dialog = next((w for w in preview.winfo_children() if hasattr(w, "states") and w.winfo_viewable()), None)
            if dialog is None and tries < 30:
                root.after(50, lambda: drive(cancel, tries + 1))
                return
            if dialog is None:
                failures.append(AssertionError("The exact-state draft dialog did not open"))
                root.destroy()
                return
            try:
                self.assertEqual(dialog.states, [False, True])  # Author's original states, sorted by ID.
                self.assertIn("停用 · maker.flax · 版本 4", dialog.records.get(0))
                self.assertIn("加入试玩 · maker.loom · 版本 2", dialog.records.get(1))
                if cancel:
                    dialog.cancel()
                else:
                    dialog.records.selection_set(1)
                    dialog.toggle()
                    self.assertEqual(dialog.states, [False, False])
                    dialog.ok()
            except Exception as error:
                failures.append(error)
                dialog.cancel()

        def change_source(*_args, **_kwargs):
            source.write_bytes(original + b"\n")
            return str(target)

        with (patch("tkinter.filedialog.asksaveasfilename", side_effect=change_source) as save,
              patch("tkinter.messagebox.showerror") as visible_error,
              patch("subprocess.Popen") as launch):
            root.after(100, lambda: drive(True))
            action.invoke()
            self.assertFalse(failures)
            save.assert_not_called()
            self.assertEqual(source.read_bytes(), original)
            self.assertFalse(target.exists())
            root.after(100, drive)
            action.invoke()
            self.assertFalse(failures)
            visible_error.assert_called_once()
            self.assertFalse(target.exists())
            source.write_bytes(original)
            save.side_effect = None
            save.return_value = str(target)
            root.after(100, drive)
            action.invoke()
            self.assertFalse(failures)
            self.assertEqual(visible_error.call_count, 1)
            self.assertEqual(save.call_count, 2)
            launch.assert_not_called()
        root.update()
        new = next(w for w in root.winfo_children() if isinstance(w, tk.Toplevel))
        content = new.nametowidget("preset_preview.result").get("1.0", "end")
        self.assertIn("未加入预览顺序：maker.flax、maker.loom", content)
        self.assertEqual(json.loads(target.read_bytes()), {"schema": 1, "pins": {
            "maker.loom": {**pins["maker.loom"], "enabled": False},
            "maker.flax": pins["maker.flax"],
        }})
        self.assertEqual(source.read_bytes(), original)
        self.assertEqual({file: file.read_bytes() for file in library.iterdir()}, vault)

    @unittest.skipUnless(os.environ.get("MIRA_TEST_TK") == "1", "requires native Tk test display")
    def test_library_saves_disabled_exact_pin_in_a_new_preset_and_reopens_it(self):
        import tkinter as tk
        from desktop.mod_import_ui import choose_preset_preview

        parent = Path(self.enterContext(TemporaryDirectory()))
        library = parent / LIBRARY_NAME
        library.mkdir(mode=0o700)
        pins = {}
        for name, version, required in (("maker.loom", 1, {"maker.flax": 1}), ("maker.flax", 2, {})):
            manifest = parent / "record.json"
            manifest.write_text(json.dumps({
                "schema": 1, "id": name, "version": version, "requires": required,
                "default_enabled": False, "provider": "content",
            }), encoding="utf-8")
            payload, descriptor = validate(manifest)
            package = parent / "record.zip"
            package.write_bytes(archive(payload, descriptor))
            import_package(package, library)
            pins[name] = {"version": version, "sha256": descriptor["sha256"], "enabled": True}
        original = parent / "旧预设.json"
        original.write_text(json.dumps({"schema": 1, "pins": pins}), encoding="utf-8")
        original_bytes = original.read_bytes()
        before = {p.name: p.read_bytes() for p in library.iterdir()}
        destination = parent / "只试用亚麻.json"
        root = tk.Tk()
        self.addCleanup(root.destroy)
        show_library(root, parent)
        root.update()
        view = next(w for w in root.winfo_children() if isinstance(w, tk.Toplevel))
        listing = view.nametowidget("library.records")
        button = view.nametowidget("library.edit_preset_draft")
        self.assertTrue(button.instate(["disabled"]))
        listing.selection_set(0, "end")
        listing.event_generate("<<ListboxSelect>>")
        root.update()
        self.assertTrue(button.winfo_viewable())
        self.assertTrue(button.instate(["!disabled"]))
        failures = []

        def edit(attempt=0):
            dialog = next((w for w in view.winfo_children() if isinstance(w, tk.Toplevel)), None)
            if not (dialog and dialog.winfo_viewable()) and attempt < 30:
                root.after(50, lambda: edit(attempt + 1))
                return
            if dialog is None:
                failures.append(AssertionError("No preset draft window opened"))
                root.destroy()
                return
            try:
                self.assertFalse(dialog.validate())
                self.assertIn("需要 maker.flax 的版本 1", dialog.notice.cget("text"))
                self.assertEqual(dialog.states, [True, True])
                self.assertFalse(destination.exists())
                loom = next(i for i, label in enumerate(dialog.records.get(0, "end")) if "maker.loom" in label)
                dialog.records.selection_set(loom)
                dialog.toggle()
                self.assertIn("停用", dialog.records.get(loom))
                self.assertFalse(dialog.states[loom])
                self.assertTrue(dialog.states[1 - loom])
                dialog.ok()
            except Exception as error:
                failures.append(error)
                dialog.cancel()

        with patch("tkinter.filedialog.asksaveasfilename", return_value=str(destination)) as save:
            root.after(150, edit)
            button.invoke()
            if failures:
                raise failures[0]
            save.assert_called_once()
        self.assertEqual(json.loads(destination.read_bytes()), {"schema": 1, "pins": {
            **pins, "maker.loom": {**pins["maker.loom"], "enabled": False},
        }})
        plan = plan_library(library, destination)
        self.assertEqual([row["id"] for row in plan["ordered"]], ["maker.flax"])
        self.assertEqual(plan["disabled"], ["maker.loom"])
        with patch("tkinter.filedialog.askopenfilename", return_value=str(destination)):
            choose_preset_preview(view, parent)
        root.update()
        reopened = next(w for w in view.winfo_children() if isinstance(w, tk.Toplevel))
        self.assertIn("未加入预览顺序：maker.loom", reopened.nametowidget("preset_preview.result").get("1.0", "end"))
        self.assertEqual({p.name: p.read_bytes() for p in library.iterdir()}, before)
        self.assertEqual(original.read_bytes(), original_bytes)
        self.assertEqual(listing.curselection(), (0, 1))

    def test_library_preset_version_replacement_rejects_network_and_device_paths_before_io(self):
        from desktop.mod_preset_local_variant_ui import checked_local_json

        slash = chr(92)
        cases = [
            slash * 2 + slash.join(("nonexistent.invalid", "other-account", "preset.json")),
            "//nonexistent.invalid/other-account/preset.json",
            slash * 2 + slash.join(("?", "UNC", "nonexistent.invalid", "other-account", "preset.json")),
            slash * 2 + slash.join(("?", "C:", "somewhere", "preset.json")),
        ]
        with (patch.object(Path, "lstat") as io, patch("desktop.mod_preset_local_variant_ui._local_windows_volume") as drive):
            for path in cases:
                for existing in (False, True):
                    with self.subTest(path=path, existing=existing), self.assertRaises(ValueError):
                        checked_local_json(path, existing=existing)
            io.assert_not_called()
            drive.assert_not_called()

    def test_library_preset_version_replacement_rejects_windows_streams_and_devices_before_io(self):
        from desktop.mod_preset_local_variant_ui import checked_local_json

        candidates = (
            "C:/safe/ordinary:stream.json",
            "C:/safe/ordinary.json:alternate.json",
            "C:/ordinary:stream/another/preset.json",
            "C:/safe/CON.json",
            "C:/safe/com¹.backup.json",
            "C:/NUL/preset.json",
            "C:/safe/LPT1.extra/other/preset.json",
        )
        with (patch.object(Path, "lstat") as io, patch("desktop.mod_preset_local_variant_ui._local_windows_volume") as drive):
            for path in candidates:
                for existing in (False, True):
                    with self.subTest(path=path, existing=existing), self.assertRaises(ValueError):
                        checked_local_json(path, existing=existing)
            io.assert_not_called()
            drive.assert_not_called()

    @unittest.skipUnless(os.name == "nt", "requires a native Windows path parser")
    def test_library_preset_version_replacement_rejects_mapped_network_drive_before_io(self):
        from desktop.mod_preset_local_variant_ui import checked_local_json

        with (patch.object(Path, "lstat") as io,
              patch("desktop.mod_preset_local_variant_ui._local_windows_volume", return_value=False) as drive):
            for existing in (False, True):
                with self.assertRaises(ValueError):
                    checked_local_json("X:/network/preset.json", existing=existing)
            self.assertEqual(drive.call_count, 2)
            io.assert_not_called()

    @unittest.skipUnless(os.environ.get("MIRA_TEST_TK") == "1", "requires native Tk test display")
    def test_library_saves_a_new_preset_with_an_explicit_local_version_replacement(self):
        import tkinter as tk

        from desktop.mod_import_ui import show_preset_preview

        parent = Path(self.enterContext(TemporaryDirectory()))
        library = parent / LIBRARY_NAME
        library.mkdir(mode=0o700)

        def record(name, version, requires, *, install=True, ticks=1):
            source = parent / "fixture.json"
            source.write_text(json.dumps({
                "schema": 1, "id": name, "version": version, "requires": requires, "default_enabled": False,
                "provider": "content", "work_time_factor": ticks,
            }), encoding="utf-8")
            payload, descriptor = validate(source)
            package = parent / "fixture.zip"
            package.write_bytes(archive(payload, descriptor))
            if install:
                import_package(package, library)
            return descriptor["sha256"]

        missing = record("maker.loom", 1, {}, install=False)
        record("maker.loom", 1, {}, ticks=2)  # Different content at the same version is not offered.
        record("maker.loom", 2, {"maker.hemp": 1})
        ready = record("maker.loom", 3, {})
        retained = record("maker.flax", 1, {})
        source = parent / "收到的预设.json"
        destination = parent / "改用本地版本.json"
        original = {"schema": 1, "pins": {
            "maker.loom": {"version": 1, "sha256": missing, "enabled": True},
            "maker.flax": {"version": 1, "sha256": retained, "enabled": False},
        }}
        source.write_text(json.dumps(original), encoding="utf-8")
        original_bytes = source.read_bytes()
        before = {p.name: p.read_bytes() for p in library.iterdir()}
        root = tk.Tk()
        self.addCleanup(root.destroy)
        show_preset_preview(root, parent, source)
        root.update()
        window = next(w for w in root.winfo_children() if isinstance(w, tk.Toplevel))
        action = window.nametowidget("preset_preview.local_variant")
        self.assertTrue(action.winfo_viewable())
        failures = []

        def drive(cancel=False, tries=0):
            dialog = next((w for w in window.winfo_children() if isinstance(w, tk.Toplevel)), None)
            if (dialog is None or not dialog.winfo_viewable()) and tries < 30:
                root.after(50, lambda: drive(cancel, tries + 1))
                return
            if dialog is None:
                failures.append(AssertionError("No local variant chooser appeared"))
                root.destroy()
                return
            try:
                labels = dialog.versions.get(0, "end")
                self.assertEqual(len(labels), 2)
                self.assertTrue(labels[0].startswith("版本 2"))
                self.assertFalse(dialog.validate())  # No preselection.
                dialog.versions.selection_set(0)
                self.assertFalse(dialog.validate())  # This replacement leaves an unsatisfied dependency.
                self.assertIn("maker.hemp", dialog.notice.cget("text"))
                self.assertFalse(destination.exists())
                if cancel:
                    dialog.cancel()
                else:
                    dialog.versions.selection_clear(0, "end")
                    dialog.versions.selection_set(1)
                    dialog.ok()
            except Exception as error:
                failures.append(error)
                dialog.cancel()

        with patch("tkinter.filedialog.asksaveasfilename", side_effect=[str(source), "//nonexistent.invalid/untouched/preset.json", str(destination)]) as save, \
             patch("tkinter.messagebox.showerror") as error:
            root.after(100, lambda: drive(True))
            action.invoke()
            self.assertFalse(failures)
            save.assert_not_called()
            root.after(100, drive)
            action.invoke()
            self.assertFalse(failures)
            error.assert_called_once()  # Existing original was selected as destination; it was not overwritten.
            self.assertEqual(source.read_bytes(), original_bytes)
            root.after(100, drive)
            action.invoke()
            self.assertFalse(failures)
            self.assertEqual(error.call_count, 2)  # Remote destination was also refused.
            root.after(100, drive)
            action.invoke()
            self.assertFalse(failures)
            self.assertEqual(save.call_count, 3)
        root.update()
        expected = {"schema": 1, "pins": {
            "maker.loom": {"version": 3, "sha256": ready, "enabled": True},
            "maker.flax": original["pins"]["maker.flax"],
        }}
        self.assertEqual(json.loads(destination.read_bytes()), expected)
        preview = next(w for w in root.winfo_children() if isinstance(w, tk.Toplevel))
        rows = preview.nametowidget("preset_preview.result").get("1.0", "end")
        self.assertIn("maker.loom · 版本 3", rows)
        self.assertIn("未加入预览顺序：maker.flax", rows)
        self.assertEqual(source.read_bytes(), original_bytes)
        self.assertEqual({p.name: p.read_bytes() for p in library.iterdir()}, before)

    @unittest.skipUnless(os.environ.get("MIRA_TEST_TK") == "1", "requires native Tk test display")
    def test_library_received_preset_explains_disabled_and_wrong_exact_dependency(self):
        import tkinter as tk

        from desktop.mod_import_ui import show_preset_preview

        parent = Path(self.enterContext(TemporaryDirectory()))
        library = parent / LIBRARY_NAME
        library.mkdir(mode=0o700)
        pins = {}
        for name, version, requires in (("maker.loom", 1, {"maker.flax": 1}),
                                        ("maker.flax", 1, {}), ("maker.flax", 2, {})):
            manifest = parent / "source.json"
            manifest.write_text(json.dumps({
                "schema": 1, "id": name, "version": version, "default_enabled": False,
                "provider": "content", "requires": requires,
            }), encoding="utf-8")
            payload, entry = validate(manifest)
            package = parent / "source.zip"
            package.write_bytes(archive(payload, entry))
            import_package(package, library)
            pins[name, version] = {"version": version, "sha256": entry["sha256"], "enabled": True}

        root = tk.Tk()
        self.addCleanup(root.destroy)
        presets = []
        for label, flax in (
            ("private-received-disabled.json", {**pins["maker.flax", 1], "enabled": False}),
            ("private-received-wrong.json", pins["maker.flax", 2]),
            ("private-received-ready.json", pins["maker.flax", 1]),
        ):
            path = parent / label
            path.write_text(json.dumps({"schema": 1, "pins": {
                "maker.loom": pins["maker.loom", 1], "maker.flax": flax,
            }}), encoding="utf-8")
            presets.append(path)
        before = {file: file.read_bytes() for file in [*presets, *library.iterdir()]}
        with patch("tkinter.messagebox.showerror") as error, patch("subprocess.Popen") as launch:
            show_preset_preview(root, parent, presets[0])
            self.assertEqual(error.call_args.args[0], "MOD 预设未启用所需依赖")
            disabled = error.call_args.args[1]
            self.assertIn("maker.flax 版本 1", disabled)
            self.assertIn("停用状态不变", disabled)
            show_preset_preview(root, parent, presets[1])
            self.assertEqual(error.call_args.args[0], "MOD 预设依赖版本不匹配")
            wrong = error.call_args.args[1]
            self.assertIn("maker.loom 需要 maker.flax 版本 1", wrong)
            self.assertIn("选择了版本 2", wrong)
            self.assertIn("未替换、未启用", wrong)
            for message in (disabled, wrong):
                self.assertNotIn(str(parent), message)
                self.assertNotIn("private-received-", message)
            self.assertFalse(any(isinstance(child, tk.Toplevel) for child in root.winfo_children()))
            self.assertEqual(error.call_count, 2)
            show_preset_preview(root, parent, presets[2])
            root.update()
            preview = next(child for child in root.winfo_children() if isinstance(child, tk.Toplevel))
            self.assertIn("校验通过", preview.nametowidget("preset_preview.heading").cget("text"))
            self.assertEqual(error.call_count, 2)
            launch.assert_not_called()
        self.assertEqual({file: file.read_bytes() for file in before}, before)
        self.assertEqual(set(library.iterdir()), set(before) - set(presets))

    @unittest.skipUnless(os.environ.get("MIRA_TEST_TK") == "1", "requires native Tk test display")
    def test_library_opens_preset_and_distinguishes_an_exact_missing_variant(self):
        import json
        import tkinter as tk

        def click(widget):
            for event in ("<Enter>", "<ButtonPress-1>", "<ButtonRelease-1>"):
                widget.event_generate(event, x=8, y=8)
                widget.update()

        parent = Path(self.enterContext(TemporaryDirectory()))
        lib = parent / LIBRARY_NAME
        lib.mkdir(mode=0o700)
        variants = []
        for factor in (1, 2):
            source = parent / "source.json"
            source.write_text(json.dumps({"schema": 1, "id": "maker.same", "version": 1,
                                          "default_enabled": False, "provider": "content",
                                          "work_time_factor": factor}), encoding="utf-8")
            payload, descriptor = validate(source)
            package = parent / f"variant-{factor}.zip"
            package.write_bytes(archive(payload, descriptor))
            variants.append((package, descriptor["sha256"]))
        similar, exact = variants
        import_package(similar[0], lib)
        preset = parent / "received.json"
        preset.write_text(json.dumps({"schema": 1, "pins": {
            "maker.same": {"version": 1, "sha256": exact[1], "enabled": True}
        }}), encoding="utf-8")
        original_preset = preset.read_bytes()

        root = tk.Tk()
        self.addCleanup(root.destroy)
        show_library(root, parent)
        root.update()
        window = next(child for child in root.winfo_children() if isinstance(child, tk.Toplevel))
        action = window.nametowidget("library.actions.open_preset")
        with patch("tkinter.filedialog.askopenfilename", return_value=str(preset)):
            for have_exact in (False, True):
                if have_exact:
                    import_package(exact[0], lib)
                before = {path.name: path.read_bytes() for path in lib.iterdir()}
                click(action)
                preview = next(child for child in window.winfo_children() if isinstance(child, tk.Toplevel))
                panel = preview.nametowidget("preset_preview")
                label = panel.nametowidget("heading").cget("text")
                view = panel.nametowidget("result")
                result = view.get("1.0", "end")
                self.assertIn("maker.same · 版本 1", result)
                self.assertIn(exact[1], result)
                self.assertNotIn(similar[1], result)
                self.assertEqual(view.cget("state"), "disabled")
                self.assertIn("校验通过" if have_exact else "缺少", label)
                self.assertEqual({path.name: path.read_bytes() for path in lib.iterdir()}, before)
                self.assertEqual(preset.read_bytes(), original_preset)
                preview.destroy()
                root.update()

    @unittest.skipUnless(os.environ.get("MIRA_TEST_TK") == "1", "requires native Tk test display")
    def test_library_reopens_only_the_current_received_preset_without_a_new_picker(self):
        import tkinter as tk

        parent, library, folder, pins = self._received_pair()
        received, saved = folder / "preset.json", parent / "保留的交接预设.json"
        original = received.read_bytes()
        root = tk.Tk()
        self.addCleanup(root.destroy)
        show_library(root, parent)
        root.update()
        view = next(w for w in root.winfo_children() if isinstance(w, tk.Toplevel))
        choose_handoff = view.nametowidget("library.review_handoff")
        reopen = view.nametowidget("library.reopen_received_preset")
        self.assertFalse(reopen.winfo_viewable())

        def current():
            return next((w for w in view.winfo_children() if isinstance(w, tk.Toplevel)), None)

        with (patch("tkinter.filedialog.askdirectory", return_value=str(folder)),
              patch("tkinter.messagebox.askyesno", return_value=True) as confirm,
              patch("tkinter.filedialog.askopenfilename") as ordinary_picker,
              patch("tkinter.filedialog.asksaveasfilename", return_value=str(saved)),
              patch("tkinter.messagebox.showerror") as error,
              patch("subprocess.Popen") as launch):
            choose_handoff.invoke()
            root.update()
            self.assertFalse(reopen.winfo_viewable())  # Merely inspecting is not a successful receipt.
            incoming = current()
            incoming.nametowidget("handoff_preview.import_matches").invoke()
            incoming.nametowidget("handoff_preview.close_handoff").invoke()
            root.update()
            self.assertTrue(reopen.winfo_viewable())
            self.assertIsNone(current())
            reopen.invoke()
            root.update()
            preview = current()
            self.assertIn(pins["studio.loom"]["sha256"],
                          preview.nametowidget("preset_preview.result").get("1.0", "end"))
            ordinary_picker.assert_not_called()
            preview.destroy()

            choose_handoff.invoke()
            root.update()
            self.assertFalse(reopen.winfo_viewable())  # A newly chosen receipt no longer points to the old target.
            current().nametowidget("handoff_preview.save_received_preset").invoke()
            root.update()
            self.assertEqual(saved.read_bytes(), original)
            current().destroy()
            received.write_bytes(original + b"\n")
            reopen.invoke()  # Only the saved copy is now the target of the explicit action.
            root.update()
            self.assertIsNotNone(current())
            error.assert_not_called()
            current().destroy()

            saved.write_bytes(original + b"\n")
            reopen.invoke()
            error.assert_called_once()
            self.assertIn("重新核对", error.call_args.args[1])
            self.assertIsNone(current())
            self.assertFalse(reopen.winfo_viewable())
            ordinary_picker.assert_not_called()
            ordinary_picker.return_value = str(saved)
            view.nametowidget("library.actions.open_preset").invoke()
            root.update()
            self.assertEqual(ordinary_picker.call_count, 1)
            self.assertIsNotNone(current())
            self.assertEqual(confirm.call_count, 1)
            launch.assert_not_called()
        self.assertEqual({item.name for item in library.iterdir()}, {
            pin["sha256"] + ".json" for pin in pins.values()
        })

    @unittest.skipUnless(os.environ.get("MIRA_TEST_TK") == "1", "requires native Tk test display")
    def test_library_handoff_save_requires_the_same_reviewed_preset_bytes(self):
        import tkinter as tk

        parent = Path(self.enterContext(TemporaryDirectory()))
        library = parent / LIBRARY_NAME
        library.mkdir(mode=0o700)
        handoff = parent / "收到的交接"
        handoff.mkdir()
        data = parent / "fixture.json"
        data.write_text(json.dumps({
            "schema": 1, "id": "maker.copy", "version": 2, "provider": "content", "default_enabled": False,
        }), encoding="utf-8")
        payload, metadata = validate(data)
        package = handoff / "original.zip"
        package.write_bytes(archive(payload, metadata))
        import_package(package, library)
        preset = handoff / "preset.json"
        expected = {"schema": 1, "pins": {"maker.copy": {
            "version": 2, "sha256": metadata["sha256"], "enabled": False,
        }}}
        original = json.dumps(expected).encode("utf-8")
        revised = original + b"\n"
        self.assertEqual(json.loads(revised), expected)
        preset.write_bytes(original)
        target = parent / "保留的预设.json"
        keep = {path: path.read_bytes() for path in (package, *library.iterdir())}

        root = tk.Tk()
        self.addCleanup(root.destroy)
        show_library(root, parent)
        root.update()
        view = next(w for w in root.winfo_children() if isinstance(w, tk.Toplevel))
        review_action = view.nametowidget("library.review_handoff")
        with (patch("tkinter.filedialog.askdirectory", return_value=str(handoff)) as picker,
              patch("tkinter.filedialog.asksaveasfilename", return_value=str(target)),
              patch("tkinter.messagebox.showerror") as error):
            review_action.invoke()
            root.update()
            first = next(w for w in view.winfo_children() if isinstance(w, tk.Toplevel))
            preset.write_bytes(revised)
            first.nametowidget("handoff_preview.save_received_preset").invoke()
            error.assert_called_once()
            self.assertFalse(target.exists())
            self.assertEqual(preset.read_bytes(), revised)
            first.nametowidget("handoff_preview.close_handoff").invoke()

            review_action.invoke()
            root.update()
            self.assertEqual(picker.call_count, 2)
            reopened = next(w for w in view.winfo_children() if isinstance(w, tk.Toplevel))
            reopened.nametowidget("handoff_preview.save_received_preset").invoke()
            self.assertEqual(error.call_count, 1)
        self.assertEqual(target.read_bytes(), revised)
        self.assertEqual(preset.read_bytes(), revised)
        self.assertEqual({path: path.read_bytes() for path in keep}, keep)
        self.assertEqual(set(library.iterdir()), set(keep) - {package})

    @unittest.skipUnless(os.environ.get("MIRA_TEST_TK") == "1", "requires native Tk test display")
    def test_library_handoff_saves_received_exact_pins_without_reselecting(self):
        import tkinter as tk
        from hashlib import sha256

        from desktop.mod_import_ui import choose_received_handoff

        parent = Path(self.enterContext(TemporaryDirectory()))
        folder, destination = parent / "朋友给的交接", parent / "我保留的预设.json"
        folder.mkdir()
        pins = {}
        for mod_id, version, enabled in (("maker.loom", 2, True), ("maker.flax", 4, False)):
            data = parent / "record.json"
            data.write_text(json.dumps({
                "schema": 1, "id": mod_id, "version": version,
                "default_enabled": False, "provider": "content",
            }), encoding="utf-8")
            payload, entry = validate(data)
            (folder / (mod_id + ".zip")).write_bytes(archive(payload, entry))
            pins[mod_id] = {"version": version, "sha256": entry["sha256"], "enabled": enabled}
        source = folder / "preset.json"
        selection = {"schema": 1, "pins": pins}
        source.write_text(json.dumps(selection, indent=2), encoding="utf-8")
        originals = {item: item.read_bytes() for item in folder.iterdir()}
        library = parent / LIBRARY_NAME

        root = tk.Tk()
        self.addCleanup(root.destroy)
        with (patch("tkinter.filedialog.askdirectory", return_value=str(folder)),
              patch("tkinter.messagebox.askyesno", side_effect=[False, True]) as confirm,
              patch("subprocess.Popen") as launch):
            choose_received_handoff(root, parent)
            root.update()
            window = next(w for w in root.winfo_children() if isinstance(w, tk.Toplevel))
            panel = window.nametowidget("handoff_preview")
            importer = panel.nametowidget("import_matches")
            self.assertNotIn("save_received_preset", panel.children)
            importer.invoke()
            self.assertFalse(library.exists())
            self.assertNotIn("save_received_preset", panel.children)
            importer.invoke()
            self.assertEqual(confirm.call_count, 2)
            vault = {path: path.read_bytes() for path in library.iterdir()}
            self.assertEqual(len(vault), 2)
            root.update()
            action = panel.nametowidget("save_received_preset")
            self.assertTrue(action.winfo_viewable())
            with (patch("tkinter.filedialog.asksaveasfilename", side_effect=["", str(destination), str(source), str(destination)]),
                  patch("tkinter.messagebox.showerror") as error):
                action.invoke()
                self.assertFalse(destination.exists())
                error.assert_not_called()
                changed = {"schema": 1, "pins": {**pins, "maker.flax": {**pins["maker.flax"], "enabled": True}}}
                source.write_text(json.dumps(changed), encoding="utf-8")
                action.invoke()
                self.assertFalse(destination.exists())
                error.assert_called_once()
                source.write_bytes(originals[source])
                action.invoke()  # Declines overwrite or writes inside the received folder.
                self.assertEqual(error.call_count, 2)
                self.assertEqual(source.read_bytes(), originals[source])
                action.invoke()

            root.update()
            self.assertEqual(json.loads(destination.read_bytes()), selection)
            self.assertEqual(sha256(destination.read_bytes()).digest(), sha256(originals[source]).digest())
            self.assertEqual(sha256(source.read_bytes()).digest(), sha256(originals[source]).digest())
            preview = next(w for w in root.winfo_children() if isinstance(w, tk.Toplevel))
            rows = preview.nametowidget("preset_preview.result").get("1.0", "end")
            self.assertIn("maker.loom · 版本 2", rows)
            self.assertIn("未加入预览顺序：maker.flax", rows)
            preview.destroy()
            choose_received_handoff(root, parent)
            root.update()
            already_ready = next(w for w in root.winfo_children() if isinstance(w, tk.Toplevel))
            self.assertTrue(already_ready.nametowidget("handoff_preview.save_received_preset").winfo_viewable())
            self.assertNotIn("import_matches", already_ready.nametowidget("handoff_preview").children)
            launch.assert_not_called()
        self.assertEqual({item: item.read_bytes() for item in folder.iterdir()}, originals)
        self.assertEqual({path: path.read_bytes() for path in library.iterdir()}, vault)

    @unittest.skipUnless(os.environ.get("MIRA_TEST_TK") == "1", "requires native Tk test display")
    def test_library_handoff_preserves_original_zips_for_a_fresh_recipient(self):
        import json
        import tkinter as tk
        from zipfile import ZipFile

        def click(widget):
            for event in ("<Enter>", "<ButtonPress-1>", "<ButtonRelease-1>"):
                widget.event_generate(event, x=8, y=8)
                widget.update()

        parent = Path(self.enterContext(TemporaryDirectory()))
        sender = parent / LIBRARY_NAME
        recipient = parent / "recipient-vault"
        output = parent / "new-handoff"
        for folder in (sender, recipient, output):
            folder.mkdir(mode=0o700)
        pins, originals = {}, {}
        for name, factor, dependencies in (
            ("studio.flax", 1, {}), ("studio.loom", 1, {"studio.flax": 1}), ("studio.loom", 2, {"studio.flax": 1}),
        ):
            source = parent / "source.json"
            source.write_text(json.dumps({"schema": 1, "id": name, "version": 1,
                                          "default_enabled": False, "provider": "content",
                                          "work_time_factor": factor, "requires": dependencies}), encoding="utf-8")
            payload, descriptor = validate(source)
            package = parent / f"{name}-{factor}.zip"
            package.write_bytes(archive(payload, descriptor))
            with ZipFile(package, "a") as stored:
                stored.comment = b"Creator fixture; redistribution permitted; preserve this notice."
            originals[name, factor] = package
            if factor == 1:
                import_package(package, sender)
                pins[name] = {"version": 1, "sha256": descriptor["sha256"], "enabled": True}

        preset = parent / "sender-preset.json"
        preset.write_text(json.dumps({"schema": 1, "pins": pins}), encoding="utf-8")
        original_preset = preset.read_bytes()
        sender_bytes = {path.name: path.read_bytes() for path in sender.iterdir()}

        root = tk.Tk()
        self.addCleanup(root.destroy)
        show_library(root, parent)
        root.update()
        library = next(child for child in root.winfo_children() if isinstance(child, tk.Toplevel))
        with patch("tkinter.filedialog.askopenfilename", return_value=str(preset)):
            click(library.nametowidget("library.actions.open_preset"))
        preview = next(child for child in library.winfo_children() if isinstance(child, tk.Toplevel))
        action = preview.nametowidget("preset_preview.actions.handoff")

        with patch("tkinter.messagebox.askyesno", return_value=False) as allowed, \
             patch("tkinter.filedialog.askopenfilenames") as packages, \
             patch("tkinter.filedialog.askdirectory", return_value=str(output)), \
             patch("tkinter.messagebox.showerror") as error, patch("tkinter.messagebox.showinfo") as info:
            click(action)
            packages.assert_not_called()
            self.assertEqual(list(output.iterdir()), [])
            allowed.return_value = True
            packages.return_value = (str(originals["studio.flax", 1]), str(originals["studio.loom", 2]))
            click(action)
            self.assertIn("SHA-256 不匹配", error.call_args.args[1])
            self.assertEqual(list(output.iterdir()), [])
            packages.return_value = (str(originals["studio.flax", 1]), str(originals["studio.loom", 1]))
            click(action)
            info.assert_called_once()
            self.assertIn(f"保存目录：{output}", info.call_args.args[1])
            exported_preset = output / "preset.json"
            self.assertEqual(exported_preset.read_bytes(), original_preset)
            before = {path.name: path.read_bytes() for path in output.iterdir()}
            click(action)
            self.assertIn("空文件夹", error.call_args.args[1])
            self.assertEqual({path.name: path.read_bytes() for path in output.iterdir()}, before)

        bundle = parent / "showcase.mira-mod-handoff.zip"
        archive_action = preview.nametowidget("preset_preview.handoff_archive")
        with patch("tkinter.messagebox.askyesno", return_value=False) as allowed, \
             patch("tkinter.filedialog.askopenfilenames") as packages, \
             patch("tkinter.filedialog.asksaveasfilename", return_value=str(bundle)) as save, \
             patch("tkinter.messagebox.showerror") as error, patch("tkinter.messagebox.showinfo") as info:
            click(archive_action)
            packages.assert_not_called()
            save.assert_not_called()
            self.assertFalse(bundle.exists())
            allowed.return_value = True
            packages.return_value = tuple(map(str, [originals["studio.flax", 1], originals["studio.loom", 2]]))
            click(archive_action)
            self.assertIn("SHA-256 不匹配", error.call_args.args[1])
            self.assertFalse(bundle.exists())
            packages.return_value = tuple(map(str, [originals["studio.flax", 1], originals["studio.loom", 1]]))
            click(archive_action)
            self.assertIn(f"保存文件：{bundle}", info.call_args.args[1])
            bundle_bytes = bundle.read_bytes()
            unpacked = parent / "recipient-handoff"
            unpacked.mkdir()
            with ZipFile(bundle) as outer:
                self.assertEqual(outer.namelist(), ["preset.json", "mod-01.zip", "mod-02.zip"])
                self.assertEqual(outer.read("preset.json"), original_preset)
                self.assertEqual(outer.read("mod-01.zip"), originals["studio.flax", 1].read_bytes())
                self.assertEqual(outer.read("mod-02.zip"), originals["studio.loom", 1].read_bytes())
                for member in ("preset.json", "mod-01.zip", "mod-02.zip"):
                    (unpacked / member).write_bytes(outer.read(member))
            from mods.preset_handoff import inspect_received_handoff
            receipt = inspect_received_handoff(unpacked, recipient)
            self.assertEqual(receipt["matches"], {"studio.flax": ["mod-01.zip"], "studio.loom": ["mod-02.zip"]})
            self.assertEqual(receipt["issues"], [])
            self.assertEqual(list(recipient.iterdir()), [])
            click(archive_action)
            self.assertIn("未覆盖", error.call_args.args[1])
            self.assertEqual(bundle.read_bytes(), bundle_bytes)

        self.assertEqual([row["id"] for row in review_library_preset(recipient, exported_preset)["missing"]],
                         ["studio.flax", "studio.loom"])
        for name in ("studio.loom", "studio.flax"):
            original = originals[name, 1]
            received = output / original.name
            self.assertEqual(received.read_bytes(), original.read_bytes())
            import_package(received, recipient)
        plan = review_library_preset(recipient, exported_preset)["plan"]
        self.assertEqual([(row["id"], row["sha256"]) for row in plan["ordered"]],
                         [(name, pins[name]["sha256"]) for name in ("studio.flax", "studio.loom")])
        self.assertEqual({path.name: path.read_bytes() for path in sender.iterdir()}, sender_bytes)
        self.assertEqual(preset.read_bytes(), original_preset)

        recipient_parent = parent / "direct-receiver"
        recipient_parent.mkdir(mode=0o700)
        recipient_lib = recipient_parent / LIBRARY_NAME
        recipient_lib.mkdir(mode=0o700)
        show_library(root, recipient_parent)
        root.update()
        recipient_dialog = [child for child in root.winfo_children() if isinstance(child, tk.Toplevel)][-1]
        direct_open = recipient_dialog.nametowidget("library.review_handoff_zip")
        with patch("tkinter.filedialog.askopenfilename", return_value=str(bundle)), \
             patch("tkinter.messagebox.askyesno", return_value=True), \
             patch("tkinter.messagebox.showerror") as rejected:
            click(direct_open)
            direct = next(child for child in recipient_dialog.winfo_children() if isinstance(child, tk.Toplevel))
            panel = direct.nametowidget("handoff_preview")
            self.assertIn("未导入、未启用", panel.nametowidget("heading").cget("text"))
            self.assertEqual(list(recipient_lib.iterdir()), [])
            with ZipFile(bundle, "a") as changed:
                changed.comment = b"source changed since review"
            click(panel.nametowidget("import_matches"))
            rejected.assert_called_once()
            self.assertEqual(list(recipient_lib.iterdir()), [])
            direct.destroy()
            bundle.write_bytes(bundle_bytes)
            click(direct_open)
            direct = next(child for child in recipient_dialog.winfo_children() if isinstance(child, tk.Toplevel))
            panel = direct.nametowidget("handoff_preview")
            click(panel.nametowidget("import_matches"))
            self.assertEqual(sorted(path.stem for path in recipient_lib.iterdir()),
                             sorted(pin["sha256"] for pin in pins.values()))
            saved_by_receiver = parent / "direct-receiver-preset.json"
            with patch("tkinter.filedialog.asksaveasfilename", return_value=str(saved_by_receiver)):
                click(panel.nametowidget("save_received_preset"))
            self.assertEqual(saved_by_receiver.read_bytes(), original_preset)
            rejected.assert_called_once()
            self.assertEqual(bundle.read_bytes(), bundle_bytes)

        # Reviewing another candidate must not discard the last preset the user actually saved.
        saved_preview = next(child for child in recipient_dialog.winfo_children() if isinstance(child, tk.Toplevel))
        saved_preview.destroy()
        reopen_saved = recipient_dialog.nametowidget("library.reopen_received_preset")
        self.assertTrue(reopen_saved.winfo_viewable())
        broken = parent / "broken.mira-mod-handoff.zip"
        broken.write_bytes(b"not a handoff container")
        with patch("tkinter.filedialog.askopenfilename", return_value=str(broken)), \
             patch("tkinter.messagebox.showerror") as rejected:
            click(direct_open)
            rejected.assert_called_once()
        self.assertTrue(reopen_saved.winfo_viewable())

        with patch("tkinter.filedialog.askopenfilename", return_value=str(bundle)):
            click(direct_open)
        candidate = next(child for child in recipient_dialog.winfo_children() if isinstance(child, tk.Toplevel))
        click(candidate.nametowidget("handoff_preview.close_handoff"))
        self.assertTrue(reopen_saved.winfo_viewable())
        click(reopen_saved)
        reopened = next(child for child in recipient_dialog.winfo_children() if isinstance(child, tk.Toplevel))
        self.assertTrue(reopened.nametowidget("preset_preview.actions.handoff").winfo_viewable())
        self.assertEqual(saved_by_receiver.read_bytes(), original_preset)
        self.assertEqual(bundle.read_bytes(), bundle_bytes)

    def test_single_handoff_container_rejects_unrecognized_or_nonstored_members(self):
        from zipfile import ZIP_DEFLATED, ZipFile
        from mods.preset_handoff import staged_received_archive

        folder = Path(self.enterContext(TemporaryDirectory()))
        for name, method in (("unrelated.zip", 0), ("mod-01.zip", ZIP_DEFLATED)):
            path = folder / "incoming.mira-mod-handoff.zip"
            with ZipFile(path, "w", compression=method) as bundle:
                bundle.writestr("preset.json", b"{}")
                bundle.writestr(name, b"ordinary uninterpreted test bytes")
            with self.assertRaises(ValueError), staged_received_archive(path):
                self.fail("invalid container should not be staged")
            path.unlink()

    @unittest.skipUnless(os.environ.get("MIRA_TEST_TK") == "1", "requires native Tk test display")
    def test_library_saves_partial_handoff_only_with_complete_exact_local_pins(self):
        import tkinter as tk
        from zipfile import ZipFile

        parent, library, folder, pins = self._received_pair()
        source = (folder / "preset.json").read_bytes()
        partial = parent / "partial.mira-mod-handoff.zip"
        bad = parent / "bad.mira-mod-handoff.zip"
        for target, content in ((partial, (folder / "0.zip").read_bytes()), (bad, b"invalid ordinary MOD ZIP")):
            with ZipFile(target, "w") as outer:
                outer.writestr("preset.json", source)
                outer.writestr("mod-01.zip", content)
        original = partial.read_bytes()
        root = tk.Tk()
        self.addCleanup(root.destroy)
        show_library(root, parent)
        root.update()
        library_window = next(child for child in root.winfo_children() if isinstance(child, tk.Toplevel))

        def open_handoff(path):
            with patch("tkinter.filedialog.askopenfilename", return_value=str(path)):
                library_window.nametowidget("library.review_handoff_zip").invoke()
                root.update()
            child = next(item for item in library_window.winfo_children() if isinstance(item, tk.Toplevel))
            return child, child.nametowidget("handoff_preview")

        # One exact version in the vault is insufficient. Missing packages never trigger import.
        import_package(folder / "0.zip", library)
        preview, panel = open_handoff(partial)
        self.assertNotIn("save_received_preset", panel.children)
        self.assertNotIn("import_matches", panel.children)
        preview.destroy()

        import_package(folder / "1.zip", library)
        records = {item.name: item.read_bytes() for item in library.iterdir()}
        self.assertEqual(set(records), {pin["sha256"] + ".json" for pin in pins.values()})
        preview, panel = open_handoff(bad)
        self.assertNotIn("save_received_preset", panel.children)
        preview.destroy()
        preview, panel = open_handoff(partial)
        self.assertIn("可只另存预设", panel.nametowidget("heading").cget("text"))
        self.assertNotIn("import_matches", panel.children)
        save = panel.nametowidget("save_received_preset")
        destination = parent / "receiver-preset.json"

        def change_after_preview(**_):
            partial.write_bytes(bad.read_bytes())
            return str(destination)

        with patch("tkinter.filedialog.asksaveasfilename", side_effect=change_after_preview), \
             patch("tkinter.messagebox.showerror") as rejected:
            save.invoke()
            rejected.assert_called_once()
            self.assertFalse(destination.exists())
        partial.write_bytes(original)
        with patch("tkinter.filedialog.asksaveasfilename", return_value=str(destination)):
            save.invoke()
        self.assertEqual(destination.read_bytes(), source)
        self.assertEqual(partial.read_bytes(), original)
        self.assertEqual((folder / "preset.json").read_bytes(), source)
        self.assertEqual({item.name: item.read_bytes() for item in library.iterdir()}, records)

    @unittest.skipUnless(os.environ.get("MIRA_TEST_TK") == "1", "requires native Tk test display")
    def test_library_checks_received_handoff_folder_without_importing(self):
        import json

        import tkinter as tk

        def click(widget):
            for event in ("<Enter>", "<ButtonPress-1>", "<ButtonRelease-1>"):
                widget.event_generate(event, x=8, y=8)
                widget.update()

        parent = Path(self.enterContext(TemporaryDirectory()))
        library = parent / LIBRARY_NAME
        library.mkdir(mode=0o700)
        folder = parent / "received"
        folder.mkdir()
        pins, packages = {}, {}
        for name, factor in (("studio.good", 1), ("studio.duplicate", 1),
                             ("studio.missing", 1), ("studio.missing", 2), ("studio.extra", 1)):
            source = parent / "fixture.json"
            source.write_text(json.dumps({"schema": 1, "id": name, "version": 1,
                                          "default_enabled": False, "provider": "content",
                                          "work_time_factor": factor}), encoding="utf-8")
            payload, descriptor = validate(source)
            packages[name, factor] = archive(payload, descriptor)
            if factor == 1 and name != "studio.extra":
                pins[name] = {"version": 1, "sha256": descriptor["sha256"], "enabled": True}

        files = {
            "good.zip": packages["studio.good", 1],
            "copy1.zip": packages["studio.duplicate", 1],
            "copy2.zip": packages["studio.duplicate", 1],
            "wrong.zip": packages["studio.missing", 2],
            "extra.zip": packages["studio.extra", 1],
            "broken.zip": b"not zip",
            "preset.json": json.dumps({"schema": 1, "pins": pins}).encode(),
        }
        for filename, payload in files.items():
            (folder / filename).write_bytes(payload)
        # The exact package exists outside the selected folder and must not count.
        (parent / "outside.zip").write_bytes(packages["studio.missing", 1])

        root = tk.Tk()
        self.addCleanup(root.destroy)
        show_library(root, parent)
        root.update()
        view = next(child for child in root.winfo_children() if isinstance(child, tk.Toplevel))
        action = view.nametowidget("library.review_handoff")
        with patch("tkinter.filedialog.askdirectory", return_value=str(folder)) as picker:
            click(action)
        picker.assert_called_once()
        preview = next(child for child in view.winfo_children() if isinstance(child, tk.Toplevel))
        panel = preview.nametowidget("handoff_preview")
        heading = panel.nametowidget("heading").cget("text")
        result = panel.nametowidget("result")
        text = result.get("1.0", "end")
        self.assertIn("本地库仍缺 3 个精确条目", heading)
        self.assertIn("未导入、未启用", heading)
        self.assertEqual(result.cget("state"), "disabled")
        self.assertIn("studio.good · 版本 1 · 匹配：good.zip", text)
        self.assertIn("studio.missing · 版本 1 · 交接缺少原始 ZIP", text)
        self.assertIn("重复的精确 ZIP（请只保留一份）：copy1.zip、copy2.zip", text)
        self.assertIn("版本或 SHA-256 不匹配：wrong.zip", text)
        self.assertIn("多余 ZIP（预设未选择）：extra.zip", text)
        self.assertIn("无法验证：broken.zip", text)
        self.assertNotIn("outside.zip", text)
        self.assertEqual({file.name: file.read_bytes() for file in folder.iterdir()}, files)
        self.assertEqual(list(library.iterdir()), [])


    @unittest.skipUnless(os.environ.get("MIRA_TEST_TK") == "1", "requires native Tk test display")
    def test_library_visible_single_zip_import_refreshes_without_enabling_or_losing_selection(self):
        import tkinter as tk

        parent = Path(self.enterContext(TemporaryDirectory()))
        library = parent / LIBRARY_NAME
        package = parent / "朋友分享的单个模组.zip"
        source = parent / "manifest.json"
        source.write_text(json.dumps({
            "schema": 1, "id": "studio.loom", "version": 2,
            "default_enabled": False, "provider": "content",
        }), encoding="utf-8")
        payload, desc = validate(source)
        original = archive(payload, desc)
        package.write_bytes(original)

        root = tk.Tk()
        self.addCleanup(root.destroy)
        show_library(root, parent)
        root.update()
        view = next(w for w in root.winfo_children() if isinstance(w, tk.Toplevel))
        button = view.nametowidget("library.import_single_zip")
        listing = view.nametowidget("library.records")
        self.assertTrue(button.winfo_viewable())
        self.assertTrue(button.instate(["!disabled"]))
        self.assertEqual(listing.size(), 0)
        self.assertFalse(library.exists())
        with (patch("tkinter.filedialog.askopenfilename", side_effect=["", str(package), ""]) as chooser,
              patch("tkinter.messagebox.showinfo") as receipt,
              patch("tkinter.messagebox.showerror") as error):
            button.invoke()
            self.assertFalse(library.exists())
            receipt.assert_not_called()
            button.invoke()
            self.assertEqual(chooser.call_args.kwargs["parent"], view)
            self.assertIn("未启用", receipt.call_args.args[1])
            self.assertEqual(listing.size(), 1)
            self.assertIn("studio.loom · 版本 2", listing.get(0))
            self.assertEqual(listing.curselection(), ())
            listing.selection_set(0)
            listing.event_generate("<<ListboxSelect>>")
            root.update()
            button.invoke()
            self.assertEqual(listing.curselection(), (0,))
            receipt.assert_called_once()
            error.assert_not_called()
        self.assertEqual(list(library.iterdir()), [library / (desc["sha256"] + ".json")])
        self.assertEqual((library / (desc["sha256"] + ".json")).read_bytes(), payload)
        self.assertEqual(package.read_bytes(), original)

    @unittest.skipUnless(os.name == "nt" and os.environ.get("MIRA_TEST_TK") == "1",
                         "requires native Windows Tk and local file handles")
    def test_library_removes_only_exact_record_after_windows_confirmation(self):
        import tkinter as tk
        from desktop.mod_import_ui import choose_preset_preview

        parent, library, folder, pins = self._received_pair()
        for index in range(2):
            import_package(folder / f"{index}.zip", library)
        preset = folder / "preset.json"
        before = {p.name: p.read_bytes() for p in folder.iterdir()}
        target = library / (pins["studio.loom"]["sha256"] + ".json")
        other = library / (pins["studio.flax"]["sha256"] + ".json")
        exact, other_bytes = target.read_bytes(), other.read_bytes()
        save = parent / "isolated-player-save.json"
        save.write_text("existing save", encoding="utf-8")
        root = tk.Tk()
        self.addCleanup(root.destroy)
        show_library(root, parent)
        root.update()
        view = next(w for w in root.winfo_children() if isinstance(w, tk.Toplevel))
        listing = view.nametowidget("library.records")
        button = view.nametowidget("library.remove_local_record")
        self.assertTrue(button.winfo_viewable())
        self.assertTrue(button.instate(["disabled"]))
        listing.selection_set(0, "end")
        listing.event_generate("<<ListboxSelect>>")
        root.update()
        self.assertTrue(button.instate(["disabled"]))
        listing.selection_clear(0, "end")
        index = next(i for i, row in enumerate(listing.get(0, "end")) if "studio.loom" in row)
        listing.selection_set(index)
        listing.event_generate("<<ListboxSelect>>")
        root.update()
        self.assertTrue(button.instate(["!disabled"]))

        def cancel_with_rename_attempt(_title, prompt, **_kwargs):
            self.assertIn("引用它的预设会显示缺少", prompt)
            self.assertIn("原始 ZIP 或游戏存档", prompt)
            with self.assertRaises(OSError):
                library.rename(parent / "moved-during-confirmation")
            return False

        with (patch("tkinter.messagebox.askyesno", side_effect=cancel_with_rename_attempt) as confirm,
              patch("tkinter.messagebox.showerror") as error):
            button.invoke()
            confirm.assert_called_once()
            error.assert_not_called()
        self.assertTrue(library.is_dir())
        self.assertEqual(target.read_bytes(), exact)

        target.write_bytes(exact + b" ")
        with (patch("tkinter.messagebox.askyesno") as confirm, patch("tkinter.messagebox.showerror") as error):
            button.invoke()
            confirm.assert_not_called()
            error.assert_called_once()
        self.assertEqual(target.read_bytes(), exact + b" ")
        target.write_bytes(exact)

        with (patch("tkinter.messagebox.askyesno", return_value=True) as confirm,
              patch("tkinter.messagebox.showerror") as error):
            button.invoke()
            confirm.assert_called_once()
            error.assert_not_called()
        root.update()
        self.assertFalse(target.exists())
        self.assertEqual(other.read_bytes(), other_bytes)
        self.assertEqual(listing.size(), 1)
        self.assertIn("studio.flax", listing.get(0))
        self.assertEqual(save.read_text(encoding="utf-8"), "existing save")
        self.assertEqual({p.name: p.read_bytes() for p in folder.iterdir()}, before)
        with patch("tkinter.filedialog.askopenfilename", return_value=str(preset)):
            choose_preset_preview(view, parent)
        root.update()
        preview = next(w for w in view.winfo_children() if isinstance(w, tk.Toplevel))
        self.assertIn("本地库缺少", preview.nametowidget("preset_preview.heading").cget("text"))
        self.assertIn(pins["studio.loom"]["sha256"], preview.nametowidget("preset_preview.result").get("1.0", "end"))

    @unittest.skipUnless(os.environ.get("MIRA_TEST_TK") == "1", "requires native Tk test display")
    def test_library_pasted_exact_reference_selects_only_matching_existing_variant(self):
        import tkinter as tk

        parent = Path(self.enterContext(TemporaryDirectory()))
        library = parent / LIBRARY_NAME
        library.mkdir(mode=0o700)
        digests = {}
        for name, factor in (("studio.shared", 1), ("studio.shared", 2), ("studio.other", 1)):
            source = parent / "fixture.json"
            source.write_text(json.dumps({
                "schema": 1, "id": name, "version": 1, "default_enabled": False,
                "provider": "content", "work_time_factor": factor,
            }), encoding="utf-8")
            payload, descriptor = validate(source)
            package = parent / "fixture.zip"
            package.write_bytes(archive(payload, descriptor))
            import_package(package, library)
            digests[name, factor] = descriptor["sha256"]
        before = {p.name: p.read_bytes() for p in library.iterdir()}
        root = tk.Tk()
        self.addCleanup(root.destroy)
        show_library(root, parent)
        root.update()
        view = next(w for w in root.winfo_children() if isinstance(w, tk.Toplevel))
        listing = view.nametowidget("library.records")
        target = digests["studio.shared", 2]
        other = digests["studio.other", 1]
        indices = {row.split()[0]: i for i, row in enumerate(listing.get(0, "end"))}
        listing.selection_set(indices[other[:12]])
        listing.event_generate("<<ListboxSelect>>")
        root.update()
        root.clipboard_clear()
        root.clipboard_append("不要自动读取剪贴板")
        errors = []

        def review(attempt=0):
            dialog = next((w for w in view.winfo_children() if isinstance(w, tk.Toplevel)), None)
            if not (dialog and dialog.winfo_viewable()) and attempt < 30:
                root.after(50, lambda: review(attempt + 1))
                return
            if dialog is None:
                errors.append(AssertionError("Exact reference dialog did not open"))
                root.destroy()
                return
            try:
                self.assertEqual(dialog.title(), "按版本标识定位本地 MOD")
                self.assertEqual(dialog.entry.get("1.0", "end-1c"), "")
                dialog.entry.insert("1.0", f"id=studio.shared\nversion=1\nsha256={'0' * 64}")
                self.assertFalse(dialog.validate())
                self.assertIn("指纹不同", dialog.error.cget("text"))
                self.assertEqual(listing.curselection(), (indices[other[:12]],))
                dialog.entry.delete("1.0", "end")
                dialog.entry.insert("1.0", f"id=studio.shared\nversion=1\nsha256={target}")
                dialog.ok()
            except Exception as error:
                errors.append(error)
                dialog.cancel()

        root.after(150, review)
        view.nametowidget("library.locate_exact_record").invoke()
        if errors:
            raise errors[0]
        self.assertEqual({listing.get(i).split()[0] for i in listing.curselection()}, {target[:12], other[:12]})
        self.assertEqual(root.clipboard_get(), "不要自动读取剪贴板")
        self.assertIn("没有导入、启用或导出", view.nametowidget("library.status").cget("text"))
        self.assertEqual(set(parent.iterdir()), {source, package, library})
        self.assertEqual({p.name: p.read_bytes() for p in library.iterdir()}, before)

    def _received_pair(self):
        parent = Path(self.enterContext(TemporaryDirectory()))
        library = parent / LIBRARY_NAME
        library.mkdir(mode=0o700)
        folder = parent / "received"
        folder.mkdir()
        pins = {}
        for index, name in enumerate(("studio.loom", "studio.flax")):
            source = parent / "fixture.json"
            source.write_text(json.dumps({"schema": 1, "id": name, "version": 1,
                                          "default_enabled": False, "provider": "content"}))
            payload, record = validate(source)
            (folder / f"{index}.zip").write_bytes(archive(payload, record))
            pins[name] = {"version": 1, "sha256": record["sha256"], "enabled": index == 0}
        (folder / "preset.json").write_text(json.dumps({"schema": 1, "pins": pins}))
        return parent, library, folder, pins

    def _received_dependency_fixture(self, *, required=2, selected=True, remove_member=False):
        from zipfile import ZipFile

        parent = Path(self.enterContext(TemporaryDirectory()))
        folder = parent / "received"
        folder.mkdir()
        library = parent / LIBRARY_NAME
        pins = {}
        for index, (name, deps, enabled) in enumerate(
                (("studio.loom", {"studio.flax": required}, True), ("studio.flax", {}, selected)), 1):
            source = parent / "source.json"
            source.write_text(json.dumps({"schema": 1, "id": name, "version": 1, "default_enabled": False,
                                          "provider": "content", "requires": deps}), encoding="utf-8")
            raw, descriptor = validate(source)
            if not (index == 2 and remove_member):
                (folder / f"mod-{index:02d}.zip").write_bytes(archive(raw, descriptor))
            pins[name] = {"version": 1, "sha256": descriptor["sha256"], "enabled": enabled}
        (folder / "preset.json").write_text(json.dumps({"schema": 1, "pins": pins}), encoding="utf-8")
        single = parent / "received.mira-mod-handoff.zip"
        with ZipFile(single, "w") as outer:
            for member in folder.iterdir():
                outer.writestr(member.name, member.read_bytes())
        return parent, library, folder, single

    def test_complete_handoff_reviews_dependencies_before_importing_without_a_library(self):
        for required, selected, removal, issue in (
                (2, True, False, "依赖版本不匹配"),
                (1, False, False, "缺少启用的依赖"),
                (1, True, True, None)):
            with self.subTest(issue=issue):
                _, library, folder, _ = self._received_dependency_fixture(
                    required=required, selected=selected, remove_member=removal)
                reviewed = inspect_received_handoff(folder, library)
                self.assertFalse(library.exists())
                if issue is None:
                    self.assertEqual(reviewed["issues"], [])
                    self.assertEqual(reviewed["matches"]["studio.flax"], [])
                else:
                    ((kind, detail),) = reviewed["issues"]
                    self.assertEqual(kind, issue)
                    self.assertIn("studio.flax", detail)
                    self.assertIn(f"版本 {required}", detail)

    @unittest.skipUnless(os.environ.get("MIRA_TEST_TK") == "1", "requires native Tk test display")
    def test_complete_received_zip_shows_exact_dependency_problem_before_offering_import(self):
        import tkinter as tk

        parent, library, _, single = self._received_dependency_fixture()
        root = tk.Tk()
        self.addCleanup(root.destroy)
        show_library(root, parent)
        root.update()
        library_window = next(child for child in root.winfo_children() if isinstance(child, tk.Toplevel))
        receive = library_window.nametowidget("library.review_handoff_zip")
        with patch("tkinter.filedialog.askopenfilename", return_value=str(single)):
            for event in ("<Enter>", "<ButtonPress-1>", "<ButtonRelease-1>"):
                receive.event_generate(event, x=8, y=8)
                root.update()
        window = next(child for child in library_window.winfo_children() if isinstance(child, tk.Toplevel))
        panel = window.nametowidget("handoff_preview")
        self.assertNotIn("import_matches", panel.children)
        self.assertNotIn("交接 ZIP 齐全", panel.nametowidget("heading").cget("text"))
        detail = panel.nametowidget("result").get("1.0", "end")
        self.assertIn("studio.loom 需要 studio.flax 版本 2，预设选的是版本 1", detail)
        self.assertIn("索取修正后的完整交接", detail)
        self.assertFalse(library.exists())

    def test_received_handoff_rechecks_preview_before_any_write(self):
        _, library, folder, pins = self._received_pair()
        reviewed = inspect_received_handoff(folder, library)
        with self.assertRaises(ValueError):
            import_received_handoff(folder, library, reviewed)
        (folder / "1.zip").write_bytes(b"changed after preview")
        with self.assertRaises(ValueError):
            import_received_handoff(folder, library, reviewed, confirmed=True)
        self.assertEqual(list(library.iterdir()), [])

    @unittest.skipUnless(os.environ.get("MIRA_TEST_TK") == "1", "requires native Tk test display")
    def test_library_received_zip_wrong_version_uses_explicit_local_fingerprint_and_saves_derivative(self):
        import tkinter as tk

        parent, library, folder, single = self._received_dependency_fixture()
        library.mkdir(mode=0o700)
        import_package(folder / "mod-01.zip", library)
        variants = []
        for factor in (1, 2):
            source = parent / "local.json"
            source.write_text(json.dumps({"schema": 1, "id": "studio.flax", "version": 2, "default_enabled": False,
                                          "provider": "content", "work_time_factor": factor}), encoding="utf-8")
            raw, descriptor = validate(source)
            package = parent / f"local-{factor}.zip"
            package.write_bytes(archive(raw, descriptor))
            import_package(package, library)
            variants.append(descriptor["sha256"])
        before = {item.name: item.read_bytes() for item in library.iterdir()}
        received_preset = (folder / "preset.json").read_bytes()
        received_zip = single.read_bytes()
        root = tk.Tk()
        self.addCleanup(root.destroy)
        show_library(root, parent)
        root.update()
        library_window = next(child for child in root.winfo_children() if isinstance(child, tk.Toplevel))
        with patch("tkinter.filedialog.askopenfilename", return_value=str(single)):
            library_window.nametowidget("library.review_handoff_zip").invoke()
            root.update()
        receipt = next(child for child in library_window.winfo_children() if isinstance(child, tk.Toplevel))
        panel = receipt.nametowidget("handoff_preview")
        self.assertNotIn("import_matches", panel.children)
        self.assertNotIn("save_received_preset", panel.children)
        destination = parent / "derivative.json"
        errors = []

        def choose(attempt=0):
            dialog = next((child for child in receipt.winfo_children()
                           if isinstance(child, tk.Toplevel) and hasattr(child, "versions")), None)
            if dialog is None:
                if attempt < 20:
                    root.after(30, lambda: choose(attempt + 1))
                else:
                    errors.append(AssertionError("dependency variant chooser did not open"))
                    receipt.destroy()
                return
            try:
                self.assertEqual(dialog.versions.curselection(), ())
                self.assertFalse(dialog.validate())
                self.assertEqual([row.split("：")[-1] for row in dialog.versions.get(0, "end")], sorted(variants))
                dialog.versions.selection_set(1)
                dialog.ok()
            except Exception as error:
                errors.append(error)
                dialog.cancel()

        root.after(60, choose)
        with patch("tkinter.filedialog.asksaveasfilename", return_value=str(destination)):
            panel.nametowidget("repair_local_dependency").invoke()
        if errors:
            raise errors[0]
        original_data = json.loads(received_preset)
        derived = json.loads(destination.read_bytes())
        self.assertEqual(derived["pins"]["studio.loom"], original_data["pins"]["studio.loom"])
        self.assertEqual(derived["pins"]["studio.flax"],
                         {"version": 2, "sha256": sorted(variants)[1], "enabled": True})
        self.assertEqual((folder / "preset.json").read_bytes(), received_preset)
        self.assertEqual(single.read_bytes(), received_zip)
        self.assertEqual({item.name: item.read_bytes() for item in library.iterdir()}, before)

    def test_received_handoff_preserves_existing_records_and_source_bytes(self):
        _, library, folder, pins = self._received_pair()
        import_package(folder / "0.zip", library)
        existing = library / (pins["studio.loom"]["sha256"] + ".json")
        inode = existing.stat().st_ino
        contents = {file.name: file.read_bytes() for file in folder.iterdir()}
        reviewed = inspect_received_handoff(folder, library)
        self.assertEqual(import_received_handoff(folder, library, reviewed, confirmed=True), 1)
        self.assertEqual(existing.stat().st_ino, inode)
        self.assertEqual(set(file.name for file in library.iterdir()),
                         {pin["sha256"] + ".json" for pin in pins.values()})
        self.assertEqual({file.name: file.read_bytes() for file in folder.iterdir()}, contents)
        plan = review_library_preset(library, folder / "preset.json")["plan"]
        self.assertEqual([item["id"] for item in plan["ordered"]], ["studio.loom"])
        self.assertEqual(plan["disabled"], ["studio.flax"])

    @unittest.skipUnless(os.environ.get("MIRA_TEST_TK") == "1", "requires native Tk test display")
    def test_library_explicitly_imports_received_matches_without_enabling(self):
        import tkinter as tk

        parent, library, folder, pins = self._received_pair()
        root = tk.Tk()
        self.addCleanup(root.destroy)
        show_library(root, parent)
        root.update()
        view = next(child for child in root.winfo_children() if isinstance(child, tk.Toplevel))
        with patch("tkinter.filedialog.askdirectory", return_value=str(folder)):
            view.nametowidget("library.review_handoff").invoke()
        window = next(child for child in view.winfo_children() if isinstance(child, tk.Toplevel))
        panel = window.nametowidget("handoff_preview")
        action = panel.nametowidget("import_matches")
        self.assertEqual(list(library.iterdir()), [])
        with patch("tkinter.messagebox.askyesno", return_value=False):
            action.invoke()
        self.assertEqual(list(library.iterdir()), [])
        with patch("tkinter.messagebox.askyesno", return_value=True), \
             patch("tkinter.messagebox.showerror") as error:
            action.invoke()
        error.assert_not_called()
        self.assertIn("已导入 2 项", panel.nametowidget("heading").cget("text"))
        self.assertIn("未启用", panel.nametowidget("heading").cget("text"))
        self.assertEqual(str(action.cget("state")), "disabled")
        self.assertEqual(view.nametowidget("library.records").size(), 2)
        self.assertEqual(set(file.name for file in library.iterdir()),
                         {pin["sha256"] + ".json" for pin in pins.values()})


    @unittest.skipUnless(os.environ.get("MIRA_TEST_TK") == "1", "requires native Tk test display")
    def test_library_handoff_refresh_preserves_exact_prior_multiselection(self):
        import tkinter as tk

        from desktop.mod_import_ui import read_library

        parent, library, folder, received = self._received_pair()
        before = set()
        for name in ("aaa.keep", "zzz.keep"):
            manifest = parent / "one.json"
            manifest.write_text(json.dumps({
                "schema": 1, "id": name, "version": 1, "provider": "content", "default_enabled": False,
            }), encoding="utf-8")
            payload, entry = validate(manifest)
            archive_file = parent / "one.zip"
            archive_file.write_bytes(archive(payload, entry))
            imported = import_package(archive_file, library)
            before.add((name, imported["version"], imported["sha256"]))

        root = tk.Tk()
        self.addCleanup(root.destroy)
        show_library(root, parent)
        root.update()
        view = next(child for child in root.winfo_children() if isinstance(child, tk.Toplevel))
        listing = view.nametowidget("library.records")
        self.assertEqual(listing.size(), 2)
        listing.selection_set(0, "end")
        listing.event_generate("<<ListboxSelect>>")
        root.update()
        with (patch("tkinter.filedialog.askdirectory", return_value=str(folder)),
              patch("tkinter.messagebox.askyesno", return_value=True) as confirm,
              patch("subprocess.Popen") as launch):
            view.nametowidget("library.review_handoff").invoke()
            root.update()
            window = next(child for child in view.winfo_children() if isinstance(child, tk.Toplevel))
            panel = window.nametowidget("handoff_preview")
            self.assertIn("本地库仍缺 2 个精确条目", panel.nametowidget("heading").cget("text"))
            self.assertEqual(listing.curselection(), (0, 1))
            panel.nametowidget("import_matches").invoke()
            self.assertIn("未启用", panel.nametowidget("heading").cget("text"))
            confirm.assert_called_once()
            panel.nametowidget("close_handoff").invoke()
            root.update()
            launch.assert_not_called()
        self.assertEqual(listing.size(), 4)
        self.assertEqual(listing.curselection(), (0, 3))  # Incoming IDs sort between the two selections.
        actual, _, _ = read_library(parent)
        selected = {actual[index] for index in listing.curselection()}
        self.assertEqual(selected, before)  # Complete digests, not matching row numbers or abbreviations.
        self.assertTrue({pin["sha256"] for pin in received.values()}.isdisjoint(
            {digest for _, _, digest in selected}
        ))
        self.assertTrue(view.nametowidget("library.actions.export_preset").instate(["!disabled"]))

    @unittest.skipUnless(os.environ.get("MIRA_TEST_TK") == "1", "requires native Tk test display")
    def test_library_first_received_handoff_creates_private_library_only_on_confirmation(self):
        import tkinter as tk

        parent, library, folder, pins = self._received_pair()
        library.rmdir()  # An opt-in private parent exists, but no recipient vault or prior import.
        root = tk.Tk()
        self.addCleanup(root.destroy)
        show_library(root, parent)
        root.update()
        view = next(child for child in root.winfo_children() if isinstance(child, tk.Toplevel))
        with patch("tkinter.filedialog.askdirectory", return_value=str(folder)):
            view.nametowidget("library.review_handoff").invoke()
        window = next(child for child in view.winfo_children() if isinstance(child, tk.Toplevel))
        panel = window.nametowidget("handoff_preview")
        action = panel.nametowidget("import_matches")
        close = panel.nametowidget("close_handoff")
        self.assertEqual(close.cget("text"), "关闭")
        self.assertFalse(library.exists())
        with patch("tkinter.messagebox.askyesno", return_value=False) as prompt:
            action.invoke()
        self.assertIn("新建本地 MOD 库", prompt.call_args.args[1])
        self.assertFalse(library.exists())
        archive = folder / "0.zip"
        original = archive.read_bytes()
        archive.write_bytes(b"invalid after review")
        with patch("tkinter.messagebox.askyesno", return_value=True), \
             patch("tkinter.messagebox.showerror") as error:
            action.invoke()
        error.assert_called_once()
        self.assertFalse(library.exists())
        archive.write_bytes(original)
        with patch("tkinter.messagebox.askyesno", return_value=True), \
             patch("tkinter.messagebox.showerror") as error:
            action.invoke()
        error.assert_not_called()
        self.assertIn("已导入 2 项", panel.nametowidget("heading").cget("text"))
        heading = panel.nametowidget("heading").cget("text")
        self.assertIn(str(library), heading)
        self.assertIn("可另存作者的精确版本与启停", heading)
        copy_exact = panel.nametowidget("save_received_preset")
        self.assertEqual(copy_exact.cget("text"), "另存交接预设…")
        self.assertTrue(copy_exact.instate(["!disabled"]))
        self.assertIn("未启用", heading)
        self.assertEqual(close.cget("text"), "返回本地 MOD 库")
        close.invoke()
        root.update()
        self.assertFalse(window.winfo_exists())
        listing = view.nametowidget("library.records")
        self.assertTrue(listing.winfo_viewable())
        self.assertEqual(listing.size(), 2)
        self.assertEqual(listing.curselection(), ())
        export = view.nametowidget("library.actions.export_preset")
        self.assertTrue(export.instate(["disabled"]))
        loom = next(index for index, row in enumerate(listing.get(0, "end")) if "studio.loom" in row)
        listing.selection_set(loom)
        listing.event_generate("<<ListboxSelect>>")
        root.update()
        destination = parent / "我的预设.json"
        with patch("tkinter.filedialog.asksaveasfilename", return_value=str(destination)):
            export.invoke()
        self.assertEqual(json.loads(destination.read_bytes()), {"schema": 1, "pins": {"studio.loom": pins["studio.loom"]}})
        self.assertIn("未启用", view.nametowidget("library.status").cget("text"))
        self.assertEqual(set(file.name for file in library.iterdir()),
                         {pin["sha256"] + ".json" for pin in pins.values()})

    @unittest.skipUnless(os.environ.get("MIRA_TEST_TK") == "1", "requires native Tk test display")
    def test_library_restores_only_confirmed_exact_missing_zip_and_reopens_preset(self):
        import tkinter as tk
        from zipfile import ZipFile

        if os.name != "nt":
            self.skipTest("requires Windows atomic no-replace publication")
        parent, library, folder, pins = self._received_pair()
        library.rmdir()
        preset = folder / "preset.json"
        zip0, zip1 = folder / "0.zip", folder / "1.zip"
        initial = {file: file.read_bytes() for file in folder.iterdir()}
        wrong_manifest = parent / "wrong.json"
        wrong_manifest.write_text(json.dumps({
            "schema": 1, "id": "studio.loom", "version": 1, "default_enabled": False,
            "provider": "content", "work_time_factor": 2,
        }), encoding="utf-8")
        payload, descriptor = validate(wrong_manifest)
        wrong = parent / "wrong.zip"
        wrong.write_bytes(archive(payload, descriptor))
        extra = parent / "extra.zip"
        extra.write_bytes(initial[zip0])
        with ZipFile(extra, "a") as handle:
            handle.writestr("unlisted.json", "{}")
        save = parent / "isolated-game-save"
        save.write_bytes(b"do not change")
        root = tk.Tk()
        self.addCleanup(root.destroy)
        show_library(root, parent)
        root.update()
        view = next(w for w in root.winfo_children() if isinstance(w, tk.Toplevel))
        listing = view.nametowidget("library.records")
        with patch("tkinter.filedialog.askopenfilename", return_value=str(preset)):
            view.nametowidget("library.actions.open_preset").invoke()

        def preview():
            root.update()
            return next(w for w in view.winfo_children() if isinstance(w, tk.Toplevel))

        with (patch("tkinter.filedialog.askopenfilename", side_effect=[str(wrong), str(extra), str(zip0)]),
              patch("tkinter.messagebox.askyesno", return_value=False) as confirm,
              patch("tkinter.messagebox.showerror") as error):
            action = preview().nametowidget("preset_preview.actions.restore_missing")
            self.assertTrue(action.winfo_viewable())
            action.invoke()
            action.invoke()
            self.assertEqual(error.call_count, 2)
            confirm.assert_not_called()
            self.assertFalse(library.exists())
            action.invoke()
            confirm.assert_called_once()
            self.assertIn(pins["studio.loom"]["sha256"], confirm.call_args.args[1])
            self.assertFalse(library.exists())
            self.assertEqual(listing.size(), 0)

        def changed_after_approval(*_args, **_kwargs):
            # The ZIP still parses with the same manifest after this trailing
            # change; the original archive byte identity must still be checked.
            zip0.write_bytes(initial[zip0] + b"changed since approval")
            return True

        with (patch("tkinter.filedialog.askopenfilename", return_value=str(zip0)),
              patch("tkinter.messagebox.askyesno", side_effect=changed_after_approval),
              patch("tkinter.messagebox.showerror") as error):
            preview().nametowidget("preset_preview.actions.restore_missing").invoke()
            error.assert_called_once()
        self.assertFalse(library.exists())
        zip0.write_bytes(initial[zip0])

        with (patch("tkinter.filedialog.askopenfilename", side_effect=[str(zip0), str(zip1)]) as picker,
              patch("tkinter.messagebox.askyesno", return_value=True) as confirm,
              patch("tkinter.messagebox.showerror") as error):
            first_view = preview()
            first_view.nametowidget("preset_preview.actions.restore_missing").invoke()
            reopened = preview()
            self.assertIsNot(reopened, first_view)
            text = reopened.nametowidget("preset_preview.result").get("1.0", "end")
            self.assertIn("studio.flax", text)
            self.assertNotIn("studio.loom", text)
            self.assertEqual(listing.size(), 1)
            self.assertEqual({file.name for file in library.iterdir()}, {pins["studio.loom"]["sha256"] + ".json"})
            reopened.nametowidget("preset_preview.actions.restore_missing").invoke()
            ready = preview()
            self.assertIn("校验通过", ready.nametowidget("preset_preview.heading").cget("text"))
            self.assertIn("未加入预览顺序：studio.flax", ready.nametowidget("preset_preview.result").get("1.0", "end"))
            self.assertEqual(listing.size(), 2)
            self.assertEqual(listing.curselection(), ())
            self.assertEqual(picker.call_count, 2)  # Never reask for the already open preset.
            self.assertEqual(confirm.call_count, 2)
            error.assert_not_called()
        self.assertEqual({file.name for file in library.iterdir()}, {p["sha256"] + ".json" for p in pins.values()})
        self.assertEqual({file: file.read_bytes() for file in folder.iterdir()}, initial)
        self.assertEqual(save.read_bytes(), b"do not change")

    @unittest.skipUnless(os.environ.get("MIRA_TEST_TK") == "1", "requires native Tk test display")
    def test_library_preset_copies_all_missing_exact_references_only_after_click(self):
        import tkinter as tk
        from desktop.mod_import_ui import choose_preset_preview

        parent, library, folder, pins = self._received_pair()
        preset = folder / "preset.json"
        before = {p.name: p.read_bytes() for p in folder.iterdir()}
        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.update()

        def open_preview():
            with patch("tkinter.filedialog.askopenfilename", return_value=str(preset)):
                choose_preset_preview(root, parent)
            root.update()
            win = next(w for w in root.winfo_children() if isinstance(w, tk.Toplevel))
            return win, win.nametowidget("preset_preview")

        def references(names):
            return "\n\n".join(f"{name} · 版本 {pins[name]['version']}\n清单 SHA-256：{pins[name]['sha256']}"
                                for name in sorted(names))

        root.clipboard_clear()
        root.clipboard_append("原剪贴板")
        preview, panel = open_preview()
        self.assertEqual(root.clipboard_get(), "原剪贴板")
        copy = panel.nametowidget("actions.copy_missing")
        self.assertTrue(copy.winfo_viewable())
        copy.invoke()
        self.assertEqual(root.clipboard_get(), references(pins))
        self.assertIn("已复制 2 个", panel.nametowidget("copy_missing_status").cget("text"))
        self.assertEqual(list(library.iterdir()), [])
        preview.destroy()

        import_package(folder / "0.zip", library)
        preview, panel = open_preview()
        panel.nametowidget("actions.copy_missing").invoke()
        self.assertEqual(root.clipboard_get(), references(["studio.flax"]))
        self.assertNotIn(str(parent), root.clipboard_get())
        preview.destroy()

        import_package(folder / "1.zip", library)
        vault_before = {p.name: p.read_bytes() for p in library.iterdir()}
        root.clipboard_clear()
        root.clipboard_append("齐全后不要覆盖")
        _, panel = open_preview()
        with self.assertRaises(KeyError):
            panel.nametowidget("actions.copy_missing")
        self.assertEqual(root.clipboard_get(), "齐全后不要覆盖")
        self.assertEqual({p.name: p.read_bytes() for p in library.iterdir()}, vault_before)
        self.assertEqual({p.name: p.read_bytes() for p in folder.iterdir()}, before)

    @unittest.skipUnless(os.environ.get("MIRA_TEST_TK") == "1", "requires native Tk test display")
    def test_library_all_disabled_preset_exports_exact_originals_with_existing_rights_gate(self):
        import tkinter as tk

        from desktop.mod_import_ui import show_preset_preview

        parent = Path(self.enterContext(TemporaryDirectory()))
        library = parent / LIBRARY_NAME
        output = parent / "本地交接"
        recipient = parent / "另一位玩家的库"
        for directory in (library, output, recipient):
            directory.mkdir(mode=0o700)
        packages = []
        for factor in (1, 2):
            manifest = parent / "source.json"
            manifest.write_text(json.dumps({
                "schema": 1, "id": "maker.inactive", "version": 4, "provider": "content",
                "default_enabled": False, "work_time_factor": factor,
            }), encoding="utf-8")
            payload, descriptor = validate(manifest)
            package = parent / f"农作物-{factor}.zip"
            package.write_bytes(archive(payload, descriptor))
            packages.append((package, descriptor["sha256"]))
        original, digest = packages[0]
        wrong, _ = packages[1]
        import_package(original, library)
        preset = parent / "全部停用.json"
        pin = {"version": 4, "sha256": digest, "enabled": False}
        preset.write_text(json.dumps({"schema": 1, "pins": {"maker.inactive": pin}}, indent=2), encoding="utf-8")
        local = {path: path.read_bytes() for path in (preset, original, wrong, *library.iterdir())}
        root = tk.Tk()
        self.addCleanup(root.destroy)
        show_preset_preview(root, parent, preset)
        root.update()
        preview = next(w for w in root.winfo_children() if isinstance(w, tk.Toplevel))
        handoff = preview.nametowidget("preset_preview.actions.handoff")
        self.assertTrue(handoff.winfo_viewable())

        with (patch("tkinter.messagebox.askyesno", return_value=False) as allowed,
              patch("tkinter.filedialog.askopenfilenames", return_value=()) as choose_packages,
              patch("tkinter.filedialog.askdirectory", return_value=str(output)) as choose_destination,
              patch("tkinter.messagebox.showerror") as error,
              patch("tkinter.messagebox.showinfo") as info,
              patch("subprocess.Popen") as launch):
            handoff.invoke()
            self.assertEqual(allowed.call_args.args[0], "确认有权分享")
            choose_packages.assert_not_called()
            choose_destination.assert_not_called()
            self.assertEqual(list(output.iterdir()), [])

            allowed.return_value = True
            handoff.invoke()
            choose_destination.assert_not_called()
            self.assertEqual(list(output.iterdir()), [])
            choose_packages.return_value = (str(wrong),)
            handoff.invoke()
            self.assertIn("SHA-256 不匹配", error.call_args.args[1])
            self.assertEqual(list(output.iterdir()), [])

            marker = output / "keep.txt"
            marker.write_bytes(b"must stay untouched")
            choose_packages.return_value = (str(original),)
            handoff.invoke()
            self.assertIn("空文件夹", error.call_args.args[1])
            self.assertEqual({f.name: f.read_bytes() for f in output.iterdir()}, {"keep.txt": b"must stay untouched"})
            marker.unlink()

            handoff.invoke()
            info.assert_called_once()
            self.assertIn("未上传、未启用", info.call_args.args[1])
            launch.assert_not_called()

        self.assertEqual({p.name: p.read_bytes() for p in output.iterdir()}, {
            "preset.json": local[preset], original.name: local[original],
        })
        incoming = inspect_received_handoff(output, recipient)
        self.assertEqual(incoming["pins"], {"maker.inactive": pin})
        self.assertEqual(import_received_handoff(output, recipient, incoming, confirmed=True), 1)
        received = review_library_preset(recipient, output / "preset.json")["plan"]
        self.assertEqual(received, {"schema": 1, "ordered": [], "disabled": ["maker.inactive"]})
        self.assertEqual({path: path.read_bytes() for path in local}, local)

    @unittest.skipUnless(os.environ.get("MIRA_TEST_TK") == "1", "requires native Tk test display")
    def test_library_all_disabled_preset_can_inspect_exact_content_without_loading(self):
        import tkinter as tk

        from desktop.mod_import_ui import show_preset_preview

        parent = Path(self.enterContext(TemporaryDirectory()))
        library = parent / LIBRARY_NAME
        library.mkdir(mode=0o700)
        manifest = parent / "source.json"
        manifest.write_text(json.dumps({
            "schema": 1, "id": "maker.disabled", "version": 3, "default_enabled": False,
            "provider": "content", "requires": {"maker.missing": 5},
            "plants": [{"private_runtime_value": "do not display"}],
        }), encoding="utf-8")
        payload, entry = validate(manifest)
        package = parent / "source.zip"
        package.write_bytes(archive(payload, entry))
        import_package(package, library)
        preset = parent / "收到的只含停用记录.json"
        preset.write_text(json.dumps({"schema": 1, "pins": {"maker.disabled": {
            "version": 3, "sha256": entry["sha256"], "enabled": False,
        }}}), encoding="utf-8")
        before = {file: file.read_bytes() for file in (preset, *library.iterdir())}
        self.assertEqual(review_library_preset(library, preset)["plan"], {
            "schema": 1, "ordered": [], "disabled": ["maker.disabled"],
        })
        root = tk.Tk()
        self.addCleanup(root.destroy)
        with patch("subprocess.Popen") as launch:
            show_preset_preview(root, parent, preset)
            root.update()
            preview = next(w for w in root.winfo_children() if isinstance(w, tk.Toplevel))
            actions = preview.nametowidget("preset_preview.actions")
            self.assertTrue(actions.nametowidget("handoff").instate(["!disabled"]))
            button = actions.nametowidget("show_contents")
            self.assertTrue(button.winfo_viewable())
            button.invoke()
            root.update()
            content = next(w for w in preview.winfo_children() if isinstance(w, tk.Toplevel))
            rows = content.nametowidget("preset_contents.result").get("1.0", "end")
            self.assertIn("已停用（不会加载） · maker.disabled · 版本 3", rows)
            self.assertIn(entry["sha256"], rows)
            self.assertIn("植物 1 项", rows)
            self.assertIn("声明依赖：maker.missing 版本 5", rows)
            self.assertNotIn("private_runtime_value", rows)
            self.assertNotIn(str(parent), rows)
            launch.assert_not_called()
        self.assertEqual({file: file.read_bytes() for file in before}, before)
        self.assertEqual(set(library.iterdir()), set(before) - {preset})

    @unittest.skipUnless(os.environ.get("MIRA_TEST_TK") == "1", "requires native Tk test display")
    def test_library_ready_preset_shows_verified_content_types_without_loading_data(self):
        import tkinter as tk
        from desktop.mod_import_ui import choose_preset_preview

        parent = Path(self.enterContext(TemporaryDirectory()))
        library = parent / LIBRARY_NAME
        library.mkdir(mode=0o700)
        pins = {}
        for name, section, deps in (
            ("studio.flax", {"plants": [{"private_label": "do not display nested content"}]}, {}),
            ("studio.loom", {"recipes": [{}, {}], "assembly_selection": {"fog": None}}, {"studio.flax": 1}),
            ("studio.token", {"items": [{"name": "do not display item"}]}, {}),
            ("studio.cabinet", {"buildings": [{"name": "do not display building"}, {}]}, {"studio.token": 1}),
        ):
            manifest = parent / "author-private-name.json"
            manifest.write_text(json.dumps({
                "schema": 1, "id": name, "version": 1, "default_enabled": False, "provider": "content",
                "requires": deps, **section,
            }), encoding="utf-8")
            payload, desc = validate(manifest)
            package = parent / "author-private-package.zip"
            package.write_bytes(archive(payload, desc))
            import_package(package, library)
            pins[name] = {"version": 1, "sha256": desc["sha256"], "enabled": True}
        preset = parent / "收到的预设.json"
        preset.write_text(json.dumps({"schema": 1, "pins": pins}), encoding="utf-8")
        existing = {path: path.read_bytes() for path in library.iterdir()}
        root = tk.Tk()
        self.addCleanup(root.destroy)
        with patch("tkinter.filedialog.askopenfilename", return_value=str(preset)):
            choose_preset_preview(root, parent)
        root.update()
        preview = next(w for w in root.winfo_children() if isinstance(w, tk.Toplevel))
        button = preview.nametowidget("preset_preview.actions.show_contents")
        self.assertTrue(button.winfo_viewable())
        button.invoke()
        root.update()
        contents = next(w for w in preview.winfo_children() if isinstance(w, tk.Toplevel))
        panel = contents.nametowidget("preset_contents")
        report = panel.nametowidget("result").get("1.0", "end")
        self.assertLess(report.index("studio.flax"), report.index("studio.loom"))
        self.assertIn("植物 1 项", report)
        self.assertIn("配方 2 项；声明了组装选项", report)
        self.assertIn("studio.token · 版本 1\n声明内容：物品 1 项\n声明依赖：无", report)
        self.assertIn("studio.cabinet · 版本 1\n声明内容：建筑 2 项\n声明依赖：studio.token 版本 1", report)
        self.assertIn("不代表游戏一定支持", panel.nametowidget("heading").cget("text"))
        self.assertIn("声明依赖：studio.flax 版本 1", report)
        self.assertNotIn("do not display", report)
        self.assertNotIn(str(parent), report)
        self.assertIn("未启用", panel.nametowidget("heading").cget("text"))
        self.assertEqual({path: path.read_bytes() for path in library.iterdir()}, existing)
        contents.destroy()
        tampered = next(iter(existing))
        tampered.write_bytes(existing[tampered] + b" ")
        with patch("tkinter.messagebox.showerror") as error:
            button.invoke()
        error.assert_called_once()
        self.assertEqual(preview.winfo_children(), [preview.nametowidget("preset_preview")])

    @unittest.skipUnless(os.environ.get("MIRA_TEST_TK") == "1", "requires native Tk test display")
    def test_library_compares_two_exact_preset_files_without_a_local_vault(self):
        import tkinter as tk
        from desktop.mod_import_ui import choose_preset_preview

        parent = Path(self.enterContext(TemporaryDirectory()))
        current, other, invalid = (parent / name for name in ("我的预设.json", "朋友的更新.json", "bad.json"))

        def pin(version, char, enabled):
            return {"version": version, "sha256": char * 64, "enabled": enabled}

        before = {"maker.changed": pin(1, "1", True), "maker.removed": pin(2, "2", True),
                  "maker.version": pin(1, "4", True)}
        after = {"maker.changed": pin(1, "a", False), "maker.added": pin(3, "3", True),
                 "maker.version": pin(2, "5", True)}
        current.write_text(json.dumps({"schema": 1, "pins": before}), encoding="utf-8")
        other.write_text(json.dumps({"schema": 1, "pins": after}), encoding="utf-8")
        invalid.write_text(json.dumps({"schema": 2, "pins": after}), encoding="utf-8")
        original = {p: p.read_bytes() for p in (current, other, invalid)}
        root = tk.Tk()
        self.addCleanup(root.destroy)
        with patch("tkinter.filedialog.askopenfilename", return_value=str(current)):
            choose_preset_preview(root, parent)
        root.update()
        preview = next(w for w in root.winfo_children() if isinstance(w, tk.Toplevel))
        compare = preview.nametowidget("preset_preview.actions.compare_preset")
        self.assertTrue(compare.winfo_viewable())
        self.assertFalse((parent / LIBRARY_NAME).exists())
        with (patch("tkinter.filedialog.askopenfilename", side_effect=["", str(invalid), str(other)]),
              patch("tkinter.messagebox.showerror") as error):
            compare.invoke()
            error.assert_not_called()
            self.assertFalse(any(isinstance(w, tk.Toplevel) for w in preview.winfo_children()))
            compare.invoke()
            error.assert_called_once()
            self.assertFalse(any(isinstance(w, tk.Toplevel) for w in preview.winfo_children()))
            compare.invoke()
        root.update()
        comparison = next(w for w in preview.winfo_children() if isinstance(w, tk.Toplevel))
        panel = comparison.nametowidget("preset_comparison")
        report = panel.nametowidget("result").get("1.0", "end")
        self.assertIn("新增：maker.added", report)
        self.assertIn("移除：maker.removed", report)
        self.assertIn("变更：maker.changed（同版本指纹不同、启停变化）", report)
        self.assertIn("变更：maker.version（版本变化、指纹变化）", report)
        self.assertIn(before["maker.changed"]["sha256"], report)
        self.assertIn(after["maker.changed"]["sha256"], report)
        self.assertNotIn(str(parent), report)
        self.assertNotIn(other.name, report)
        self.assertIn("不代表可信", panel.nametowidget("heading").cget("text"))
        self.assertFalse((parent / LIBRARY_NAME).exists())
        self.assertEqual({p: p.read_bytes() for p in parent.iterdir()}, original)
