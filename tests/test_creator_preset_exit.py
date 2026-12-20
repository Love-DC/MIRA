"""Creator preset Player failure does not replace draft or a later status."""
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from experiments.assembly.tools.composer_ui import Composer
from experiments.assembly.tools import composer_ui


class CreatorPresetExitTests(unittest.TestCase):
    def collect(self, code, status="started"):
        process = Mock()
        process.poll.return_value = code
        selection = Path("volatile-draft.json")
        value = {"routes": "retained draft"}
        view = SimpleNamespace(
            _draft_session=(process, selection), _draft_timer=None,
            preview_process=process, _preview_import_path=selection,
            _discard_import=Mock(), status=Mock(), draft=value,
        )
        view.status.get.return_value = status
        view._field_failure = (
            view._draft_session,
            lambda exit_code: Composer._report_preset_exit(view, "started", exit_code),
        )
        Composer._collect_draft_session(view, process, selection)
        self.assertIsNone(view._draft_session)
        self.assertIsNone(view._field_failure)
        self.assertIsNone(view._preview_import_path)
        self.assertEqual(view.draft, {"routes": "retained draft"})
        view._discard_import.assert_called_once_with(selection)
        return view.status

    def test_nonzero_exit_reports_retriable_failure(self):
        status = self.collect(7)
        self.assertIn("异常退出（7）", status.set.call_args.args[0])
        self.assertIn("原草稿和进度未改", status.set.call_args.args[0])

    def test_successful_exit_does_not_report_failure(self):
        self.collect(0).set.assert_not_called()

    def test_old_exit_does_not_replace_status_of_another_action(self):
        self.collect(7, "another action").set.assert_not_called()

class CreatorPresetRetryTests(unittest.TestCase):
    def test_failure_button_reopens_review_only_when_clicked(self):
        expected = object()
        retry = (Path("selected.json"), expected)
        button, apply = Mock(), Mock()
        status = Mock()
        status.get.return_value = "started"
        view = SimpleNamespace(retry_preset_button=button, status=status, _apply_local_mod_preset=apply)
        Composer._report_preset_exit(view, "started", 7, retry=retry)
        apply.assert_not_called()
        button.configure.call_args.kwargs["command"]()
        apply.assert_called_once_with(retry=retry)

    def test_changed_review_does_not_show_confirmation_or_launch(self):
        adapter = Mock()
        adapter.snapshot_preset_trial.return_value = object()
        view = SimpleNamespace(
            mod_library=Path("local-mods"), parent_value={}, scout_names=(),
            paired_root=Path("paired"), preview_configured=True, status=Mock(),
            _mod_adapter=lambda: adapter, _draft_selection=lambda: {"routes": "current"},
            _start_volatile_preview=Mock(),
        )
        with patch.object(composer_ui, "PresetActionDialog") as confirm, \
             patch.object(composer_ui.filedialog, "askopenfilename") as picker:
            Composer._apply_local_mod_preset(view, retry=(Path("selected.json"), object()))
        picker.assert_not_called()
        confirm.assert_not_called()
        view._start_volatile_preview.assert_not_called()
        self.assertIn("已变化", view.status.set.call_args.args[0])
