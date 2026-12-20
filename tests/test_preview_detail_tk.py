"""Opt-in real Tk regression: DISPLAY=... MIRA_TEST_TK=1 python -m unittest discover -s tests."""
import gc
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from desktop.app import make_window


@unittest.skipUnless(os.environ.get("MIRA_TEST_TK") == "1", "requires a real Tk display")
class PreviewDetailTkTests(unittest.TestCase):
    def setUp(self):
        # The grouped fixture tests create multiple Tk interpreters and true
        # background fixture workers. Collect abandoned Tcl-backed cycles only
        # on the thread that owns these windows, never during worker allocation.
        was_enabled = gc.isenabled()
        gc.disable()
        self.addCleanup(self._restore_gc, was_enabled)
        gc.collect()

    @staticmethod
    def _restore_gc(was_enabled):
        try:
            gc.collect()
        finally:
            if was_enabled:
                gc.enable()

    @staticmethod
    def _close_window(root):
        # Cancel the timer, not its Python Tcl command: a timer can be owned
        # by a child frame. Its owner still needs to delete its command while
        # destroying widgets, otherwise it can be deleted twice.
        for callback in root.tk.splitlist(root.tk.call("after", "info")):
            root.tk.call("after", "cancel", callback)
        root.destroy()

    @unittest.skipUnless(os.name == "nt", "Windows preview startup wiring")
    def test_standard_windows_footer_has_independent_help_and_mod_hit_areas(self):
        from unittest.mock import Mock

        prepare = Mock(side_effect=AssertionError("cancelling the prompt must not create a MOD directory"))
        rows = [{"app_id": "unbroken-frontier", "channel": "preview"}]
        root, listing, title, _ = make_window(rows, prepare_private_mod_parent=prepare)
        try:
            root.geometry("545x400")
            root.update()
            shell = listing.master
            mod = shell.nametowidget("open_installed_mod_library")
            help_button = shell.nametowidget("preview_help")

            def bounds(widget):
                x, y = widget.winfo_rootx(), widget.winfo_rooty()
                return x, y, x + widget.winfo_width(), y + widget.winfo_height()

            def hit(widget):
                x, y, right, bottom = bounds(widget)
                return root.winfo_containing((x + right) // 2, (y + bottom) // 2)

            def click(widget):
                x, y = widget.winfo_width() // 2, widget.winfo_height() // 2
                widget.event_generate("<Enter>", x=x, y=y)
                widget.event_generate("<ButtonPress-1>", x=x, y=y)
                root.update()
                widget.event_generate("<ButtonRelease-1>", x=x, y=y)
                root.update()

            a, b = bounds(mod), bounds(help_button)
            print(f"MIRA_STANDARD_FOOTER mod={a} help={b} mod_hit={hit(mod)} help_hit={hit(help_button)}")
            self.assertTrue(mod.winfo_viewable() and help_button.winfo_viewable())
            self.assertTrue(a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])
            self.assertIs(hit(mod), mod)
            self.assertIs(hit(help_button), help_button)
            with patch("tkinter.messagebox.askokcancel", return_value=False) as confirm:
                click(mod)
                confirm.assert_called_once()
                self.assertIn("MOD", confirm.call_args.args[0])
                self.assertEqual(title.get(), "Unbroken Frontier")
                click(help_button)
                self.assertEqual(title.get(), "预览说明")
                confirm.assert_called_once()
                click(help_button)
                self.assertEqual(title.get(), "Unbroken Frontier")
            prepare.assert_not_called()
        finally:
            self._close_window(root)

    @unittest.skipUnless(os.name == "nt", "Windows standard startup selection")
    def test_default_windows_startup_selects_bundled_preview_only_when_available(self):
        from hashlib import sha256
        from importlib.util import module_from_spec, spec_from_file_location
        from tkinter import Tk
        from unittest.mock import Mock

        from desktop import app

        repo = Path(__file__).resolve().parents[1]
        catalog = repo / "fixtures" / "preview"
        spec = spec_from_file_location("mira_preview_fixture_entry", repo / "packaging/windows/entrypoint.py")
        entry = module_from_spec(spec)
        spec.loader.exec_module(entry)
        with TemporaryDirectory() as work:
            profile = Path(work) / "isolated-fixture-store"
            fixture_files = Path(work) / "fixtures/platform-check-preview"
            pins = {}
            for slot in ("A", "B"):
                payload = fixture_files / slot / "platform-check.exe"
                payload.parent.mkdir(parents=True)
                payload.write_bytes(slot.encode())
                pins[slot] = sha256(slot.encode()).hexdigest()
            with patch("platform_core.fixture_install.PINS", {"Windows": pins}):
                bundle = entry.bundled_fixture(Path(work))
                self.assertEqual(bundle, fixture_files)
                (bundle / "B" / "platform-check.exe").write_bytes(b"changed")
                invalid = entry.bundled_fixture(Path(work))
                self.assertIsNone(invalid)
                (bundle / "B" / "platform-check.exe").write_bytes(b"B")
            cases = (
                ("packaged-default", [], {"default_fixture_dir": bundle}, "Platform Check"),
                ("explicit-catalog", ["--catalog", str(catalog)], {"default_fixture_dir": bundle},
                 "Unbroken Frontier"),
                ("manual-fixture", ["--platform-check-dir", str(bundle)], {"default_fixture_dir": bundle},
                 "Unbroken Frontier"),
                ("missing-bundle", [], {"default_fixture_dir": invalid, "default_fixture_unavailable": True},
                 "Unbroken Frontier"),
                ("creator-edition", [], {"default_fixture_dir": bundle, "open_creator": Mock()},
                 "Unbroken Frontier"),
            )
            for case, argv, options, title_expected in cases:
                with self.subTest(case=case), patch("desktop.fixture_ui.default_store", return_value=profile):
                    observed = []

                    def capture(*args, **kwargs):
                        window = make_window(*args, **kwargs)
                        observed.append(window)
                        return window

                    prepare = Mock()
                    try:
                        with patch.object(app, "make_window", side_effect=capture), patch.object(Tk, "mainloop"):
                            app.main(argv, default_catalog=catalog, prepare_private_mod_parent=prepare, **options)
                        self.assertEqual(len(observed), 1)
                        root, listing, title, _ = observed[0]
                        root.update()
                        print(f"MIRA_STANDARD_START case={case} selected={title.get()!r} "
                              f"entries={listing.get(0, 'end')!r}")
                        self.assertEqual(title.get(), title_expected)
                        self.assertEqual(listing.curselection(), (1,) if case == "packaged-default" else (0,))
                        self.assertEqual(listing.get(0, "end"), ("Unbroken Frontier", "Platform Check"))
                        if case == "packaged-default":
                            panel = listing.master.grid_slaves(row=4, column=0)[0]
                            self.assertTrue(panel.winfo_viewable())
                            self.assertTrue(panel.nametowidget("install_a").instate(["!disabled"]))
                            self.assertTrue(panel.nametowidget("launch_installed").instate(["disabled"]))
                            listing.selection_clear(0, "end")
                            listing.selection_set(0)
                            listing.event_generate("<<ListboxSelect>>")
                            root.update()
                            self.assertEqual(title.get(), "Unbroken Frontier")
                        self.assertFalse(profile.exists())
                        prepare.assert_not_called()
                    finally:
                        for root, *_ in observed:
                            self._close_window(root)

    @unittest.skipUnless(os.name == "nt", "Windows keyboard guidance routing")
    def test_windows_escape_returns_from_search_or_help_after_focus_moved(self):
        rows = [{"app_id": f"catalog-{i}", "channel": "preview"} for i in range(10)]
        for mode in ("search", "help"):
            with self.subTest(mode=mode):
                root, listing, title, _ = make_window(rows)
                try:
                    root.update()
                    shell = listing.master
                    lookup = shell.nametowidget("inline_lookup")
                    query = lookup.nametowidget("app_query")
                    body = shell.grid_slaves(row=1, column=1)[0].nametowidget("description")
                    help_button = shell.nametowidget("preview_help")

                    listing.focus_force()
                    root.update()
                    listing.event_generate("<Control-f>")
                    root.update()
                    self.assertTrue(lookup.winfo_viewable())
                    self.assertIs(root.focus_get(), query)
                    if mode == "search":
                        _, y, _, height = listing.bbox(1)
                        listing.event_generate("<ButtonPress-1>", x=10, y=y + height // 2)
                        listing.event_generate("<ButtonRelease-1>", x=10, y=y + height // 2)
                        root.update()
                        self.assertEqual(listing.curselection(), (1,))
                        self.assertIs(root.focus_get(), listing)
                        listing.event_generate("<Escape>")
                        root.update()
                        print(f"MIRA_RETURN mode=search visible={bool(lookup.winfo_viewable())} "
                              f"target={title.get()!r} focus={root.focus_get()}")
                        self.assertFalse(lookup.winfo_ismapped())
                        self.assertEqual(title.get(), "catalog-1")
                    else:
                        query.event_generate("<F1>")
                        root.update()
                        self.assertEqual(title.get(), "预览说明")
                        self.assertIs(root.focus_get(), body)
                        lookup_over_help = bool(lookup.winfo_viewable())
                        help_button.focus_set()
                        root.update()
                        self.assertIs(root.focus_get(), help_button)
                        help_button.event_generate("<Escape>")
                        root.update()
                        print(f"MIRA_RETURN mode=help lookup_over_help={lookup_over_help} "
                              f"target={title.get()!r} focus={root.focus_get()}")
                        self.assertFalse(lookup_over_help)
                        self.assertEqual(title.get(), "catalog-0")
                        self.assertEqual(listing.curselection(), (0,))
                    self.assertIs(root.focus_get(), listing)
                    self.assertIn("ID：catalog-", body.get("1.0", "end"))
                finally:
                    self._close_window(root)

    @unittest.skipUnless(os.name == "nt", "Windows Tk 150 percent layout witness")
    def test_windows_150_search_notice_cannot_cover_query_or_close(self):
        from tkinter import Tk, font
        from unittest.mock import Mock

        def scaled():
            window = Tk()
            window.tk.call("tk", "scaling", 2.0)
            return window

        rows = [{"app_id": f"catalog-{i:02d}", "channel": "preview"} for i in range(30)]
        prepare = Mock()
        with patch("tkinter.Tk", side_effect=scaled):
            root, listing, title, _ = make_window(rows, prepare_private_mod_parent=prepare)
        try:
            root.geometry("545x400")
            root.update()
            listing.focus_force()
            root.update()
            listing.event_generate("<Control-f>")
            root.update()
            lookup = listing.master.nametowidget("inline_lookup")
            query = lookup.nametowidget("app_query")
            close = lookup.nametowidget("close_lookup")
            find = lookup.nametowidget("find_next")
            notice = lookup.nametowidget("lookup_result")
            eligible = lookup.nametowidget("only_managed_entries")

            def measure(control):
                x = control.winfo_rootx() - root.winfo_rootx()
                y = control.winfo_rooty() - root.winfo_rooty()
                width, height = control.winfo_width(), control.winfo_height()
                hit = root.winfo_containing(control.winfo_rootx() + width // 2,
                                            control.winfo_rooty() + height // 2)
                return x, y, width, height, hit is control

            def hit_click(control):
                self.assertTrue(measure(control)[4], control.winfo_name())
                x, y = control.winfo_width() // 2, control.winfo_height() // 2
                control.event_generate("<Enter>", x=x, y=y)
                control.event_generate("<ButtonPress-1>", x=x, y=y)
                root.update()
                control.event_generate("<ButtonRelease-1>", x=x, y=y)
                root.update()

            eligible.invoke()
            query.focus_set()
            query.insert(0, "catalog-17")
            query.event_generate("<Return>")
            root.update()
            self.assertEqual(notice.cget("text"), "未找到可安装或启动的条目")
            self.assertEqual(listing.curselection(), (0,))
            minimum = font.nametofont("TkDefaultFont").measure("catalog-17") + 12
            bounds = {control.winfo_name(): measure(control)
                      for control in (query, find, close, notice, eligible)}
            print(f"MIRA_SEARCH_150 window={(root.winfo_width(), root.winfo_height())} "
                  f"min_query={minimum} bounds={bounds!r}")
            for control in (query, find, close, eligible):
                x, y, width, height, hit = bounds[control.winfo_name()]
                self.assertTrue(hit, control.winfo_name())
                needed = minimum if control is query else control.winfo_reqwidth()
                self.assertGreaterEqual(width, needed, control.winfo_name())
                self.assertGreaterEqual(x, 0)
                self.assertGreaterEqual(y, 0)
                self.assertLessEqual(x + width, root.winfo_width())
                self.assertLessEqual(y + height, root.winfo_height())
            x, y, width, height, _ = bounds[notice.winfo_name()]
            self.assertLessEqual(x + width, root.winfo_width())
            self.assertLessEqual(y + height, root.winfo_height())
            self.assertGreaterEqual(y, bounds[query.winfo_name()][1] + bounds[query.winfo_name()][3])

            listing.focus_set()
            root.update()
            hit_click(query)
            self.assertIs(root.focus_get(), query)
            query.selection_clear()
            query.icursor("end")
            query.event_generate("<BackSpace>")
            query.event_generate("<KeyPress-8>")
            root.update()
            self.assertEqual(query.get(), "catalog-18")
            hit_click(eligible)
            hit_click(find)
            self.assertEqual(listing.curselection(), (18,))
            hit_click(close)
            self.assertFalse(lookup.winfo_ismapped())
            self.assertEqual(title.get(), "catalog-18")
            self.assertEqual(listing.curselection(), (18,))
            prepare.assert_not_called()
        finally:
            self._close_window(root)

    @unittest.skipUnless(os.name == "nt", "Windows fixture state controls")
    def test_windows_fixture_distinguishes_empty_damaged_files_and_unknown_record(self):
        from unittest.mock import Mock

        from desktop.app import download_fixture_into_store
        from platform_core.fixture_install import FixtureStore

        rows = [{"app_id": f"catalog-{i}", "channel": "preview"} for i in range(8)]
        rows.append({"app_id": "platform-check", "channel": "preview"})
        names = ("install_a", "install_b", "download_a", "download_b")
        with TemporaryDirectory() as work:
            profile = Path(work) / "isolated-store"
            profile.mkdir()
            pointer = profile / "windows-active"
            save = profile / "player-data.txt"
            save.write_bytes(b"kept")
            fake_download = Mock(side_effect=AssertionError("record validation must precede download"))
            for state in ("empty", "damaged-file", "unknown-record"):
                with self.subTest(state=state), patch("desktop.fixture_ui.default_store", return_value=profile):
                    if state == "damaged-file":
                        pointer.write_bytes(b"A-")
                        (profile / "windows-A.bin").write_bytes(b"damaged-fixture-payload")
                    elif state == "unknown-record":
                        pointer.write_bytes(b"A?")
                    root, listing, title, _ = make_window(
                        rows, platform_check_dir=Path(work) / "configured-bundle", fixture_download=fake_download
                    )
                    try:
                        root.update()
                        listing.selection_clear(0, "end")
                        listing.selection_set(8)
                        listing.event_generate("<<ListboxSelect>>")
                        root.update()
                        self.assertEqual(title.get(), "Platform Check")
                        panel = listing.master.grid_slaves(row=4, column=0)[0]
                        status = root.getvar(panel.nametowidget("fixture_status").cget("textvariable"))
                        enabled = {name: panel.nametowidget(name).instate(["!disabled"]) for name in names}
                        print(f"MIRA_FIXTURE_RECORD state={state} allowed={enabled!r}")
                        self.assertTrue(panel.nametowidget("launch_installed").instate(["disabled"]))
                        if state == "empty":
                            self.assertIn("当前：未安装", status)
                            self.assertTrue(all(enabled.values()))
                        elif state == "damaged-file":
                            self.assertIn("当前：A（0.1.0）（缺失或校验失败）", status)
                            self.assertIn("修复当前版本", status)
                            self.assertTrue(all(enabled.values()))
                        else:
                            self.assertIn("无法读取测试应用安装状态", status)
                            self.assertIn("已暂停测试版本操作", status)
                            self.assertFalse(any(enabled.values()))
                            for control in panel.children.values():
                                if control.winfo_class() == "TButton":
                                    self.assertTrue(control.instate(["disabled"]))
                            with patch("tkinter.messagebox.askyesno", return_value=True) as confirm:
                                panel.nametowidget("download_a").invoke()
                                root.update()
                                confirm.assert_not_called()
                            with patch("desktop.app.trusted_updater") as transport:
                                with self.assertRaisesRegex(ValueError, "测试版本记录无效"):
                                    download_fixture_into_store(
                                        FixtureStore(profile), "A", feed="https://fixture.invalid/",
                                        root=Path(work) / "test-root", cache=Path(work) / "test-cache"
                                    )
                                transport.assert_not_called()
                            self.assertEqual(pointer.read_bytes(), b"A?")
                            self.assertEqual((profile / "windows-A.bin").read_bytes(), b"damaged-fixture-payload")
                        listing.focus_force()
                        root.update()
                        listing.event_generate("<Control-f>")
                        root.update()
                        lookup = listing.master.nametowidget("inline_lookup")
                        query = lookup.nametowidget("app_query")
                        lookup.nametowidget("only_managed_entries").invoke()
                        query.event_generate("<Return>")
                        root.update()
                        expected = "未找到可安装或启动的条目" if state == "unknown-record" else "1/1"
                        self.assertEqual(lookup.nametowidget("lookup_result").cget("text"), expected)
                        self.assertEqual(listing.curselection(), (8,))
                        self.assertEqual(save.read_bytes(), b"kept")
                        fake_download.assert_not_called()
                    finally:
                        self._close_window(root)

    @unittest.skipUnless(os.name == "nt", "Windows standard fixture recovery")
    def test_windows_missing_builtin_target_uses_safe_recovery_without_local_path(self):
        from hashlib import sha256
        from time import monotonic, sleep

        from platform_core.fixture_install import FixtureStore

        pins = {slot: sha256(slot.encode()).hexdigest() for slot in ("A", "B")}
        rows = [{"app_id": "unbroken-frontier", "channel": "preview"},
                {"app_id": "platform-check", "channel": "preview"}]
        with TemporaryDirectory() as home, patch("platform_core.fixture_install.PINS", {"Windows": pins}):
            profile = Path(home) / "isolated-user-profile"
            bundle = Path(home) / "isolated-launcher-bundle"
            windows_store = FixtureStore(profile)
            for slot in ("A", "B"):
                payload = bundle / slot / "platform-check.exe"
                payload.parent.mkdir(parents=True)
                payload.write_bytes(slot.encode())
            windows_store.install("A", bundle / "A" / "platform-check.exe")
            save = profile / "player-data"
            save.write_bytes(b"known-data")
            with (
                patch("desktop.fixture_ui.default_store", return_value=profile),
                patch("platform_core.fixture_install.launch") as launch,
            ):
                root, listing, _, _ = make_window(rows, platform_check_dir=bundle, prefer_bundled_preview_fixture=True)
                try:
                    root.geometry("545x400")
                    root.update()
                    panel = listing.master.grid_slaves(row=4, column=0)[0]
                    status = panel.nametowidget("fixture_status")
                    install_b = panel.nametowidget("install_b")
                    payload_b = bundle / "B" / "platform-check.exe"

                    def wait_for(message):
                        deadline = monotonic() + 5
                        while monotonic() < deadline:
                            root.update()
                            text = root.getvar(status.cget("textvariable"))
                            if message in text:
                                return text
                            sleep(0.02)
                        self.fail(f"{message!r} not reached: {text!r}")

                    self.assertTrue(install_b.winfo_viewable())
                    self.assertTrue(install_b.instate(["!disabled"]))
                    payload_b.unlink()  # The bundled target disappeared after MIRA opened.
                    install_b.invoke()
                    warning = wait_for("找不到内置测试版本 B")
                    self.assertIn("从原来的可信渠道重新安装完整 MIRA 预览", warning)
                    self.assertIn("当前：A（0.1.0）", warning)
                    self.assertNotIn(str(bundle), warning)
                    self.assertNotIn(str(profile), warning)
                    self.assertEqual(windows_store.state(), ("A", None))
                    self.assertTrue(panel.nametowidget("launch_installed").instate(["!disabled"]))
                    self.assertEqual(save.read_bytes(), b"known-data")

                    # Restoring the same trusted bytes does not activate anything on its own.
                    payload_b.write_bytes(b"B")
                    self.assertEqual(windows_store.state(), ("A", None))
                    install_b.invoke()
                    wait_for("已安装测试版本 B。")
                    self.assertEqual(windows_store.state(), ("B", "A"))
                    self.assertEqual(save.read_bytes(), b"known-data")
                    launch.assert_not_called()
                    print("MIRA_MISSING_FIXTURE previous_A_preserved=true private_path_absent=true explicit_B_retry=true")
                finally:
                    self._close_window(root)

    def test_missing_bundle_cleanup_cancels_child_owned_timers_once(self):
        import tkinter as tk

        root = tk.Tk()
        child = tk.Frame(root)
        called = []
        root.after(1000, lambda: called.append("root"))
        child.after(1000, lambda: called.append("child"))
        self._close_window(root)
        self.assertEqual(called, [])

    def test_small_window_detail_can_scroll_without_displacing_fixture_controls(self):
        rows = [
            {"app_id": "unbroken-frontier", "channel": "preview"},
            {"app_id": "platform-check", "channel": "preview"},
        ]
        with TemporaryDirectory() as home, patch("desktop.fixture_ui.default_store", return_value=Path(home)):
            root, listing, _, actions = make_window(rows, platform_check_dir=Path(home))
            self.addCleanup(self._close_window, root)
            root.geometry("545x400")
            root.update()
            shell = listing.master
            pane = shell.grid_slaves(row=1, column=1)[0]
            detail = pane.nametowidget("description")
            self.assertEqual(detail.cget("state"), "disabled")
            self.assertGreater(detail.winfo_height(), 2 * detail.dlineinfo("1.0")[3])
            self.assertTrue(all(button.instate(["disabled"]) for button in actions))
            self.assertFalse(shell.grid_slaves(row=4, column=0))
            detail.yview_moveto(1.0)
            root.update()
            self.assertEqual(detail.yview()[1], 1.0)
            listing.selection_clear(0, "end")
            listing.selection_set(1)
            listing.event_generate("<<ListboxSelect>>")
            root.update()
            self.assertEqual(detail.yview()[0], 0.0)
            self.assertIn("使用下方", detail.get("1.0", "end"))
            install = shell.grid_slaves(row=4, column=0)[0].nametowidget("install_a")
            self.assertLessEqual(install.winfo_rooty() - root.winfo_rooty() + install.winfo_height(),
                                 root.winfo_height())

    def test_scaled_keyboard_detail_does_not_trap_tab_or_clip_install_actions(self):
        import tkinter as tk

        rows = [
            {"app_id": "unbroken-frontier", "channel": "preview"},
            {"app_id": "platform-check", "channel": "preview"},
        ]
        real_tk = tk.Tk

        def scaled():
            root = real_tk()
            root.tk.call("tk", "scaling", 2.5)
            return root

        with TemporaryDirectory() as home, patch("tkinter.Tk", side_effect=scaled), patch(
            "desktop.fixture_ui.default_store", return_value=Path(home)
        ):
            root, listing, _, actions = make_window(rows, platform_check_dir=Path(home),
                                                    fixture_download=lambda *_: None)
            try:
                root.geometry("545x400")
                root.update()
                listing.selection_clear(0, "end")
                listing.selection_set(1)
                listing.event_generate("<<ListboxSelect>>")
                root.focus_force()
                listing.focus_set()
                root.update()
                shell = listing.master
                description = shell.grid_slaves(row=1, column=1)[0].nametowidget("description")
                listing.event_generate("<Tab>")
                root.update()
                self.assertIs(root.focus_get(), description)
                self.assertGreater(description.winfo_height(), 3 * description.dlineinfo("1.0")[3])
                description.event_generate("<Next>")
                root.update()
                self.assertGreater(description.yview()[0], 0.0)
                description.event_generate("<Tab>")
                root.update()
                self.assertIs(root.focus_get(), shell.nametowidget("preview_help"))
                root.focus_get().event_generate("<Tab>")
                root.update()
                panel = shell.grid_slaves(row=4, column=0)[0]
                self.assertIs(root.focus_get(), panel.nametowidget("install_a"))
                download = panel.nametowidget("download_b")
                self.assertLessEqual(download.winfo_rootx() - root.winfo_rootx() + download.winfo_width(),
                                     root.winfo_width())
                self.assertLessEqual(download.winfo_rooty() - root.winfo_rooty() + download.winfo_height(),
                                     root.winfo_height())
                description.focus_set()
                description.event_generate("<Shift-Tab>")
                root.update()
                self.assertIs(root.focus_get(), listing)
                self.assertTrue(all(button.instate(["disabled"]) for button in actions))
            finally:
                self._close_window(root)

    def test_detail_explains_release_unavailability_without_enabling_actions(self):
        rows = [
            {"app_id": "unbroken-frontier", "channel": "preview"},
            {"app_id": "independent-example", "channel": "stable"},
        ]
        for trusted in (False, True):
            with self.subTest(trusted=trusted):
                root, listing, _, actions = make_window(rows, trusted=trusted)
                try:
                    root.update()
                    shell = listing.master
                    detail = shell.grid_slaves(row=1, column=1)[0].nametowidget("description")
                    self.assertIn("已独立安装的游戏可在 MIRA 外启动", detail.get("1.0", "end"))
                    self.assertTrue(all(button.instate(["disabled"]) for button in actions))
                    listing.selection_clear(0, "end")
                    listing.selection_set(1)
                    listing.event_generate("<<ListboxSelect>>")
                    root.update()
                    visible = detail.get("1.0", "end")
                    self.assertIn("安装或更新请走发布者的官方渠道", visible)
                    self.assertIn(("目录来源已验证，但不代表此应用的安装包已获批准" if trusted
                                   else "目录不会检查发行包是否可下载"), visible)
                    self.assertNotIn("已独立安装的游戏", visible)
                    self.assertTrue(all(button.instate(["disabled"]) for button in actions))
                finally:
                    self._close_window(root)

    def test_missing_bundle_omits_shortcut_and_ready_windows_preview_clicks_exact_fixture(self):
        rows = [
            {"app_id": "unbroken-frontier", "channel": "preview"},
            {"app_id": "platform-check", "channel": "stable"},
            {"app_id": "platform-check", "channel": "preview"},
        ]

        with (
            TemporaryDirectory() as home,
            patch("desktop.steam_shortcuts.is_windows", return_value=True),
            patch("desktop.fixture_ui.default_store", return_value=Path(home) / "store"),
            patch("desktop.fixture_ui.FixtureStore", side_effect=AssertionError("selection must not mutate the store"))
            as store,
        ):
            for compatible in ({}, {"bundled_unavailable": True}, {
                "platform_check_dir": Path(home) / "bundled", "open_creator": lambda: None
            }):
                root, listing, _, _ = make_window(rows, **compatible)
                try:
                    root.update()
                    self.assertNotIn("show_fixture_entry", listing.master.children)
                finally:
                    self._close_window(root)

            root, listing, _, actions = make_window(rows, platform_check_dir=Path(home) / "bundled")
            try:
                root.geometry("545x400")
                root.update()
                shell = listing.master
                shortcut = shell.nametowidget("show_fixture_entry")
                self.assertTrue(shortcut.winfo_viewable())
                self.assertEqual(listing.curselection(), (0,))
                self.assertFalse(shell.grid_slaves(row=4, column=0))
                x, y = shortcut.winfo_width() // 2, shortcut.winfo_height() // 2
                shortcut.event_generate("<Enter>", x=x, y=y)
                shortcut.event_generate("<ButtonPress-1>", x=x, y=y)
                root.update()
                shortcut.event_generate("<ButtonRelease-1>", x=x, y=y)
                root.update()
                self.assertEqual(listing.curselection(), (2,))
                detail = shell.grid_slaves(row=1, column=1)[0].nametowidget("description")
                self.assertIn("渠道：测试渠道", detail.get("1.0", "end"))
                panel = shell.grid_slaves(row=4, column=0)[0]
                self.assertTrue(panel.winfo_viewable())
                self.assertIn("install_a", panel.children)
                self.assertFalse(shortcut.winfo_ismapped())
                self.assertTrue(all(button.instate(["disabled"]) for button in actions))
                self.assertFalse((Path(home) / "store").exists())
                store.assert_not_called()
            finally:
                self._close_window(root)

    def test_windows_preview_help_shows_only_short_build_or_unlabelled(self):
        revision = "0123456789abcdef" * 2 + "01234567"
        samples = (
            (revision, "0123456789ab"),
            (None, "未标注"),
            ("C:\\Users\\developer\\private-source", "未标注"),
        )
        with patch("desktop.steam_shortcuts.is_windows", return_value=True):
            for value, expected in samples:
                with self.subTest(expected=expected):
                    root, listing, _, actions = make_window([], build_revision=value)
                    try:
                        root.update()
                        self.assertEqual(root.title(), "MIRA · 应用库")
                        shell = listing.master
                        detail = shell.grid_slaves(row=1, column=1)[0].nametowidget("description")
                        listing.focus_force()
                        root.update()
                        listing.event_generate("<F1>")
                        root.update()
                        self.assertEqual(root.title(), f"MIRA · 预览说明 · 构建 {expected}")
                        text = detail.get("1.0", "end")
                        self.assertIn(f"构建基准：{expected}", text)
                        self.assertIn("不代表是否为最新版本", text)
                        self.assertNotIn(revision, text)
                        self.assertNotIn("private-source", text)
                        self.assertTrue(all(action.instate(["disabled"]) for action in actions))
                        detail.event_generate("<Escape>")
                        root.update()
                        self.assertEqual(root.title(), "MIRA · 应用库")
                    finally:
                        self._close_window(root)

    def test_missing_bundle_and_empty_library_offer_keyboard_help(self):
        root, listing, _, actions = make_window([])
        self.addCleanup(self._close_window, root)
        root.geometry("545x400")
        root.update()
        root.focus_force()
        listing.focus_set()
        root.update()
        shell = listing.master
        detail = shell.grid_slaves(row=1, column=1)[0].nametowidget("description")
        help_button = shell.nametowidget("preview_help")
        self.assertIn("开始菜单打开「MIRA Preview」", detail.get("1.0", "end"))
        self.assertTrue(all(button.instate(["disabled"]) for button in actions))
        self.assertTrue(help_button.winfo_ismapped())
        listing.event_generate("<Tab>")
        root.update()
        self.assertIs(root.focus_get(), detail)
        detail.event_generate("<Tab>")
        root.update()
        self.assertIs(root.focus_get(), help_button)
        help_button.invoke()
        root.update()
        self.assertIs(root.focus_get(), detail)
        self.assertIn("Platform Check", detail.get("1.0", "end"))
        self.assertIn("Alt+F4", detail.get("1.0", "end"))
        self.assertEqual(help_button.cget("text"), "返回")
        help_button.invoke()
        description = detail.get("1.0", "end")
        self.assertIn("当前本地目录没有应用。", description)
        self.assertNotIn("未加载应用目录", description)

    @unittest.skipUnless(os.name == "nt", "requires the Windows folder-open action")
    def test_missing_bundle_installed_fixture_folder_opens_only_explicitly_after_recheck(self):
        from hashlib import sha256
        from time import monotonic, sleep
        from platform_core.fixture_install import FixtureStore, read_fixture_state

        rows = [{"app_id": "platform-check", "channel": "preview"}]
        with TemporaryDirectory() as home:
            home = Path(home).resolve()
            store_path = home / "platform-check"
            for slot in ("A", "B"):
                (home / slot).write_bytes(slot.encode())
            pins = {slot: sha256(slot.encode()).hexdigest() for slot in ("A", "B")}
            with (
                patch("platform_core.fixture_install.PINS", {"Windows": pins}),
                patch("desktop.fixture_ui.default_store", return_value=store_path),
                patch("platform_core.fixture_install.os.startfile") as explorer,
                patch("platform_core.fixture_install.launch") as process,
            ):
                root, listing, _, _ = make_window(rows, bundled_unavailable=True)
                try:
                    root.update()
                    panel = listing.master.grid_slaves(row=4, column=0)[0]
                    folder = panel.nametowidget("open_fixture_folder")
                    self.assertTrue(folder.instate(["disabled"]))
                    folder.invoke()
                    explorer.assert_not_called()
                    self.assertFalse(store_path.exists())
                finally:
                    self._close_window(root)

                store = FixtureStore(store_path)
                store.install("A", home / "A")
                root, listing, _, _ = make_window(rows, bundled_unavailable=True)
                try:
                    root.update()
                    panel = listing.master.grid_slaves(row=4, column=0)[0]
                    folder = panel.nametowidget("open_fixture_folder")
                    status = panel.nametowidget("fixture_status").cget("textvariable")

                    def click_folder():
                        self.assertTrue(folder.winfo_viewable())
                        self.assertTrue(folder.instate(["!disabled"]))
                        x, y = folder.winfo_width() // 2, folder.winfo_height() // 2
                        folder.event_generate("<Enter>", x=x, y=y)
                        folder.event_generate("<ButtonPress-1>", x=x, y=y)
                        root.update()
                        folder.event_generate("<ButtonRelease-1>", x=x, y=y)
                        root.update()

                    def wait_for(text):
                        deadline = monotonic() + 3
                        while monotonic() < deadline:
                            root.update()
                            line = root.getvar(status)
                            if text in line:
                                return line
                            sleep(0.01)
                        self.fail(text)

                    explorer.assert_not_called()
                    click_folder()
                    self.assertNotIn(str(store_path), wait_for("已请求打开测试应用安装文件夹"))
                    explorer.assert_called_once_with(str(store_path), "open")
                    self.assertEqual(read_fixture_state(store_path), ("A", None))

                    store.install("B", home / "B")  # stale visible offer still pointed at A
                    click_folder()
                    self.assertNotIn(str(store_path), wait_for("无法打开测试应用安装文件夹"))
                    explorer.assert_called_once()
                    self.assertIn("当前：B", root.getvar(status))
                    (store_path / "windows-B.bin").write_bytes(b"damaged")
                    click_folder()
                    self.assertIn("校验失败", wait_for("无法打开测试应用安装文件夹"))
                    self.assertTrue(folder.instate(["disabled"]))
                    explorer.assert_called_once()
                    process.assert_not_called()
                    self.assertEqual(read_fixture_state(store_path), ("B", "A"))
                finally:
                    self._close_window(root)

    def test_missing_bundle_rollback_confirms_exact_pair_and_refuses_changed_state(self):
        from hashlib import sha256
        from time import monotonic, sleep
        from platform_core.fixture_install import FixtureStore, read_fixture_state

        rows = [{"app_id": "platform-check", "channel": "preview"}]
        pins = {slot: sha256(slot.encode()).hexdigest() for slot in ("A", "B")}
        with (
            TemporaryDirectory() as home,
            patch("platform_core.fixture_install.PINS", {"Windows": pins}),
            patch("platform_core.fixture_install.platform.system", return_value="Windows"),
            patch("platform_core.fixture_install.platform.machine", return_value="AMD64"),
        ):
            profile = Path(home).resolve() / "profile"
            store = FixtureStore(profile)
            for slot in ("A", "B"):
                package = Path(home) / slot
                package.write_bytes(slot.encode())
                store.install(slot, package)
            save = profile / "keep.sav"
            save.write_bytes(b"preserve")
            requests = []

            def confirm(title, text, **options):
                requests.append((title, text, options))
                if len(requests) == 1:
                    return False
                if len(requests) == 2:
                    store.rollback()  # the real store changed during dialog confirmation
                return True

            with (
                patch("desktop.fixture_ui.default_store", return_value=profile),
                patch("tkinter.messagebox.askyesno", side_effect=confirm),
                patch("platform_core.fixture_install.launch") as launch,
            ):
                root, listing, _, _ = make_window(rows, bundled_unavailable=True)
                try:
                    root.update()
                    panel = listing.master.grid_slaves(row=4, column=0)[0]
                    action = panel.nametowidget("rollback")
                    status = panel.nametowidget("fixture_status").cget("textvariable")

                    def click_rollback():
                        self.assertTrue(action.winfo_viewable())
                        self.assertTrue(action.instate(["!disabled"]))
                        x, y = action.winfo_width() // 2, action.winfo_height() // 2
                        action.event_generate("<Enter>", x=x, y=y)
                        action.event_generate("<ButtonPress-1>", x=x, y=y)
                        root.update()
                        action.event_generate("<ButtonRelease-1>", x=x, y=y)
                        root.update()

                    def wait_for(text):
                        deadline = monotonic() + 3
                        while monotonic() < deadline:
                            root.update()
                            label = root.getvar(status)
                            if text in label:
                                return label
                            sleep(0.01)
                        self.fail(text)

                    self.assertEqual(read_fixture_state(profile), ("B", "A"))
                    click_rollback()  # cancel leaves the originally active version alone
                    self.assertEqual(read_fixture_state(profile), ("B", "A"))
                    self.assertEqual(requests[0][0], "确认回退测试版本")
                    self.assertIn("当前：B（0.2.0）", requests[0][1])
                    self.assertIn("回退到：A（0.1.0）", requests[0][1])
                    self.assertIn("不会自动启动或删除存档", requests[0][1])
                    self.assertEqual(requests[0][2], {"default": "no", "parent": panel})

                    click_rollback()  # stale B→A offer must not turn the externally changed A back into B
                    refusal = wait_for("未执行回退。")
                    self.assertNotIn(str(profile), refusal)
                    self.assertEqual(read_fixture_state(profile), ("A", "B"))
                    self.assertIn("当前：A（0.1.0）", refusal)
                    self.assertIn("回退到：A（0.1.0）", requests[1][1])

                    click_rollback()  # newly shown A→B offer is explicit and valid
                    wait_for("已回退到测试版本 B。")
                    self.assertIn("回退到：B（0.2.0）", requests[2][1])
                    self.assertEqual(read_fixture_state(profile), ("B", "A"))
                    self.assertEqual(save.read_bytes(), b"preserve")
                    launch.assert_not_called()
                finally:
                    self._close_window(root)

    def test_missing_bundle_keeps_installed_versions_manageable(self):
        from hashlib import sha256
        from time import monotonic, sleep
        from platform_core.fixture_install import FixtureStore, read_fixture_state

        rows = [
            {"app_id": "unbroken-frontier", "channel": "preview"},
            {"app_id": "platform-check", "channel": "preview"},
        ]
        pins = {slot: sha256(slot.encode()).hexdigest() for slot in ("A", "B")}
        with TemporaryDirectory() as home, patch(
            "platform_core.fixture_install.PINS", {"Windows": pins}
        ), patch("platform_core.fixture_install.platform.system", return_value="Windows"), patch(
            "platform_core.fixture_install.platform.machine", return_value="AMD64"
        ):
            root_path = Path(home) / "platform-check"
            with patch("desktop.fixture_ui.default_store", return_value=root_path), patch(
                "tkinter.messagebox.askyesno", return_value=True
            ):
                empty, empty_listing, *_ = make_window(rows, bundled_unavailable=True)
                try:
                    self.assertFalse(root_path.exists())
                    panel = next(w for w in empty_listing.master.winfo_children() if "fixture_status" in w.children)
                    status = panel.nametowidget("fixture_status").cget("textvariable")
                    self.assertIn("没有可用测试安装包。", empty.getvar(status))
                finally:
                    self._close_window(empty)

                store = FixtureStore(root_path)
                for slot in pins:
                    binary = Path(home) / slot
                    binary.write_bytes(slot.encode())
                    store.install(slot, binary)
                save = root_path / "player-data.txt"
                save.write_text("keep me", encoding="utf-8")
                fixture_dir = Path(home) / "damaged-bundle"
                candidate = fixture_dir / "A" / "platform-check.exe"
                candidate.parent.mkdir(parents=True)
                candidate.write_bytes(b"damaged update")
                before = {p.name: p.read_bytes() for p in root_path.iterdir()}
                candidate_root, candidate_listing, *_ = make_window(rows, platform_check_dir=fixture_dir)
                try:
                    candidate_root.update()
                    candidate_listing.selection_clear(0, "end")
                    candidate_listing.selection_set(1)
                    candidate_listing.event_generate("<<ListboxSelect>>")
                    candidate_root.update()
                    panel = candidate_listing.master.grid_slaves(row=4, column=0)[0]
                    status = panel.nametowidget("fixture_status").cget("textvariable")
                    panel.nametowidget("install_a").invoke()
                    deadline = monotonic() + 3
                    while monotonic() < deadline:
                        candidate_root.update()
                        if "操作未完成" in candidate_root.getvar(status):
                            break
                        sleep(0.01)
                    visible = candidate_root.getvar(status)
                    self.assertIn("操作未完成", visible)
                    self.assertIn("当前：B（0.2.0）；可回退：A（0.1.0）", visible)
                    self.assertIn("点「回退上个版本」返回 A。", visible)
                    self.assertEqual(read_fixture_state(root_path), ("B", "A"))
                    self.assertEqual({p.name: p.read_bytes() for p in root_path.iterdir()}, before)
                    self.assertFalse(panel.nametowidget("launch_installed").instate(["disabled"]))
                    self.assertFalse(panel.nametowidget("rollback").instate(["disabled"]))
                finally:
                    self._close_window(candidate_root)

                root, listing, _, actions = make_window(rows, bundled_unavailable=True)
                try:
                    shell = listing.master
                    description = shell.grid_slaves(row=1, column=1)[0].nametowidget("description")
                    def pick(index):
                        listing.selection_clear(0, "end")
                        listing.selection_set(index)
                        listing.event_generate("<<ListboxSelect>>")
                        root.update()

                    root.update()
                    self.assertIn("没有通过 MIRA 提供的发行安装包", description.get("1.0", "end"))
                    self.assertFalse(shell.grid_slaves(row=4, column=0))
                    self.assertEqual(read_fixture_state(root_path), ("B", "A"))
                    pick(1)
                    self.assertIn("已禁用新安装", description.get("1.0", "end"))
                    self.assertTrue(all(button.instate(["disabled"]) for button in actions))
                    panel = shell.grid_slaves(row=4, column=0)[0]
                    self.assertEqual(set(panel.children) - {"fixture_status"},
                                     {"launch_installed", "rollback", "uninstall", "open_fixture_folder"})
                    launch = panel.nametowidget("launch_installed")
                    self.assertFalse(launch.instate(["disabled"]))
                    status = panel.nametowidget("fixture_status").cget("textvariable")

                    def wait_for(message):
                        deadline = monotonic() + 2
                        while monotonic() < deadline:
                            root.update()
                            if message in root.getvar(status):
                                return
                            sleep(0.01)
                        self.fail(root.getvar(status))

                    self.assertIn("当前：B（0.2.0）；可回退：A（0.1.0）", root.getvar(status))
                    self.assertTrue(panel.winfo_ismapped())
                    pick(0)
                    self.assertFalse(panel.winfo_ismapped())
                    pick(1)
                    self.assertIs(shell.grid_slaves(row=4, column=0)[0], panel)
                    self.assertIn("当前：B（0.2.0）；可回退：A（0.1.0）", root.getvar(status))
                    panel.nametowidget("rollback").invoke()
                    wait_for("当前：A（0.1.0）；可回退：B（0.2.0）")
                    self.assertEqual(read_fixture_state(root_path), ("A", "B"))
                    panel.nametowidget("uninstall").invoke()
                    wait_for("当前：未安装")
                    self.assertTrue(launch.instate(["disabled"]))
                    self.assertEqual(read_fixture_state(root_path), (None, None))
                    self.assertEqual(save.read_text(encoding="utf-8"), "keep me")
                finally:
                    self._close_window(root)

    def test_missing_bundle_payload_allows_verified_same_version_repair(self):
        from hashlib import sha256
        from time import monotonic, sleep
        from platform_core.fixture_install import FixtureStore, read_fixture_state

        rows = [{"app_id": "platform-check", "channel": "preview"}]
        pins = {slot: sha256(slot.encode()).hexdigest() for slot in ("A", "B")}
        with TemporaryDirectory() as home, patch(
            "platform_core.fixture_install.PINS", {"Windows": pins}
        ), patch("platform_core.fixture_install.platform.system", return_value="Windows"), patch(
            "platform_core.fixture_install.platform.machine", return_value="AMD64"
        ):
            profile = Path(home) / "isolated"
            bundle = Path(home) / "bundle"
            store = FixtureStore(profile)
            for slot in ("A", "B"):
                package = bundle / slot / "platform-check.exe"
                package.parent.mkdir(parents=True)
                package.write_bytes(slot.encode())
                store.install(slot, package)
            (profile / "windows-B.bin").unlink()
            saved = profile / "player-data.txt"
            saved.write_text("preserve", encoding="utf-8")
            with (
                patch("desktop.fixture_ui.default_store", return_value=profile),
                patch("tkinter.messagebox.askyesno", return_value=True),
            ):
                root, listing, *_ = make_window(rows, platform_check_dir=bundle)
                try:
                    root.update()
                    panel = listing.master.grid_slaves(row=4, column=0)[0]
                    status = panel.nametowidget("fixture_status").cget("textvariable")
                    repair = panel.nametowidget("install_b")
                    launch = panel.nametowidget("launch_installed")
                    rollback = panel.nametowidget("rollback")
                    self.assertIn("当前：B（0.2.0）（缺失或校验失败）", root.getvar(status))
                    self.assertIn("点「安装 / 切换 B」修复当前版本。", root.getvar(status))
                    self.assertTrue(launch.instate(["disabled"]))
                    self.assertFalse(rollback.instate(["disabled"]))
                    self.assertFalse(repair.instate(["disabled"]))

                    def wait_for(message):
                        until = monotonic() + 3
                        while monotonic() < until:
                            root.update()
                            if message in root.getvar(status):
                                return
                            sleep(0.01)
                        self.fail(root.getvar(status))

                    bundled_b = bundle / "B" / "platform-check.exe"
                    bundled_b.write_bytes(b"invalid download")
                    repair.invoke()
                    wait_for("操作未完成")
                    self.assertNotIn("可继续使用", root.getvar(status))
                    self.assertFalse((profile / "windows-B.bin").exists())
                    self.assertTrue(launch.instate(["disabled"]))
                    self.assertEqual(read_fixture_state(profile), ("B", "A"))
                    self.assertFalse(repair.instate(["disabled"]))

                    bundled_b.write_bytes(b"B")
                    repair.invoke()
                    wait_for("已安装测试版本 B")
                    self.assertIn("当前：B（0.2.0）；可回退：A（0.1.0）", root.getvar(status))
                    self.assertFalse(launch.instate(["disabled"]))
                    self.assertTrue(repair.instate(["disabled"]))
                    self.assertEqual((profile / "windows-B.bin").read_bytes(), b"B")
                    self.assertEqual(read_fixture_state(profile), ("B", "A"))
                    self.assertEqual(saved.read_text(encoding="utf-8"), "preserve")

                    # B→A, then a failed attempt to switch back to B must
                    # recommend the usable A instead of just offering B again.
                    rollback.invoke()
                    wait_for("当前：A（0.1.0）；可回退：B（0.2.0）")
                    with store._locked():
                        repair.invoke()
                        wait_for("测试版本仓正在被占用")
                        self.assertIn("当前：A（0.1.0）；可回退：B（0.2.0）", root.getvar(status))
                        self.assertNotIn("可继续使用", root.getvar(status))
                        self.assertNotIn("打开", root.getvar(status))
                        self.assertEqual(read_fixture_state(profile), ("A", "B"))
                        self.assertTrue((profile / "windows-switch.lock").is_dir())
                    bundled_b.write_bytes(b"invalid replacement")
                    repair.invoke()
                    wait_for("可继续使用 A（0.1.0）")
                    self.assertIn("操作未完成", root.getvar(status))
                    self.assertIn(f"点「{repair.cget('text')}」手动重试", root.getvar(status))
                    self.assertTrue(repair.instate(["!disabled"]))
                    self.assertIn("当前：A（0.1.0）；可回退：B（0.2.0）", root.getvar(status))
                    self.assertFalse(launch.instate(["disabled"]))
                    self.assertEqual(read_fixture_state(profile), ("A", "B"))
                    self.assertEqual(saved.read_text(encoding="utf-8"), "preserve")

                    fresh, fresh_listing, *_ = make_window(rows, platform_check_dir=bundle)
                    try:
                        fresh.update()
                        fresh_panel = fresh_listing.master.grid_slaves(row=4, column=0)[0]
                        fresh_status = fresh_panel.nametowidget("fixture_status").cget("textvariable")
                        self.assertIn("当前：A（0.1.0）", fresh.getvar(fresh_status))
                        self.assertNotIn("操作未完成", fresh.getvar(fresh_status))
                        self.assertNotIn("手动重试", fresh.getvar(fresh_status))
                        self.assertNotIn("可继续使用", fresh.getvar(fresh_status))
                    finally:
                        self._close_window(fresh)

                    bundled_b.write_bytes(b"B")
                    repair.invoke()
                    wait_for("已安装测试版本 B")
                    self.assertNotIn("可继续使用", root.getvar(status))
                    self.assertNotIn("手动重试", root.getvar(status))
                    self.assertEqual(read_fixture_state(profile), ("B", "A"))
                finally:
                    self._close_window(root)

                # A corrupt previous slot must not be advertised as actionable.
                (profile / "windows-A.bin").write_bytes(b"unexpected")
                root, listing, *_ = make_window(rows, platform_check_dir=bundle)
                try:
                    root.update()
                    panel = listing.master.grid_slaves(row=4, column=0)[0]
                    status = panel.nametowidget("fixture_status").cget("textvariable")
                    self.assertIn("可回退：无；上个版本 A（0.1.0）（缺失或校验失败）", root.getvar(status))
                    self.assertNotIn("操作未完成", root.getvar(status))
                    self.assertNotIn("可继续使用", root.getvar(status))
                    self.assertTrue(panel.nametowidget("rollback").instate(["disabled"]))
                    self.assertFalse(panel.nametowidget("launch_installed").instate(["disabled"]))
                finally:
                    self._close_window(root)
