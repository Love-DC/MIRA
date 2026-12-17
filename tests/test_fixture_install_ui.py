"""Drive the desktop's explicit fixture actions without requiring a display."""
from pathlib import Path
import unittest
from contextlib import ExitStack
from unittest.mock import Mock, patch

from desktop.fixture_ui import add_fixture_panel


class FixtureInstallUi(unittest.TestCase):
    def test_installs_only_on_click_and_refreshes_after_rollback(self):
        frame, status = Mock(), Mock()
        store = Mock()
        store.state.side_effect = [(None, None), ("A", None), ("B", "A"), ("B", "A"), ("A", "B"), (None, None)]
        store.launch.return_value = 0
        store.rollback.return_value = "A"
        with ExitStack() as ctx:
            def mocked(name, **kw):
                return ctx.enter_context(patch(name, **kw))

            mocked("tkinter.ttk.LabelFrame", return_value=frame)
            mocked("tkinter.StringVar", return_value=status)
            mocked("tkinter.ttk.Label")
            button = mocked("tkinter.ttk.Button", side_effect=[Mock() for _ in range(5)])
            mocked("desktop.fixture_ui.FixtureStore", return_value=store)
            def verified_status(_):
                current, previous = store.state()
                def describe(slot):
                    if slot is None:
                        return None
                    return {"slot": slot, "version": {"A": "0.1.0", "B": "0.2.0"}[slot],
                            "verified": True}
                return {"current": describe(current), "previous": describe(previous)}

            mocked("desktop.fixture_ui.fixture_status", side_effect=verified_status)
            mocked("desktop.fixture_ui.default_store", return_value=Path("private"))
            mocked("desktop.fixture_ui.platform.system", return_value="Windows")
            ask = mocked("tkinter.messagebox.askyesno", side_effect=[False, True])
            thread = mocked("desktop.fixture_ui.Thread")
            add_fixture_panel(Mock(), Path("fixture"))
            thread.assert_not_called()
            store.install.assert_not_called()
            commands = [call.kwargs["command"] for call in button.call_args_list]
            for command in commands[:4]:
                command()
                thread.call_args.kwargs["target"]()
                frame.after.call_args.args[1]()
            self.assertEqual([call.args for call in store.install.call_args_list],
                             [("A", Path("fixture/A/platform-check.exe")),
                              ("B", Path("fixture/B/platform-check.exe"))])
            store.launch.assert_called_once_with()
            store.rollback.assert_called_once_with()
            self.assertIn("当前：A（0.1.0）；可回退：B（0.2.0）", status.set.call_args.args[0])
            commands[4]()
            store.uninstall.assert_not_called()
            commands[4]()
            thread.call_args.kwargs["target"]()
            frame.after.call_args.args[1]()
            store.uninstall.assert_called_once_with()
            self.assertEqual(ask.call_count, 2)
            self.assertEqual(ask.call_args.kwargs["default"], "no")
            self.assertIn("当前：未安装；可回退：无", status.set.call_args.args[0])
            self.assertIn("保留测试存档", status.set.call_args.args[0])
