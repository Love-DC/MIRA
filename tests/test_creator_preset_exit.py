"""Creator preset Player failure does not replace draft or a later status."""
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from experiments.assembly.tools.composer_ui import Composer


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
