from contextlib import contextmanager, ExitStack
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from desktop import app
from desktop.fixture_ui import add_fixture_panel


class FixtureDownloadUI(unittest.TestCase):
    def test_network_lookup_only_on_confirmation_and_worker_keeps_launch_separate(self):
        frame, status, store = Mock(), Mock(), Mock()
        store.state.side_effect = [(None, None), ("A", None)]
        download = Mock()
        with ExitStack() as context:
            def mocked(name, **kw):
                return context.enter_context(patch(name, **kw))

            mocked("tkinter.ttk.LabelFrame", return_value=frame)
            mocked("tkinter.StringVar", return_value=status)
            mocked("tkinter.ttk.Label")
            buttons = mocked("tkinter.ttk.Button")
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
            ask = mocked("tkinter.messagebox.askyesno", side_effect=[False, True])
            worker = mocked("desktop.fixture_ui.Thread")
            add_fixture_panel(Mock(), None, download=download)
            commands = {call.kwargs["name"]: call.kwargs["command"] for call in buttons.call_args_list}
            self.assertNotIn("install_a", commands)
            download.assert_not_called()
            commands["download_a"]()
            worker.assert_not_called()
            commands["download_a"]()
            commands["download_b"]()  # Busy, no extra prompt or worker.
            self.assertEqual(ask.call_count, 2)
            worker.assert_called_once()
            worker.call_args.kwargs["target"]()
            frame.after.call_args.args[1]()
            download.assert_called_once_with(store, "A")
            store.launch.assert_not_called()
            self.assertIn("当前：A（0.1.0）", status.set.call_args.args[0])

    def test_failed_download_does_not_change_store(self):
        try:
            from tuf.api.exceptions import RepositoryError
        except ImportError:
            self.skipTest("requires TUF")

        @contextmanager
        def updater(*args):
            yield object()

        store = Mock()
        with patch.object(app, "trusted_updater", updater), patch(
            "platform_core.fixture_download.stage_fixture", side_effect=RepositoryError("invalid TUF")
        ):
            with self.assertRaisesRegex(ValueError, "没有切换"):
                app.download_fixture_into_store(store, "B", feed="https://fixture.invalid/",
                                                root=Path("root"), cache=Path("cache"))
        store.install.assert_not_called()
        store.launch.assert_not_called()

    def test_installs_while_verified_scratch_exists_and_removes_scratch(self):
        try:
            from platform_core.fixture_download import stage_fixture
        except ImportError:
            self.skipTest("requires TUF")

        @contextmanager
        def updater(*args):
            yield object()

        def stage(updater, slot, work):
            path = work / "platform-check.exe"
            path.write_bytes(b"verified fixture stub")
            return path

        def install(slot, path):
            self.assertEqual(slot, "B")
            self.assertEqual(path.read_bytes(), b"verified fixture stub")

        store = Mock()
        store.install.side_effect = install
        with patch.object(app, "trusted_updater", updater), patch(
            "platform_core.fixture_download.stage_fixture", stage
        ):
            app.download_fixture_into_store(store, "B", feed="https://fixture.invalid/",
                                           root=Path("root"), cache=Path("cache"))
        self.assertFalse(store.install.call_args.args[1].exists())
        store.launch.assert_not_called()
