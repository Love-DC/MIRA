import json
import os
from pathlib import Path
import runpy
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from zipfile import ZipFile

from experiments.assembly.tools.assembly_mod_profile import apply
from experiments.assembly.tools.compose_demo import DEMO
from mods.import_package import import_package

PANEL = Path(__file__).resolve().parents[1] / "tools" / "export_assembly_mod.pyw"
exports = runpy.run_path(str(PANEL))
export_mod = exports["export_mod"]


class AssemblyModExportPanelTests(unittest.TestCase):
    def test_panel_export_is_a_real_importable_and_applicable_mod(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            package = root / "test-mod.zip"
            library = root / "library"
            library.mkdir(mode=0o700)
            descriptor = export_mod(package, "studio.clear_route", 1, "external", None)
            with ZipFile(package) as zip_file:
                self.assertCountEqual(zip_file.namelist(), ["catalog.json", "studio.clear_route.json"])
                self.assertEqual(json.loads(zip_file.read("studio.clear_route.json"))["assembly_selection"],
                                 {"routes": "external", "fog": None})
            self.assertEqual(import_package(package, library), descriptor)
            profile = root / "picked.json"
            pins = {"studio.clear_route": {"version": 1, "sha256": descriptor["sha256"], "enabled": True}}
            profile.write_text(json.dumps({"schema": 1, "pins": pins}), encoding="utf-8")
            choice = root / "choice.json"
            parent = DEMO / "composition.json"
            before = parent.read_bytes()
            apply(library, profile, parent, choice)
            self.assertEqual(json.loads(choice.read_bytes()), {**json.loads(before), "routes": "external", "fog": None})
            self.assertEqual(parent.read_bytes(), before)
            before_zip = package.read_bytes()
            with self.assertRaises(FileExistsError):
                export_mod(package, "studio.clear_route", 2, "grid_astar", "shadow_fog")
            self.assertEqual(package.read_bytes(), before_zip)

    def test_single_switch_roundtrip_preserves_recipient_other_settings(self):
        from experiments.assembly.tools.assembly_mod_profile import (
            apply_imported_choice, export_assembly_mod, import_assembly_mod,
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            library = root / "private"
            library.mkdir(mode=0o700)
            output = root / "fogless.zip"
            export_assembly_mod(output, "studio.fogless", 3, {"fog": None})
            chosen = import_assembly_mod(output, library)
            self.assertEqual((chosen.mod_id, chosen.version), ("studio.fogless", 3))
            parent = {"schema": 2, "terrain": "canal_crossings", "relay_site": "split_relay",
                      "orders": "rts_units", "routes": "external", "fog": "shadow_fog",
                      "snapshot": "local_json"}
            original = parent.copy()
            actual = apply_imported_choice(library, mod_id=chosen.mod_id, version=chosen.version,
                                           sha256=chosen.sha256, draft=parent)
            self.assertEqual(actual, {**original, "fog": None})
            self.assertEqual(parent, original)
            for fields in ({}, {"terrain": "chunk_map"}, {"routes": "arbitrary-provider"}):
                with self.subTest(fields=fields), self.assertRaises(ValueError):
                    export_assembly_mod(root / "bad.zip", "studio.bad", 1, fields)
                self.assertFalse((root / "bad.zip").exists())

    def test_panel_button_callback_writes_after_file_choice(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "chosen.zip"
            root = Mock()
            status = []
            def variables(value):
                return SimpleNamespace(get=lambda: value, set=status.append)
            button = Mock()
            controls = SimpleNamespace(Frame=Mock(), Entry=Mock(), Combobox=Mock(), Label=Mock(), Button=button)
            ask = Mock(side_effect=["", str(target)])
            tk = SimpleNamespace(Tk=lambda: root, StringVar=variables,
                                 filedialog=SimpleNamespace(asksaveasfilename=ask), ttk=controls)
            def two_clicks():
                export = button.call_args.kwargs["command"]
                export()
                self.assertFalse(target.exists())
                export()
            root.mainloop.side_effect = two_clicks
            with patch.dict("sys.modules", tkinter=tk):
                exports["main"]()
            self.assertTrue(target.is_file())
            self.assertIn("已导出 MOD", status[-1])

    def test_work_bundle_name_and_unbundled_provider_are_not_exported(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            package = root / "lookalike.mira-assembly.zip"
            with self.assertRaises(ValueError):
                export_mod(package, "studio.test", 1, "external", None)
            self.assertFalse(package.exists())
            package = root / "bad.zip"
            with self.assertRaises(ValueError):
                export_mod(package, "studio.test", 1, "../path_external.gd", None)
            self.assertFalse(package.exists())

    def test_export_preflight_checks_identity_and_version_before_file_selection(self):
        validate_fields = exports["export_fields"]
        self.assertEqual(validate_fields(" studio.ridge ", "7", "外部 GridSearch", "关闭迷雾"),
                         ("studio.ridge", 7, "external", None))
        for bad_id, bad_version in (("uf.reserved", "1"), ("../path", "1"), ("studio.safe", "0"),
                                    ("studio.safe", "2147483648"), ("studio.safe", "version")):
            with self.subTest(mod_id=bad_id, version=bad_version), self.assertRaises(ValueError):
                validate_fields(bad_id, bad_version, "外部 GridSearch", "关闭迷雾")

    @unittest.skipUnless(sys.platform == "win32" and os.environ.get("MIRA_TEST_ASSEMBLY_MOD_TK") == "1",
                         "requires native Windows Tk opt-in")
    def test_native_tk_opens_visible_panel_and_exports(self):
        import tkinter as tk
        from tkinter import filedialog, ttk

        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            output = work / "native-picked.zip"
            library = work / "library"
            library.mkdir()
            root = tk.Tk()
            self.addCleanup(root.destroy)
            failures = []

            def press_visible_button(attempt=0):
                # Native Windows geometry may not yet have processed its map
                # message even though Tk's idle layout callbacks have run.
                if not root.winfo_viewable() and attempt < 30:
                    root.after(50, lambda: press_visible_button(attempt + 1))
                    return
                try:
                    self.assertTrue(root.winfo_viewable(),
                                    "the real Windows Tk panel did not become visible")
                    self.assertEqual(root.title(), "Assembly · 导出数据 MOD")
                    buttons = [item for frame in root.winfo_children() for item in frame.winfo_children()
                               if isinstance(item, ttk.Button)]
                    self.assertEqual([item.cget("text") for item in buttons], ["导出 MOD ZIP…"])
                    self.assertTrue(buttons[0].winfo_viewable(), "export button did not become visible")
                    self.assertTrue(buttons[0].instate(["!disabled"]), "export button was disabled")
                    controls = [item for frame in root.winfo_children() for item in frame.winfo_children()]
                    entries = [item for item in controls if isinstance(item, ttk.Entry)
                               and not isinstance(item, ttk.Combobox)]
                    labels = [item for item in controls if isinstance(item, ttk.Label)]
                    self.assertEqual(len(entries), 2)
                    entries[0].delete(0, "end")
                    entries[0].insert(0, "uf.reserved")
                    buttons[0].invoke()
                    picker.assert_not_called()
                    self.assertIn("uf. 前缀", labels[-1].cget("text"))
                    entries[0].delete(0, "end")
                    entries[0].insert(0, "studio.ridge")
                    entries[1].delete(0, "end")
                    entries[1].insert(0, "invalid")
                    buttons[0].invoke()
                    picker.assert_not_called()
                    self.assertIn("整数版本", labels[-1].cget("text"))
                    entries[1].delete(0, "end")
                    entries[1].insert(0, "7")
                    buttons[0].invoke()
                except Exception as error:
                    failures.append(error)
                finally:
                    root.quit()

            # Use a real Tk window and widgets; replace only the modal OS file picker.
            with patch.object(tk, "Tk", return_value=root), \
                    patch.object(filedialog, "asksaveasfilename", return_value=str(output)) as picker:
                root.after(150, press_visible_button)
                exports["main"]()
                if failures:
                    raise failures[0]
                picker.assert_called_once()
                self.assertEqual(picker.call_args.kwargs["initialfile"], "assembly-studio.ridge-v7.zip")
                self.assertFalse(picker.call_args.kwargs["confirmoverwrite"])
            imported = import_package(output, library)
            self.assertEqual((imported["id"], imported["version"]), ("studio.ridge", 7))
            print("MIRA_NATIVE_ASSEMBLY_MOD_TK visible=true export=true picker=simulated")
