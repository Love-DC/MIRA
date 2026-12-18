"""Drive the desktop's explicit fixture actions without requiring a display."""
from pathlib import Path
import unittest
from contextlib import ExitStack
from unittest.mock import Mock, patch

from desktop.fixture_ui import _next_action, add_fixture_panel


class FixtureInstallUi(unittest.TestCase):
    def test_installs_only_on_click_and_refreshes_after_rollback(self):
        frame, status = Mock(), Mock()
        store = Mock()
        store.state.side_effect = [
            (None, None), ("A", None), ("B", "A"), ("B", "A"), ("A", "B"), ("A", "B"), (None, None),
        ]
        store.launch.return_value = 0
        store.rollback.return_value = "A"
        with ExitStack() as ctx:
            def mocked(name, **kw):
                return ctx.enter_context(patch(name, **kw))

            mocked("tkinter.ttk.LabelFrame", return_value=frame)
            mocked("tkinter.StringVar", return_value=status)
            mocked("tkinter.ttk.Label")
            button = mocked("tkinter.ttk.Button", side_effect=lambda *a, **kw: Mock(name=kw["name"]))
            fixture_store = mocked("desktop.fixture_ui.FixtureStore", return_value=store)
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
            ask = mocked("tkinter.messagebox.askyesno", side_effect=[True, False, True])
            thread = mocked("desktop.fixture_ui.Thread")
            add_fixture_panel(Mock(), Path("fixture"))
            thread.assert_not_called()
            store.install.assert_not_called()
            commands = {call.kwargs["name"]: call.kwargs["command"] for call in button.call_args_list}
            self.assertTrue({"install_a", "install_b", "launch_installed", "rollback", "uninstall",
                             "open_fixture_folder"} <= commands.keys())
            commands["open_fixture_folder"]()
            thread.assert_not_called()
            store.open_install_folder.assert_not_called()
            for name in ("install_a", "install_b", "launch_installed", "rollback"):
                commands[name]()
                thread.call_args.kwargs["target"]()
                frame.after.call_args.args[1]()
            self.assertEqual([call.args for call in store.install.call_args_list],
                             [("A", Path("fixture/A/platform-check.exe")),
                              ("B", Path("fixture/B/platform-check.exe"))])
            store.launch.assert_called_once_with(expected_slot="B")
            store.rollback.assert_called_once_with(expected_state=("B", "A"))
            self.assertIn("当前：A（0.1.0）；可回退：B（0.2.0）", status.set.call_args.args[0])
            self.assertIn("回退到：A（0.1.0）", ask.call_args_list[0].args[1])
            store.open_install_folder.assert_not_called()
            commands["open_fixture_folder"]()
            thread.call_args.kwargs["target"]()
            frame.after.call_args.args[1]()
            fixture_store.assert_called_with(Path("private"), create=False)
            store.open_install_folder.assert_called_once_with("A")
            self.assertIn("没有启动测试应用", status.set.call_args.args[0])
            commands["uninstall"]()
            store.uninstall.assert_not_called()
            commands["uninstall"]()
            thread.call_args.kwargs["target"]()
            frame.after.call_args.args[1]()
            store.uninstall.assert_called_once_with(expected_state=("A", "B"))
            self.assertIn("当前：A（0.1.0）\n上个版本：B（0.2.0）", ask.call_args.args[1])
            self.assertEqual(ask.call_count, 3)
            self.assertEqual(ask.call_args.kwargs["default"], "no")
            self.assertIn("当前：未安装；可回退：无", status.set.call_args.args[0])
            self.assertIn("保留测试存档", status.set.call_args.args[0])

    def test_contextual_action_never_points_to_unavailable_source(self):
        a = {"slot": "A", "verified": True}
        b = {"slot": "B", "verified": True}
        broken = {"slot": "B", "verified": False}
        cases = [
            (None, None, True, False, "从这里开始：点「安装 / 切换 A」。"),
            (None, None, False, True, "从这里开始：点「可信源：下载并安装 A」。"),
            (None, None, False, False, "没有可用测试安装包。"),
            (a, None, True, False, "想试版本切换？点「安装 / 切换 B」。"),
            (a, None, False, False, "点「启动已安装版本」"),
            (b, a, False, False, "点「回退上个版本」返回 A。"),
            (b, None, True, False, "点「启动已安装版本」"),
            (broken, a, True, False, "点「安装 / 切换 B」修复当前版本。"),
            (broken, a, False, False, "点「回退上个版本」恢复可用版本。"),
            (broken, None, False, False, "此面板无法修复当前版本。"),
        ]
        for current, previous, bundled, online, expected in cases:
            with self.subTest(current=current, previous=previous, bundled=bundled, online=online):
                self.assertIn(expected, _next_action(current, previous, bundled=bundled, online=online))

    def test_retry_points_to_the_failed_slot_and_source_only_if_still_actionable(self):
        a = {"slot": "A", "version": "0.1.0", "verified": True}
        b = {"slot": "B", "version": "0.2.0", "verified": True}

        first_install = _next_action(None, None, bundled=True, online=True, failed_switch="B")
        self.assertIn("点「安装 / 切换 B」手动重试", first_install)
        self.assertNotIn("安装 / 切换 A", first_install)

        failed_update = _next_action(a, None, bundled=True, online=True, failed_switch="download-B")
        self.assertIn("可继续使用 A（0.1.0）", failed_update)
        self.assertIn("点「可信源：下载并安装 B」手动重试", failed_update)
        self.assertNotIn("安装 / 切换 B", failed_update)
        for active, online in ((b, True), (a, False)):
            with self.subTest(active=active, online=online):
                self.assertNotIn("手动重试", _next_action(
                    active, None, bundled=True, online=online, failed_switch="download-B"))

    def test_switch_failure_only_points_to_a_verified_current_version(self):
        a = {"slot": "A", "version": "0.1.0", "verified": True}
        self.assertIn("可继续使用 A（0.1.0）", _next_action(
            a, None, bundled=True, online=False, failed_switch="B"))
        for current in (None, {**a, "verified": False}):
            with self.subTest(current=current):
                self.assertNotIn("可继续使用", _next_action(
                    current, None, bundled=True, online=False, failed_switch="B"))
        self.assertNotIn("可继续使用", _next_action(a, None, bundled=True, online=False))
        b = {"slot": "B", "version": "0.2.0", "verified": True}
        with_previous = _next_action(b, a, bundled=False, online=True, failed_switch="download-A")
        self.assertIn("可继续使用 B（0.2.0）", with_previous)
        self.assertIn("点「回退上个版本」返回 A。", with_previous)
        self.assertNotIn("回退上个版本", _next_action(
            b, {**a, "verified": False}, bundled=False, online=True, failed_switch="download-A"))
