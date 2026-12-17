import json
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

TOOLS = Path(__file__).resolve().parents[1] / "tools"
receiver = runpy.run_path(str(TOOLS / "review_assembly_mod.pyw"))
exporter = runpy.run_path(str(TOOLS / "export_assembly_mod.pyw"))


class AssemblyModReceiverTests(unittest.TestCase):
    def test_explicit_save_from_real_exported_archive(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            archive, target = root / "route.zip", root / "my-choice.json"
            exported = exporter["export_mod"](archive, "studio.clear_route", 1, "external", None)
            original = archive.read_bytes()
            mod, choice = receiver["inspect_zip"](archive)
            self.assertEqual(mod, exported)
            self.assertEqual((choice["routes"], choice["fog"]), ("external", None))
            self.assertFalse(target.exists())
            receiver["save_choice"](target, choice)
            output = target.read_bytes()
            self.assertEqual(json.loads(output), choice)
            with self.assertRaises(FileExistsError):
                receiver["save_choice"](target, {**choice, "routes": "grid_astar"})
            self.assertEqual(target.read_bytes(), output)
            self.assertEqual(archive.read_bytes(), original)

    def test_share_bundle_and_unrelated_content_are_not_accepted(self):
        from tools import mod_creator
        with TemporaryDirectory() as folder:
            root = Path(folder)
            with self.assertRaises(ValueError):
                receiver["inspect_zip"](root / "work.mira-assembly.zip")
            manifest = root / "mod.json"
            manifest.write_text(json.dumps({"schema":1, "id":"studio.other", "version":1,
                                             "provider":"content","default_enabled":False}))
            payload, descriptor = mod_creator.validate(manifest)
            archive = root / "other.zip"
            archive.write_bytes(mod_creator.archive(payload, descriptor))
            with self.assertRaises(ValueError):
                receiver["inspect_zip"](archive)

    def test_dialog_cancellation_and_invalid_selection_do_not_save_a_stale_choice(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            a, b = root / "a.zip", root / "b.zip"
            invalid = root / "invalid.zip"
            target = root / "new.json"
            exporter["export_mod"](a, "studio.first", 1, "external", None)
            exporter["export_mod"](b, "studio.second", 1, "grid_astar", "shadow_fog")
            invalid.write_bytes(b"not a ZIP")
            window = Mock()
            pick = Mock(side_effect=["", str(a), str(invalid), str(b)])
            save = Mock(side_effect=["", str(target)])
            choose_widget, save_widget = Mock(), Mock()
            buttons = Mock(side_effect=[choose_widget, save_widget])
            tk = SimpleNamespace(
                Tk=lambda: window,
                StringVar=lambda **kwargs: Mock(),
                filedialog=SimpleNamespace(askopenfilename=pick, asksaveasfilename=save),
                ttk=SimpleNamespace(Frame=Mock(), Button=buttons, Label=Mock()),
            )

            def click_flow():
                choose, save_choice = [call.kwargs["command"] for call in buttons.call_args_list]
                choose()  # Cancel the open dialog.
                save_choice()
                save.assert_not_called()
                choose()  # Valid A, but cancel the save dialog.
                save_widget.state.assert_called_with(["!disabled"])
                save_choice()
                self.assertFalse(target.exists())
                choose()  # Invalid replacement must forget the previously approved A.
                save_widget.state.assert_called_with(["disabled"])
                save_choice()
                self.assertEqual(save.call_count, 1)
                self.assertFalse(target.exists())
                choose()  # A different valid ZIP can now be explicitly saved.
                save_choice()

            window.mainloop.side_effect = click_flow
            with patch.dict("sys.modules", tkinter=tk):
                receiver["main"]()
            data = json.loads(target.read_bytes())
            self.assertEqual((data["routes"], data["fog"]), ("grid_astar", "shadow_fog"))

    def test_real_work_and_mod_archives_are_not_interchangeable_when_renamed(self):
        from experiments.assembly.tools import compose_demo, share_assembly

        with TemporaryDirectory() as folder:
            root = Path(folder)
            work = root / "work.mira-assembly.zip"
            mod = root / "mod.zip"
            share_assembly.pack(compose_demo.DEMO / "composition.json", work)
            exporter["export_mod"](mod, "studio.example", 1, "external", None)
            renamed_work = root / "work-renamed.zip"
            renamed_work.write_bytes(work.read_bytes())
            renamed_mod = root / "mod-renamed.mira-assembly.zip"
            renamed_mod.write_bytes(mod.read_bytes())
            output = root / "keep.json"
            output.write_bytes(b"existing fixture")
            baseline = {path.name: path.read_bytes() for path in root.iterdir()}
            for archive in (work, renamed_work):
                with self.assertRaisesRegex(ValueError, "作品包"):
                    receiver["inspect_zip"](archive)
            for archive in (mod, renamed_mod):
                with self.assertRaises(ValueError):
                    share_assembly.unpack(archive, output)
            self.assertEqual({path.name: path.read_bytes() for path in root.iterdir()}, baseline)
