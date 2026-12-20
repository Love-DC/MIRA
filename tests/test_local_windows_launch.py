"""Application identity, publisher and launch boundaries with a synthetic ZIP."""
import asyncio
from contextlib import nullcontext
import gc
from dataclasses import asdict, replace
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, get_ident
from time import monotonic, sleep
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch
from zipfile import ZipFile

from desktop.app import make_window
from platform_core.local_windows_approval import LocalWindowsTestLaunch, read_local_windows_approval
from platform_core.version_store import CachedRelease, VersionStore
from platform_core import windows_game_install as installer


def digest(data):
    return sha256(data).hexdigest()


class LocalWindowsLaunchTest(TestCase):
    def setUp(self):
        scratch = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.store = VersionStore(scratch / "version-store", "mira-test-game", "preview")
        self.row = {"app_id": self.store.app_id, "channel": self.store.channel}
        self.other = {"app_id": "unbroken-frontier", "channel": "preview"}
        self.pin = "1" * 64
        self.contents = {"game.exe": b"never executed test bytes", "data/rules": b"fixture rules"}
        package = scratch / "synthetic.zip"
        with ZipFile(package, "w") as archive:
            for name, data in self.contents.items():
                archive.writestr(name, data)
        package_bytes = package.read_bytes()
        self.zip_sha = digest(package_bytes)
        (self.store.blobs / self.zip_sha).write_bytes(package_bytes)
        (self.store.home / "installed").mkdir(mode=0o700)
        self.tree = self.store.home / "installed" / self.zip_sha
        for name, data in self.contents.items():
            path = self.tree / name
            path.parent.mkdir(mode=0o700, exist_ok=True, parents=True)
            path.write_bytes(data)
        self.zip_record = CachedRelease("1.0", 1, "zip", self.zip_sha, len(package_bytes))
        self.set_active(self.zip_record)
        self.approval_file = scratch / "local-test-approval.json"
        self.config = self.approval(self.pin)
        self.save = scratch / "save-test-marker"
        self.save.write_text("preserve")

    def set_active(self, record):
        # A fake install can publish while Tk reads the pointer. Match the real
        # commit's atomic publication instead of truncating the live JSON file.
        with TemporaryDirectory(dir=self.store.home) as scratch:
            self.store._commit(record, None, record.sequence, Path(scratch))

    def approval(self, pin):
        data = {
            "schema": 1, "scope": "mira-local-windows-test", **self.row,
            "platform": "windows", "arch": "x86_64", "publisher_sha256": pin,
            "entrypoint": "game.exe", "versions": [{"sequence": 1, "sha256": self.zip_sha,
            "sidecars": {"data/rules": digest(self.contents["data/rules"])}}],
        }
        raw = json.dumps(data).encode()
        self.approval_file.write_bytes(raw)
        approval = read_local_windows_approval(self.approval_file, expected_sha256=digest(raw))
        return LocalWindowsTestLaunch(approval, self.store, 1)

    def signed_fixture(self, path, *, expected_sha256, publisher_sha256):
        self.assertEqual(path, self.tree / "game.exe")
        self.assertEqual(expected_sha256, digest(self.contents["game.exe"]))
        if publisher_sha256 != self.pin:
            raise ValueError("test signature does not match publisher")

    def test_explicit_launch_uses_exact_entry_and_cooperating_store_lease(self):
        initial = self.store.pointer.read_bytes()
        def process(*args, **kwargs):
            self.assertTrue((self.store.home / ".writer").exists())
            with self.assertRaises(RuntimeError), self.store._writer():
                self.fail("second cooperating writer entered during process start")
        with (patch.object(installer, "os", SimpleNamespace(name="nt")),
              patch.object(installer, "verify_installer", side_effect=self.signed_fixture) as signature,
              patch.object(installer.subprocess, "Popen", side_effect=process) as start):
            start.assert_not_called()
            self.assertTrue(self.config.available(self.row))
            self.assertFalse(self.config.available(self.other))
            self.assertFalse(self.config.available(dict(self.row, channel="stable")))
            self.config.start(dict(self.row, command="ignored", path="ignored"))
            start.assert_called_once_with([str(self.tree / "game.exe")], cwd=self.tree, shell=False)
            signature.assert_called_once()
        self.assertFalse((self.store.home / ".writer").exists())
        self.assertEqual(self.store.pointer.read_bytes(), initial)
        self.assertEqual(self.save.read_text(), "preserve")

    def test_refuses_wrong_identity_pin_tampered_file_and_changed_active(self):
        original = self.store.pointer.read_bytes()
        with (patch.object(installer, "os", SimpleNamespace(name="nt")),
              patch.object(installer, "verify_installer", side_effect=self.signed_fixture),
              patch.object(installer.subprocess, "Popen") as start):
            with self.assertRaisesRegex(ValueError, "not approved"):
                self.config.start(self.other)
            with self.assertRaisesRegex(ValueError, "publisher"):
                self.approval("2" * 64).start(self.row)
            (self.tree / "data/rules").write_bytes(b"tampered")
            with self.assertRaisesRegex(ValueError, "sidecar"):
                self.config.start(self.row)
            (self.tree / "data/rules").write_bytes(self.contents["data/rules"])
            (self.tree / "game.exe").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "executable"):
                self.config.start(self.row)
            (self.tree / "game.exe").write_bytes(self.contents["game.exe"])
            self.assertEqual(self.store.pointer.read_bytes(), original)
            self.set_active(CachedRelease("2.0", 2, "zip", self.zip_sha, self.zip_record.size))
            advanced = self.store.pointer.read_bytes()
            self.assertFalse(self.config.available(self.row))
            with self.assertRaisesRegex(ValueError, "differs from the explicit approval"):
                self.config.start(self.row)
            self.assertEqual(self.store.pointer.read_bytes(), advanced)
            start.assert_not_called()
        self.assertEqual(self.save.read_text(), "preserve")

    def test_platform_gate_and_unexpected_install_tree_members(self):
        with (patch.object(installer, "os", SimpleNamespace(name="posix")),
              patch.object(installer.subprocess, "Popen") as start):
            self.assertFalse(self.config.available(self.row))
            with self.assertRaisesRegex(OSError, "requires the Windows test mode"):
                self.config.start(self.row)
            start.assert_not_called()
        dll = self.tree / "unexpected.dll"
        dll.write_bytes(b"not approved")
        with (patch.object(installer, "os", SimpleNamespace(name="nt")),
              patch.object(installer, "verify_installer") as signature,
              patch.object(installer.subprocess, "Popen") as start):
            with self.assertRaisesRegex(ValueError, "installed files differ"):
                self.config.start(self.row)
            dll.unlink()
            signature.assert_not_called()
            start.assert_not_called()

    def test_rejects_uncoordinated_active_change_during_signature_check(self):
        def change_active(path, **kwargs):
            self.signed_fixture(path, **kwargs)
            self.set_active(CachedRelease("2.0", 2, "zip", self.zip_sha, self.zip_record.size))
        with (patch.object(installer, "os", SimpleNamespace(name="nt")),
              patch.object(installer, "verify_installer", side_effect=change_active),
              patch.object(installer.subprocess, "Popen") as start):
            with self.assertRaisesRegex(ValueError, "version changed during verification"):
                self.config.start(self.row)
            start.assert_not_called()
        self.assertFalse((self.store.home / ".writer").exists())
        self.assertEqual(self.store.state()["current"].sequence, 2)

    def test_refuses_an_externally_writable_hardlink_alias(self):
        alias = self.save.with_name("entry-alias")
        try:
            os.link(self.tree / "game.exe", alias)
        except (OSError, NotImplementedError):
            self.skipTest("filesystem does not support hardlinks")
        with (patch.object(installer, "os", SimpleNamespace(name="nt")),
              patch.object(installer, "verify_installer", side_effect=self.signed_fixture),
              patch.object(installer.subprocess, "Popen") as start):
            with self.assertRaisesRegex(ValueError, "writable alias"):
                self.config.start(self.row)
            start.assert_not_called()
        self.assertEqual(alias.read_bytes(), self.contents["game.exe"])

    def approved_rollback_state(self):
        first = self.zip_record
        records = {1: first}
        sidecars = {1: digest(self.contents["data/rules"])}
        for sequence in (2, 3):
            data = f"fixture-{sequence}".encode()
            package = self.store.home / f"input-{sequence}.zip"
            with ZipFile(package, "w") as archive:
                archive.writestr("game.exe", data)
                archive.writestr("data/rules", data)
            raw = package.read_bytes()
            record = CachedRelease(f"{sequence}.0", sequence, "zip", digest(raw), len(raw))
            records[sequence] = record
            sidecars[sequence] = digest(data)
            (self.store.blobs / record.sha256).write_bytes(raw)
            installed = self.store.home / "installed" / record.sha256
            (installed / "data").mkdir(mode=0o700, parents=True)
            installed.chmod(0o700)
            (installed / "game.exe").write_bytes(data)
            (installed / "data/rules").write_bytes(data)
        document = json.loads(self.approval_file.read_bytes())
        document["versions"] = [
            dict(sequence=r.sequence, sha256=r.sha256, sidecars={"data/rules": sidecars[r.sequence]})
            for r in records.values()]
        raw = json.dumps(document).encode()
        self.approval_file.write_bytes(raw)
        approval = read_local_windows_approval(self.approval_file, expected_sha256=digest(raw))
        config = LocalWindowsTestLaunch(approval, self.store, 3)
        self.rollback_pointer(records[3], records[1])
        return config, records

    def rollback_pointer(self, current, previous):
        self.store.pointer.write_text(json.dumps({**self.row, "current": asdict(current),
                                                  "previous": asdict(previous), "highest": 3}))

    def test_explicit_rollback_switches_only_to_the_shown_approved_version(self):
        config, records = self.approved_rollback_state()
        def installed_files():
            home = self.store.home / "installed"
            return {p.relative_to(home): p.read_bytes() for p in home.rglob("*") if p.is_file()}
        before = installed_files()
        with (patch.object(installer, "os", SimpleNamespace(name="nt")),
              patch.object(installer, "verify_installer", side_effect=self.signed_fixture),
              patch.object(installer.subprocess, "Popen") as start):
            self.assertIsNone(config.rollback_candidate(self.other))
            self.assertIsNone(config.rollback_candidate(dict(self.row, channel="stable")))
            shown = config.rollback_candidate(self.row)
            self.assertEqual(shown, (records[3], records[1]))
            result = asyncio.run(config.rollback(self.row, shown))
            self.assertTrue(result.available(self.row))
            self.assertFalse(config.available(self.row))
            start.assert_not_called()
        self.assertEqual(self.store.state(), {"current": records[1], "previous": records[3], "highest": 3})
        self.assertEqual(installed_files(), before)
        self.assertEqual(self.save.read_text(), "preserve")

    def test_rollback_rejects_replaced_or_tampered_previous_instead_of_selecting_it(self):
        config, records = self.approved_rollback_state()
        with (patch.object(installer, "os", SimpleNamespace(name="nt")),
              patch.object(installer, "verify_installer", side_effect=self.signed_fixture) as signer,
              patch.object(installer.subprocess, "Popen") as start):
            shown = config.rollback_candidate(self.row)
            unrelated_digest = CachedRelease("2.0", 2, "zip", records[1].sha256, records[1].size)
            self.rollback_pointer(records[3], unrelated_digest)
            self.assertIsNone(config.rollback_candidate(self.row))
            self.rollback_pointer(records[3], records[2])
            with self.assertRaisesRegex(ValueError, "已显示的回退版本不再可用"):
                asyncio.run(config.rollback(self.row, shown))
            self.assertEqual(self.store.state()["previous"], records[2])
            signer.assert_not_called()

            self.rollback_pointer(records[3], records[1])
            path = self.tree / "data/rules"
            path.write_bytes(b"tampered")
            with self.assertRaisesRegex(ValueError, "sidecar"):
                asyncio.run(config.rollback(self.row, shown))
            self.assertEqual(self.store.state()["current"], records[3])
            path.write_bytes(self.contents["data/rules"])

            def shift_while_verifying(path, **kwargs):
                self.signed_fixture(path, **kwargs)
                self.rollback_pointer(records[3], records[2])
            signer.side_effect = shift_while_verifying
            with self.assertRaisesRegex(ValueError, "回退校验期间活动版本记录发生变化"):
                asyncio.run(config.rollback(self.row, shown))
            self.assertEqual(self.store.state()["current"], records[3])
            self.assertEqual(self.store.state()["previous"], records[2])
            start.assert_not_called()
        self.assertEqual(self.save.read_text(), "preserve")

    def test_uninstall_removes_only_confirmed_app_versions_and_preserves_saves_mods_and_cache(self):
        config, records = self.approved_rollback_state()
        mods = self.save.with_name("private-mod-fixture")
        other = self.save.with_name("other-app-fixture")
        mods.write_bytes(b"keep mods")
        other.write_bytes(b"keep other")
        home = self.store.home / "installed"
        with (patch.object(installer, "os", SimpleNamespace(name="nt")),
              patch.object(installer.subprocess, "Popen") as process):
            self.assertIsNone(config.uninstall_candidate(self.other))
            self.assertIsNone(config.uninstall_candidate(dict(self.row, channel="stable")))
            shown = config.uninstall_candidate(self.row)
            self.assertEqual(shown, (records[3], records[1], 3))
            result = config.uninstall(self.row, shown)
            self.assertEqual(result.removed, (records[3].sha256, records[1].sha256))
            self.assertEqual(result.remaining, ())
            self.assertEqual(result.highest, 3)
            self.assertIsNone(config.uninstall_candidate(self.row))
            process.assert_not_called()
        self.assertEqual(self.store.state(), {"current": None, "previous": None, "highest": 3})
        self.assertFalse((home / records[3].sha256).exists())
        self.assertFalse((home / records[1].sha256).exists())
        self.assertTrue((home / records[2].sha256).is_dir())
        self.assertTrue(all((self.store.blobs / r.sha256).is_file() for r in records.values()))
        self.assertEqual(self.save.read_text(), "preserve")
        self.assertEqual(mods.read_bytes(), b"keep mods")
        self.assertEqual(other.read_bytes(), b"keep other")

    def test_uninstall_refuses_stale_or_unknown_contents_and_reports_partial_without_retry(self):
        config, records = self.approved_rollback_state()
        home = self.store.home / "installed"
        added = self.tree / "unapproved.txt"
        with (patch.object(installer, "os", SimpleNamespace(name="nt")),
              patch.object(installer.subprocess, "Popen") as process):
            shown = config.uninstall_candidate(self.row)
            self.rollback_pointer(records[3], records[2])
            with self.assertRaisesRegex(ValueError, "已显示的卸载版本不再可用"):
                config.uninstall(self.row, shown)
            self.assertEqual(self.store.state()["previous"], records[2])
            self.rollback_pointer(records[3], records[1])
            added.write_bytes(b"preserve unknown")
            with self.assertRaisesRegex(ValueError, "installed files differ"):
                config.uninstall(self.row, shown)
            self.assertEqual(self.store.state()["current"], records[3])
            self.assertEqual(added.read_bytes(), b"preserve unknown")
            self.assertTrue(all((home / r.sha256).is_dir() for r in records.values()))
            added.unlink()

            commit = self.store._commit

            def add_file_after_deactivation(*args):
                commit(*args)
                added.write_bytes(b"late unknown")

            with patch.object(self.store, "_commit", side_effect=add_file_after_deactivation):
                result = config.uninstall(self.row, shown)
                self.assertEqual(result.removed, (records[3].sha256,))
                self.assertEqual(result.remaining, (records[1].sha256,))
                self.assertEqual(result.highest, 3)
            self.assertEqual(self.store.state(), {"current": None, "previous": None, "highest": 3})
            self.assertEqual(added.read_bytes(), b"late unknown")
            self.assertEqual((self.tree / "game.exe").read_bytes(), self.contents["game.exe"])
            self.assertIsNone(config.uninstall_candidate(self.row))
            process.assert_not_called()
        self.assertEqual(self.save.read_text(), "preserve")

    def test_existing_window_button_copies_only_current_app_id(self):
        import tkinter as tk

        ids = ("extra-long-identity-for-clear-copying-012345678901234567890123", "unbroken-frontier")
        rows = [{"app_id": app_id, "channel": "preview"} for app_id in ids]
        try:
            root, listing, _, actions = make_window(rows)
        except tk.TclError:
            if os.environ.get("MIRA_TEST_TK") == "1":
                raise
            self.skipTest("requires a desktop Tk display")
        try:
            root.update()
            detail = listing.master.grid_slaves(row=1, column=1)[0]
            button = detail.grid_slaves(row=1, column=0)[0].nametowidget("copy_app_id")
            self.assertTrue(button.winfo_viewable())
            button.invoke()
            self.assertEqual(root.clipboard_get(), ids[0])
            listing.selection_clear(0, "end")
            listing.selection_set(1)
            listing.event_generate("<<ListboxSelect>>")
            root.update()
            button.invoke()
            self.assertEqual(root.clipboard_get(), ids[1])
            help_button = listing.master.nametowidget("preview_help")
            help_button.invoke()
            self.assertTrue(button.instate(["disabled"]))
            button.invoke()
            self.assertEqual(root.clipboard_get(), ids[1])
            help_button.invoke()
            listing.selection_clear(0, "end")
            listing.event_generate("<<ListboxSelect>>")
            root.update()
            self.assertTrue(button.instate(["disabled"]))
            self.assertTrue(all(action.instate(["disabled"]) for action in actions))
        finally:
            root.destroy()

    def test_existing_window_button_copies_short_status_for_selected_app_only(self):
        import tkinter as tk

        gc.collect()
        config, records = self.approved_rollback_state()
        self.set_active(records[1])
        feed = Mock(side_effect=AssertionError("copy must not contact the release source"))
        host = replace(config, sequence=1, install_sequence=2, open_updater=feed)
        with (
            patch("desktop.steam_shortcuts.is_windows", return_value=True),
            patch.object(installer, "os", SimpleNamespace(name="nt")),
            patch.object(installer.subprocess, "Popen") as launch,
        ):
            try:
                root, listing, _, actions = make_window([self.row, self.other], local_windows_test_launch=host)
            except tk.TclError:
                if os.environ.get("MIRA_TEST_TK") == "1":
                    raise
                self.skipTest("requires a desktop Tk display")
            try:
                root.update()
                detail = listing.master.grid_slaves(row=1, column=1)[0]
                identity = detail.grid_slaves(row=1, column=0)[0]
                support = identity.nametowidget("copy_app_status")
                self.assertTrue(support.winfo_viewable())
                self.assertTrue(support.instate(["!disabled"]))
                support.invoke()
                report = root.clipboard_get()
                self.assertEqual(report.splitlines(), [
                    "应用：mira-test-game", "应用 ID：mira-test-game", "渠道：测试渠道",
                    "当前版本：1.0（发行序号 1）", "状态：可更新到获批发行序号 2",
                ])
                for secret in (str(self.store.home), self.zip_sha, self.pin, "game.exe", "save-test-marker"):
                    self.assertNotIn(secret, report)
                listing.selection_clear(0, "end")
                listing.selection_set(1)
                support.invoke()
                self.assertEqual(root.clipboard_get(), report)  # never copy stale status between rows
                listing.event_generate("<<ListboxSelect>>")
                root.update()
                support.invoke()
                expected = ["应用：Unbroken Frontier", "应用 ID：unbroken-frontier", "渠道：测试渠道",
                            "状态：仅展示，未开放安装或启动"]
                self.assertEqual(root.clipboard_get().splitlines(), expected)
                help_button = listing.master.nametowidget("preview_help")
                help_button.invoke()
                self.assertTrue(support.instate(["disabled"]))
                support.invoke()
                self.assertEqual(root.clipboard_get().splitlines(), expected)
                self.assertTrue(all(action.instate(["disabled"]) for action in actions))
                self.assertEqual(self.store.state()["current"], records[1])
                self.assertEqual(self.save.read_text(), "preserve")
                feed.assert_not_called()
                launch.assert_not_called()
            finally:
                root.destroy()

    def test_existing_window_button_disambiguates_catalog_channels(self):
        import tkinter as tk

        rows = [{"app_id": "unbroken-frontier", "channel": channel} for channel in ("stable", "preview")]
        try:
            root, listing, title, actions = make_window(rows)
        except tk.TclError:
            if os.environ.get("MIRA_TEST_TK") == "1":
                raise
            self.skipTest("requires a desktop Tk display")
        try:
            root.update()
            self.assertEqual(listing.get(0, "end"), ("Unbroken Frontier（稳定）", "Unbroken Frontier（测试）"))
            description = listing.master.grid_slaves(row=1, column=1)[0].nametowidget("description")
            for index, channel in enumerate(("稳定渠道", "测试渠道")):
                listing.selection_clear(0, "end")
                listing.selection_set(index)
                listing.event_generate("<<ListboxSelect>>")
                root.update()
                self.assertEqual(title.get(), "Unbroken Frontier")
                self.assertIn("渠道：" + channel, description.get("1.0", "end"))
                self.assertTrue(all(action.instate(["disabled"]) for action in actions))
        finally:
            root.destroy()

    def test_existing_window_button_enter_inspects_and_escape_returns_without_launching(self):
        import tkinter as tk

        gc.collect()
        with (
            patch("desktop.steam_shortcuts.is_windows", return_value=True),
            patch.object(installer, "os", SimpleNamespace(name="nt")),
            patch.object(installer.subprocess, "Popen") as launch,
        ):
            try:
                root, listing, _, actions = make_window([self.other, self.row], local_windows_test_launch=self.config)
            except tk.TclError:
                if os.environ.get("MIRA_TEST_TK") == "1":
                    raise
                self.skipTest("requires a desktop Tk display")
            try:
                root.geometry("545x400")
                root.update()
                shell = listing.master
                detail = shell.grid_slaves(row=1, column=1)[0].nametowidget("description")
                listing.selection_clear(0, "end")
                listing.selection_set(1)
                listing.event_generate("<<ListboxSelect>>")
                listing.focus_force()
                root.update()
                self.assertIs(root.focus_get(), listing)
                self.assertTrue(actions[1].instate(["!disabled"]))
                listing.event_generate("<Return>")
                root.update()
                self.assertIs(root.focus_get(), detail)
                self.assertEqual(listing.curselection(), (1,))
                self.assertIn("ID：mira-test-game", detail.get("1.0", "end"))
                detail.event_generate("<Escape>")
                root.update()
                self.assertIs(root.focus_get(), listing)
                self.assertEqual(listing.curselection(), (1,))
                self.assertTrue(actions[1].instate(["!disabled"]))

                shell.nametowidget("preview_help").invoke()
                root.update()
                self.assertIs(root.focus_get(), detail)
                self.assertIn("应用库按 Enter", detail.get("1.0", "end"))
                detail.event_generate("<Escape>")
                root.update()
                self.assertIs(root.focus_get(), listing)
                self.assertIn("ID：mira-test-game", detail.get("1.0", "end"))

                listing.selection_clear(0, "end")
                listing.event_generate("<<ListboxSelect>>")
                listing.event_generate("<Return>")
                root.update()
                self.assertIs(root.focus_get(), listing)
                self.assertTrue(all(action.instate(["disabled"]) for action in actions))
                self.assertEqual(self.store.state()["current"], self.zip_record)
                launch.assert_not_called()
            finally:
                root.destroy()

    def test_existing_window_button_inline_find_jumps_to_exact_library_row(self):
        import tkinter as tk

        gc.collect()
        rows = [{"app_id": f"fixture-{i:02d}", "channel": "preview"} for i in range(36)]
        rows.extend([self.row, dict(self.row, channel="stable")])
        with (
            patch("desktop.steam_shortcuts.is_windows", return_value=True),
            patch.object(installer, "os", SimpleNamespace(name="nt")),
            patch.object(installer.subprocess, "Popen") as launch,
        ):
            try:
                root, listing, _, actions = make_window(rows, local_windows_test_launch=self.config)
            except tk.TclError:
                if os.environ.get("MIRA_TEST_TK") == "1":
                    raise
                self.skipTest("requires a desktop Tk display")
            try:
                root.geometry("545x400")
                root.update()
                shell = listing.master
                open_button = shell.nametowidget("catalog_header.open_library_lookup")
                lookup = shell.nametowidget("inline_lookup")
                query = lookup.nametowidget("app_query")
                find = lookup.nametowidget("find_next")
                result = lookup.nametowidget("lookup_result")
                detail = shell.grid_slaves(row=1, column=1)[0].nametowidget("description")

                def click(button):
                    self.assertTrue(button.winfo_viewable())
                    x, y = button.winfo_width() // 2, button.winfo_height() // 2
                    button.event_generate("<Enter>", x=x, y=y)
                    button.event_generate("<ButtonPress-1>", x=x, y=y)
                    root.update()
                    button.event_generate("<ButtonRelease-1>", x=x, y=y)
                    root.update()

                listing.focus_force()
                root.update()
                self.assertFalse(lookup.winfo_ismapped())
                click(open_button)
                self.assertTrue(lookup.winfo_viewable())
                self.assertIs(root.focus_get(), query)
                self.assertIsNone(root.grab_current())
                query.insert(0, " MIRA-TEST-GAME ")
                click(find)
                self.assertEqual(listing.curselection(), (36,))
                self.assertIn("渠道：测试渠道", detail.get("1.0", "end"))
                self.assertIsNotNone(listing.bbox(36))
                self.assertTrue(actions[1].instate(["!disabled"]))
                self.assertEqual(result.cget("text"), "1/2")
                query.event_generate("<Return>")
                root.update()
                self.assertEqual(listing.curselection(), (37,))
                self.assertIn("渠道：稳定渠道", detail.get("1.0", "end"))
                self.assertTrue(actions[1].instate(["disabled"]))
                self.assertEqual(result.cget("text"), "2/2")

                query.delete(0, "end")
                query.insert(0, "absent game")
                click(find)
                self.assertEqual(result.cget("text"), "未找到")
                self.assertEqual(listing.curselection(), (37,))
                query.event_generate("<Escape>")
                root.update()
                self.assertFalse(lookup.winfo_ismapped())
                self.assertIs(root.focus_get(), listing)
                self.assertEqual(listing.curselection(), (37,))
                listing.event_generate("<Control-f>")
                root.update()
                self.assertTrue(lookup.winfo_viewable())
                self.assertIs(root.focus_get(), query)
                self.assertEqual(listing.size(), len(rows))
                self.assertEqual(self.store.state()["current"], self.zip_record)
                launch.assert_not_called()
            finally:
                root.destroy()

    def test_existing_window_button_search_filters_to_local_lifecycle_entries(self):
        import tkinter as tk

        gc.collect()
        placeholders = [{"app_id": f"fixture-{i:02d}", "channel": "preview"} for i in range(8)]
        rows = placeholders + [
            dict(self.row, channel="stable"), self.row, self.other,
            {"app_id": "platform-check", "channel": "preview"},
        ]
        for with_actions in (True, False):
            with (
                self.subTest(configured_lifecycle=with_actions),
                patch.object(installer.subprocess, "Popen") as launch,
                patch.object(LocalWindowsTestLaunch, "install") as install,
                patch("desktop.fixture_ui.default_store", return_value=self.store.home / "isolated-fixture"),
                patch("desktop.fixture_ui.FixtureStore.install") as fixture_install,
            ):
                args = dict(
                    local_windows_test_launch=self.config if with_actions else None,
                    platform_check_dir=self.store.home / "configured-fixture" if with_actions else None,
                    trusted=True,
                )
                try:
                    root, listing, _, _ = make_window(rows, **args)
                except tk.TclError:
                    if os.environ.get("MIRA_TEST_TK") == "1":
                        raise
                    self.skipTest("requires native Tk display")
                try:
                    root.geometry("545x400")
                    root.update()
                    lookup = listing.master.nametowidget("inline_lookup")
                    query = lookup.nametowidget("app_query")
                    selected = listing.master.grid_slaves(row=1, column=1)[0].nametowidget("description")
                    listing.focus_force()
                    root.update()
                    listing.event_generate("<Control-f>")
                    root.update()
                    only = lookup.nametowidget("only_managed_entries")
                    self.assertTrue(only.winfo_viewable())
                    self.assertTrue(only.instate(["!selected"]))
                    only.invoke()
                    self.assertEqual(listing.curselection(), (0,))  # Turning the option on doesn't jump.
                    notice = lookup.nametowidget("lookup_result")

                    def find(term):
                        query.focus_set()
                        query.delete(0, "end")
                        query.insert(0, term)
                        query.event_generate("<Return>")
                        root.update()

                    if with_actions:
                        find("")
                        self.assertEqual(listing.curselection(), (9,))
                        self.assertIn("渠道：测试渠道", selected.get("1.0", "end"))
                        find("")
                        self.assertEqual(listing.curselection(), (11,))
                        self.assertIn("Platform Check", selected.get("1.0", "end"))
                        find("mira-test-game")
                        self.assertEqual(listing.curselection(), (9,))
                        self.assertEqual(notice.cget("text"), "1/1")
                    before = listing.curselection(), selected.get("1.0", "end")
                    find("unbroken-frontier" if with_actions else "")
                    self.assertEqual(notice.cget("text"), "未找到可安装或启动的条目")
                    self.assertEqual((listing.curselection(), selected.get("1.0", "end")), before)
                    only.invoke()
                    find("mira-test-game")
                    self.assertEqual(listing.curselection(), (8,))
                    self.assertIn("渠道：稳定渠道", selected.get("1.0", "end"))
                    self.assertEqual(listing.size(), len(rows))
                    self.assertEqual(self.store.state()["current"], self.zip_record)
                    launch.assert_not_called()
                    install.assert_not_called()
                    fixture_install.assert_not_called()
                finally:
                    root.destroy()

    def test_existing_window_button_library_page_keys_move_selection_and_details(self):
        import tkinter as tk

        gc.collect()
        rows = [{"app_id": f"fixture-{i:02d}", "channel": "preview"} for i in range(36)]
        rows.extend([self.row, dict(self.row, channel="stable")])
        with (
            patch("desktop.steam_shortcuts.is_windows", return_value=True),
            patch.object(installer, "os", SimpleNamespace(name="nt")),
            patch.object(installer.subprocess, "Popen") as launch,
        ):
            try:
                root, listing, title, actions = make_window(rows, local_windows_test_launch=self.config)
            except tk.TclError:
                if os.environ.get("MIRA_TEST_TK") == "1":
                    raise
                self.skipTest("requires a desktop Tk display")
            try:
                root.geometry("545x400")
                root.update()
                listing.focus_force()
                root.update()
                page = sum(listing.bbox(i) is not None for i in range(listing.size()))
                self.assertGreater(page, 1)
                self.assertLess(page, listing.size() - 1)

                def key(name, expected):
                    listing.event_generate(f"<{name}>")
                    root.update()
                    self.assertEqual(listing.curselection(), (expected,))
                    self.assertEqual(listing.index("active"), expected)
                    self.assertIsNotNone(listing.bbox(expected))
                    self.assertIs(root.focus_get(), listing)
                    self.assertEqual(title.get(), rows[expected]["app_id"])

                key("Next", page)
                key("Prior", 0)
                key("Prior", 0)
                key("End", len(rows) - 1)
                body = listing.master.grid_slaves(row=1, column=1)[0].nametowidget("description")
                self.assertIn("渠道：稳定渠道", body.get("1.0", "end"))
                self.assertTrue(actions[1].instate(["disabled"]))
                key("Next", len(rows) - 1)
                key("Up", len(rows) - 2)  # Native one-row keys still work.
                self.assertIn("渠道：测试渠道", body.get("1.0", "end"))
                self.assertTrue(actions[1].instate(["!disabled"]))
                key("Home", 0)
                listing.event_generate("<Control-f>")
                root.update()
                query = listing.master.nametowidget("inline_lookup.app_query")
                self.assertIs(root.focus_get(), query)
                query.insert(0, "fixture")
                query.icursor("end")
                query.event_generate("<Home>")
                root.update()
                self.assertEqual(query.index("insert"), 0)
                self.assertEqual(listing.curselection(), (0,))
                self.assertEqual(self.store.state()["current"], self.zip_record)
                launch.assert_not_called()
            finally:
                root.destroy()

    def test_existing_window_button_catalog_scrollbar_reaches_last_preview_entry(self):
        import tkinter as tk

        gc.collect()
        rows = [{"app_id": f"fixture-{i:02d}", "channel": "preview"} for i in range(40)]
        try:
            root, listing, title, actions = make_window(rows)
        except tk.TclError:
            if os.environ.get("MIRA_TEST_TK") == "1":
                raise
            self.skipTest("requires a desktop Tk display")
        try:
            root.geometry("545x400")
            root.update()
            scrollbar = listing.master.nametowidget("catalog_scroll")
            self.assertTrue(scrollbar.winfo_viewable())
            self.assertGreaterEqual(scrollbar.winfo_rootx(), listing.winfo_rootx() + listing.winfo_width())
            self.assertLess(scrollbar.get()[1], 1.0)
            listing.tk.call(scrollbar.cget("command"), "moveto", "1")
            root.update()
            self.assertGreater(scrollbar.get()[0], 0.0)
            self.assertEqual(scrollbar.get()[1], 1.0)
            self.assertIsNotNone(listing.bbox(len(rows) - 1))
            listing.selection_clear(0, "end")
            listing.selection_set(len(rows) - 1)
            listing.event_generate("<<ListboxSelect>>")
            root.update()
            self.assertEqual(title.get(), "fixture-39")
            self.assertTrue(all(action.instate(["disabled"]) for action in actions))
        finally:
            root.destroy()

    def test_existing_window_button_uninstall_requires_confirmation_and_keeps_save(self):
        import tkinter as tk
        gc.collect()
        try:
            probe = tk.Tk()
        except tk.TclError:
            if os.environ.get("MIRA_TEST_TK") == "1":
                raise
            self.skipTest("requires a desktop Tk display")
        probe.destroy()

        config, records = self.approved_rollback_state()
        with (patch.object(installer, "os", SimpleNamespace(name="nt")),
              patch("tkinter.messagebox.askyesno", side_effect=[False, True]) as confirm,
              patch.object(installer.subprocess, "Popen") as process):
            root, listing, _, actions = make_window([self.other, self.row], local_windows_test_launch=config)
            try:
                button = actions[0].master.nametowidget("uninstall_approved_test")
                root.update()
                self.assertTrue(button.instate(["disabled"]))
                listing.selection_clear(0, "end")
                listing.selection_set(1)
                listing.event_generate("<<ListboxSelect>>")
                root.update()
                self.assertFalse(button.instate(["disabled"]))
                button.invoke()
                self.assertEqual(self.store.state()["current"], records[3])
                self.assertEqual(confirm.call_args.kwargs["default"], "no")
                text = confirm.call_args.args[1]
                for required in ("3.0", "1.0", "存档", "MOD", "缓存", "MIRA"):
                    self.assertIn(required, text)
                self.assertTrue((self.tree / "game.exe").is_file())
                button.invoke()
                detail = listing.master.grid_slaves(row=1, column=1)[0].nametowidget("description")
                deadline = monotonic() + 3
                while monotonic() < deadline:
                    root.update()
                    if "已卸载测试版本" in detail.get("1.0", "end"):
                        break
                    sleep(0.01)
                self.assertIn("已卸载测试版本", detail.get("1.0", "end"))
                self.assertTrue(button.instate(["disabled"]))
                self.assertIsNone(self.store.state()["current"])
                self.assertEqual(self.save.read_text(), "preserve")
                process.assert_not_called()
            finally:
                for callback in root.tk.splitlist(root.tk.call("after", "info")):
                    root.after_cancel(callback)
                root.destroy()

    def test_existing_window_button_exposes_only_approved_rollback_without_starting(self):
        import tkinter as tk
        gc.collect()
        try:
            probe = tk.Tk()
        except tk.TclError:
            if os.environ.get("MIRA_TEST_TK") == "1":
                raise
            self.skipTest("requires a desktop Tk display")
        probe.destroy()

        config, records = self.approved_rollback_state()
        started, release = Event(), Event()
        caller = get_ident()
        perform_rollback = LocalWindowsTestLaunch.rollback

        async def held_rollback(host, row, shown):
            self.assertNotEqual(get_ident(), caller)
            self.assertEqual(row, self.row)
            started.set()
            if not release.wait(3):
                raise OSError("fixture synchronization timeout")
            return await perform_rollback(host, row, shown)

        root, listing, _, actions = make_window([self.other, self.row], local_windows_test_launch=config)
        self.addCleanup(root.destroy)
        self.addCleanup(release.set)
        rollback = actions[1].master.nametowidget("rollback_approved_test")
        root.update()
        self.assertTrue(rollback.instate(["disabled"]))
        with (patch.object(installer, "os", SimpleNamespace(name="nt")),
              patch.object(installer, "verify_installer", side_effect=self.signed_fixture),
              patch.object(installer.subprocess, "Popen") as start,
              patch.object(LocalWindowsTestLaunch, "rollback", new=held_rollback)):
            def select(i):
                listing.selection_clear(0, "end")
                listing.selection_set(i)
                listing.event_generate("<<ListboxSelect>>")
                root.update()

            def detail():
                return listing.master.grid_slaves(row=1, column=1)[0].nametowidget("description").get("1.0", "end")

            select(1)
            self.assertFalse(rollback.instate(["disabled"]))

            def change_selection_during_confirmation(*_args, **_kwargs):
                select(0)
                return True

            with patch("tkinter.messagebox.askyesno", side_effect=change_selection_during_confirmation):
                rollback.invoke()
            self.assertFalse(started.is_set())
            self.assertEqual(self.store.state()["current"], records[3])
            self.assertNotIn("正在验证并回退", detail())
            select(1)
            self.assertFalse(rollback.instate(["disabled"]))

            with patch("tkinter.messagebox.askyesno", side_effect=[False, True]) as confirm:
                rollback.invoke()
                self.assertFalse(started.is_set())
                self.assertEqual(self.store.state()["current"], records[3])
                self.assertNotIn("正在验证并回退", detail())
                self.assertFalse(rollback.instate(["disabled"]))
                request = confirm.call_args
                self.assertIn(f"当前版本：{records[3].version}（发行序号 {records[3].sequence}）", request.args[1])
                self.assertIn(f"回退目标：{records[1].version}（发行序号 {records[1].sequence}）", request.args[1])
                self.assertIn("测试渠道", request.args[1])
                self.assertEqual(request.kwargs, {"parent": root, "default": "no"})
                rollback.invoke()
                self.assertEqual(confirm.call_count, 2)
            self.assertTrue(started.wait(1))
            self.assertIn(f"正在验证并回退到获批版本 {records[1].version}", detail())
            self.assertTrue(rollback.instate(["disabled"]))
            self.assertEqual(self.store.state()["current"], records[3])
            select(0)
            self.assertIn("unbroken-frontier", detail())
            self.assertNotIn("已回退", detail())
            release.set()
            select(1)
            deadline = monotonic() + 3
            while monotonic() < deadline:
                root.update()
                if "已回退到获批版本，未启动" in detail():
                    break
                sleep(0.01)
            self.assertIn(f"已回退到获批版本，未启动。当前版本：{records[1].version}", detail())
            self.assertEqual(self.store.state()["current"], records[1])
            self.assertFalse(actions[1].instate(["disabled"]))
            start.assert_not_called()

    def test_existing_window_button_detail_shows_installed_identity_and_approved_update(self):
        import tkinter as tk

        gc.collect()
        try:
            probe = tk.Tk()
        except tk.TclError:
            if os.environ.get("MIRA_TEST_TK") == "1":
                raise
            self.skipTest("requires a desktop Tk display")
        probe.destroy()

        config, records = self.approved_rollback_state()
        self.set_active(records[1])
        for with_offer in (False, True):
            with (
                self.subTest(with_offer=with_offer),
                patch.object(installer, "os", SimpleNamespace(name="nt")),
                patch.object(installer.subprocess, "Popen") as launch,
            ):
                open_updater = Mock(side_effect=AssertionError("detail must not refresh the feed"))
                host = replace(config, sequence=1, install_sequence=2 if with_offer else None,
                               open_updater=open_updater)
                root, listing, _, actions = make_window([self.row, self.other], local_windows_test_launch=host)
                try:
                    root.update()
                    body = listing.master.grid_slaves(row=1, column=1)[0].nametowidget("description")
                    detail = body.get("1.0", "end")
                    self.assertIn(f"当前：{records[1].version}（发行序号 1）", detail)
                    self.assertIn(("发行序号 2 已获本地批准，可更新" if with_offer
                                   else "当前没有可用的获批更新"), detail)
                    self.assertEqual(actions[0].instate(["!disabled"]), with_offer)
                    self.assertTrue(actions[1].instate(["!disabled"]))

                    listing.selection_clear(0, "end")
                    listing.selection_set(1)
                    listing.event_generate("<<ListboxSelect>>")
                    root.update()
                    self.assertNotIn("当前：", body.get("1.0", "end"))
                    self.assertTrue(all(button.instate(["disabled"]) for button in actions))
                    self.assertEqual(self.store.state()["current"], records[1])
                    open_updater.assert_not_called()
                    launch.assert_not_called()
                finally:
                    root.destroy()

    def test_approved_windows_small_window_exposes_full_lifecycle_buttons(self):
        import tkinter as tk

        gc.collect()
        config, records = self.approved_rollback_state()
        with TemporaryDirectory(dir=self.store.home) as scratch:
            self.store._commit(records[2], records[1], 2, Path(scratch))
        host = replace(config, sequence=2, install_sequence=3, open_updater=nullcontext)
        real_tk = tk.Tk
        for scale in (4 / 3, 2.0):
            with self.subTest(tk_scaling=scale):
                def scaled_tk():
                    root = real_tk()
                    root.tk.call("tk", "scaling", scale)
                    return root

                try:
                    with patch("tkinter.Tk", side_effect=scaled_tk):
                        root, _, _, actions = make_window([self.row], local_windows_test_launch=host)
                except tk.TclError:
                    if os.environ.get("MIRA_TEST_TK") == "1":
                        raise
                    self.skipTest("requires a desktop Tk display")
                try:
                    root.geometry("545x400")
                    root.update()
                    footer = actions[0].master
                    controls = actions + [
                        footer.nametowidget("rollback_approved_test"),
                        footer.nametowidget("uninstall_approved_test"),
                    ]
                    self.assertEqual([c.cget("text") for c in controls],
                                     ["更新已批准版本", "启动已批准测试版", "回退已批准版本", "卸载测试版"])
                    bounds = (root.winfo_rootx(), root.winfo_rooty(), root.winfo_width(), root.winfo_height())
                    observations = []
                    for ctrl in controls:
                        x = ctrl.winfo_rootx() - bounds[0]
                        y = ctrl.winfo_rooty() - bounds[1]
                        observations.append((ctrl.winfo_name(), x, y, ctrl.winfo_width(),
                                             ctrl.winfo_height(), ctrl.winfo_reqwidth()))
                        self.assertTrue(ctrl.winfo_viewable())
                        self.assertTrue(ctrl.instate(["!disabled"]))
                    print(f"MIRA_APPROVED_LAYOUT scaling={scale:.2f} window={bounds[2:]} controls={observations}")
                    for name, x, y, width, height, requested in observations:
                        with self.subTest(control=name):
                            self.assertGreaterEqual(width, requested)
                            self.assertGreaterEqual(x, 0)
                            self.assertGreaterEqual(y, 0)
                            self.assertLessEqual(x + width, bounds[2])
                            self.assertLessEqual(y + height, bounds[3])
                    self.assertEqual(self.store.state()["current"], records[2])
                finally:
                    root.destroy()

    def test_existing_window_button_verifies_installed_files_without_launching_or_repairing(self):
        import tkinter as tk

        gc.collect()
        current = self.store.state()["current"]
        with (
            patch.object(installer, "os", SimpleNamespace(name="nt")),
            patch.object(installer, "verify_installer", side_effect=self.signed_fixture) as publisher_check,
            patch.object(installer.subprocess, "Popen") as launch,
            patch.object(LocalWindowsTestLaunch, "install") as install,
        ):
            try:
                root, listing, _, actions = make_window([self.other, self.row], local_windows_test_launch=self.config)
            except tk.TclError:
                if os.environ.get("MIRA_TEST_TK") == "1":
                    raise
                self.skipTest("requires a desktop Tk display")
            try:
                root.geometry("545x400")
                root.update()
                detail = listing.master.grid_slaves(row=1, column=1)[0]
                body = detail.nametowidget("description")
                button = detail.nametowidget("verify_approved_installed_files")
                self.assertFalse(button.winfo_ismapped())
                button.invoke()
                publisher_check.assert_not_called()

                listing.selection_clear(0, "end")
                listing.selection_set(1)
                listing.event_generate("<<ListboxSelect>>")
                root.update()
                self.assertTrue(button.winfo_viewable())
                publisher_check.assert_not_called()

                def click_and_read(text):
                    self.assertTrue(button.instate(["!disabled"]))
                    x, y = button.winfo_width() // 2, button.winfo_height() // 2
                    button.event_generate("<Enter>", x=x, y=y)
                    button.event_generate("<ButtonPress-1>", x=x, y=y)
                    root.update()
                    button.event_generate("<ButtonRelease-1>", x=x, y=y)
                    root.update()
                    deadline = monotonic() + 3
                    while monotonic() < deadline:
                        root.update()
                        label = body.get("1.0", "end")
                        if text in label and button.instate(["!disabled"]):
                            return label
                        sleep(0.01)
                    self.fail(text)

                click_and_read("已安装版本 1.0 校验通过。没有启动应用。")
                publisher_check.assert_called_once_with(
                    self.tree / "game.exe", expected_sha256=digest(self.contents["game.exe"]),
                    publisher_sha256=self.pin,
                )

                for member in ("game.exe", "data/rules"):
                    with self.subTest(member=member):
                        damaged = self.tree / member
                        damaged.write_bytes(b"damaged without consent")
                        try:
                            label = click_and_read("已安装文件未通过校验。")
                            self.assertIn("未启动或修复", label)
                            self.assertNotIn(str(self.tree), label)
                            self.assertNotIn(self.pin, label)
                            self.assertEqual(damaged.read_bytes(), b"damaged without consent")
                            self.assertEqual(publisher_check.call_count, 1)
                        finally:
                            damaged.write_bytes(self.contents[member])

                self.assertEqual(self.store.state()["current"], current)
                self.assertEqual(self.save.read_text(), "preserve")
                install.assert_not_called()
                launch.assert_not_called()
                self.assertTrue(actions[1].instate(["!disabled"]))
            finally:
                for callback in root.tk.splitlist(root.tk.call("after", "info")):
                    root.after_cancel(callback)
                root.destroy()

    def test_existing_window_button_checks_approved_install_free_space_without_downloading(self):
        import tkinter as tk
        from shutil import disk_usage
        from desktop.app import _format_disk_space

        gc.collect()
        config, records = self.approved_rollback_state()
        self.set_active(records[1])
        feed = Mock(side_effect=AssertionError("space check must not open the release feed"))
        host = replace(config, sequence=1, install_sequence=2, open_updater=feed)
        ui_thread = get_ident()
        observed = []
        measured = []

        def read_space(directory):
            observed.append((directory, get_ident()))
            if len(observed) > 1:
                raise OSError("simulated volume query failure")
            usage = disk_usage(directory)  # actual Windows volume query, not a canned byte count
            measured.append(usage.free)
            return usage

        with (
            patch.object(installer, "os", SimpleNamespace(name="nt")),
            patch("platform_core.local_windows_approval.disk_usage", side_effect=read_space),
            patch.object(LocalWindowsTestLaunch, "install") as install,
            patch.object(installer.subprocess, "Popen") as launch,
        ):
            try:
                root, listing, _, controls = make_window([self.other, self.row], local_windows_test_launch=host)
            except tk.TclError:
                if os.environ.get("MIRA_TEST_TK") == "1":
                    raise
                self.skipTest("requires a desktop Tk display")
            try:
                root.update()
                detail = listing.master.grid_slaves(row=1, column=1)[0]
                body = detail.nametowidget("description")
                space = detail.nametowidget("approved_install_space")
                self.assertFalse(space.winfo_ismapped())
                self.assertTrue(space.instate(["disabled"]))
                space.invoke()
                self.assertEqual(observed, [])

                listing.selection_clear(0, "end")
                listing.selection_set(1)
                listing.event_generate("<<ListboxSelect>>")
                root.update()
                self.assertTrue(space.winfo_viewable())
                self.assertTrue(space.instate(["!disabled"]))
                self.assertEqual(observed, [])

                def wait_for(text):
                    deadline = monotonic() + 3
                    while monotonic() < deadline:
                        root.update()
                        if text in body.get("1.0", "end"):
                            return body.get("1.0", "end")
                        sleep(0.01)
                    self.fail(text)

                space.invoke()
                description = wait_for("安装盘剩余：")
                self.assertEqual(len(measured), 1)
                self.assertGreater(measured[0], 0)
                self.assertIn(_format_disk_space(measured[0]), description)
                self.assertIn("不是下载大小或安装所需空间", description)
                self.assertNotIn(str(self.store.home), description)
                self.assertTrue(controls[0].instate(["!disabled"]))

                space.invoke()
                description = wait_for("无法读取安装盘可用空间。")
                self.assertIn("未开始下载或安装", description)
                self.assertNotIn("simulated volume query failure", description)
                self.assertTrue(controls[0].instate(["!disabled"]))
                self.assertEqual([item[0] for item in observed], [self.store.home, self.store.home])
                self.assertTrue(all(worker != ui_thread for _, worker in observed))
                self.assertEqual(self.store.state()["current"], records[1])
                feed.assert_not_called()
                install.assert_not_called()
                launch.assert_not_called()
            finally:
                for callback in root.tk.splitlist(root.tk.call("after", "info")):
                    root.after_cancel(callback)
                root.destroy()

    def test_existing_window_button_distinguishes_unreachable_approved_source(self):
        import tkinter as tk
        try:
            from tuf.api.exceptions import RepositoryError
            from platform_core.https_transport import ReleaseSourceUnavailable
        except ImportError:
            self.skipTest("requires TUF")

        gc.collect()
        config, records = self.approved_rollback_state()
        self.set_active(records[1])
        unreachable = ReleaseSourceUnavailable("private.example.invalid:504")
        rejected = RepositoryError("signature not accepted")
        check = Mock(side_effect=[unreachable, rejected])
        host = replace(config, sequence=1, install_sequence=2, open_updater=check)
        with (
            patch.object(LocalWindowsTestLaunch, "install") as install,
            patch.object(installer.subprocess, "Popen") as launch,
        ):
            try:
                root, listing, _, _ = make_window([self.row, self.other], local_windows_test_launch=host)
            except tk.TclError:
                if os.environ.get("MIRA_TEST_TK") == "1":
                    raise
                self.skipTest("requires a desktop Tk display")
            try:
                root.update()
                detail = listing.master.grid_slaves(row=1, column=1)[0]
                body = detail.nametowidget("description")
                candidate = detail.nametowidget("approved_offer_info")
                self.assertTrue(candidate.winfo_viewable())
                self.assertTrue(candidate.instate(["!disabled"]))
                check.assert_not_called()

                def click_and_read(marker):
                    candidate.invoke()
                    deadline = monotonic() + 5
                    while monotonic() < deadline:
                        root.update()
                        visible = body.get("1.0", "end")
                        if marker in visible and candidate.instate(["!disabled"]):
                            return visible
                        sleep(0.02)
                    self.fail(f"{marker!r} not shown: {visible!r}")

                offline = click_and_read("已获批准的发行源暂时无法连接")
                self.assertIn("重新查看候选版本", offline)
                self.assertIn("未下载或安装制品", offline)
                self.assertNotIn("private.example.invalid", offline)
                check.assert_called_once()
                invalid = click_and_read("无法核实当前获批的候选版本信息")
                self.assertNotIn("无法连接", invalid)
                self.assertNotIn("signature not accepted", invalid)
                self.assertEqual(check.call_count, 2)
                listing.selection_clear(0, "end")
                listing.selection_set(1)
                listing.event_generate("<<ListboxSelect>>")
                root.update()
                self.assertFalse(candidate.winfo_ismapped())
                self.assertIn("目前没有通过 MIRA 提供的发行安装包", body.get("1.0", "end"))
                self.assertEqual(self.store.state()["current"], records[1])
                install.assert_not_called()
                launch.assert_not_called()
            finally:
                for callback in root.tk.splitlist(root.tk.call("after", "info")):
                    root.after_cancel(callback)
                root.destroy()

    def test_existing_window_button_failed_update_verifies_original_before_claiming_recovery(self):
        import tkinter as tk

        gc.collect()
        config, records = self.approved_rollback_state()
        self.set_active(records[1])
        feed = Mock(side_effect=AssertionError("isolated failure fixture must not use a real feed"))
        host = replace(config, sequence=1, install_sequence=2, open_updater=feed)
        attempts = []
        sidecar = self.tree / "data" / "rules"

        async def fail_candidate(current, row, offer, *, on_local_verification=None):
            attempts.append(offer.sequence)
            if len(attempts) == 2:
                # Independent damage occurs while the new candidate is failing.
                sidecar.write_bytes(b"corruption during failed update")
            raise ValueError("the approved candidate was rejected")

        with (
            patch("desktop.steam_shortcuts.is_windows", return_value=True),
            patch.object(installer, "os", SimpleNamespace(name="nt")),
            patch.object(installer, "verify_installer", side_effect=self.signed_fixture) as publisher_check,
            patch.object(installer.subprocess, "Popen") as launch,
            patch.object(LocalWindowsTestLaunch, "install", new=fail_candidate),
        ):
            try:
                root, listing, _, actions = make_window([self.row], local_windows_test_launch=host)
            except tk.TclError:
                if os.environ.get("MIRA_TEST_TK") == "1":
                    raise
                self.skipTest("requires a desktop Tk display")
            try:
                root.update()
                detail = listing.master.grid_slaves(row=1, column=1)[0]
                body = detail.nametowidget("description")
                support = detail.grid_slaves(row=1, column=0)[0].nametowidget("copy_app_status")
                update = actions[0]
                support.invoke()
                self.assertNotIn("本次更新", root.clipboard_get())

                def click_and_wait(text):
                    self.assertTrue(update.instate(["!disabled"]))
                    x, y = update.winfo_width() // 2, update.winfo_height() // 2
                    update.event_generate("<Enter>", x=x, y=y)
                    update.event_generate("<ButtonPress-1>", x=x, y=y)
                    root.update()
                    update.event_generate("<ButtonRelease-1>", x=x, y=y)
                    root.update()
                    deadline = monotonic() + 3
                    while monotonic() < deadline:
                        root.update()
                        label = body.get("1.0", "end")
                        if text in label and update.instate(["!disabled"]):
                            return label
                        sleep(0.01)
                    self.fail(text)

                healthy = click_and_wait("原版本 1.0 已重新通过校验，可继续手动启动。")
                self.assertIn("未确认更新到发行序号 2", healthy)
                support.invoke()
                verified_report = root.clipboard_get()
                self.assertEqual(verified_report.splitlines()[-1], "本次更新：未确认完成；原版本已重新通过校验。")
                self.assertEqual(attempts, [2])
                self.assertEqual(self.store.state()["current"], records[1])
                publisher_check.assert_called_once_with(
                    self.tree / "game.exe", expected_sha256=digest(self.contents["game.exe"]),
                    publisher_sha256=self.pin,
                )

                damaged = click_and_wait("未确认原版本仍可用")
                self.assertIn("未确认更新到发行序号 2", damaged)
                self.assertNotIn("可继续手动启动", damaged)
                self.assertNotIn(str(self.tree), damaged)
                self.assertNotIn(self.pin, damaged)
                support.invoke()
                unconfirmed_report = root.clipboard_get()
                self.assertEqual(unconfirmed_report.splitlines()[-1], "本次更新：未确认完成；未确认原版本仍可用。")
                for report in (verified_report, unconfirmed_report):
                    for secret in (str(self.tree), self.pin, self.zip_sha, "game.exe",
                                   "the approved candidate was rejected", "corruption during failed update"):
                        self.assertNotIn(secret, report)
                self.assertEqual(self.store.state()["current"], records[1])
                self.assertEqual(sidecar.read_bytes(), b"corruption during failed update")
                self.assertEqual(publisher_check.call_count, 1)
                self.assertEqual(attempts, [2, 2])
                self.assertEqual(self.save.read_text(), "preserve")
                feed.assert_not_called()
                launch.assert_not_called()
            finally:
                for callback in root.tk.splitlist(root.tk.call("after", "info")):
                    root.after_cancel(callback)
                root.destroy()

    def test_existing_window_button_empty_catalog_explains_existing_windows_entry(self):
        import tkinter as tk

        for trusted, expected in ((False, "当前本地目录没有应用。"),
                                  (True, "已验证的签名目录没有应用。")):
            with self.subTest(trusted=trusted), patch("desktop.steam_shortcuts.is_windows", return_value=True):
                try:
                    root, listing, _, actions = make_window([], trusted=trusted)
                except tk.TclError:
                    if os.environ.get("MIRA_TEST_TK") == "1":
                        raise
                    self.skipTest("requires a desktop Tk display")
                try:
                    root.update()
                    shell = listing.master
                    detail = shell.grid_slaves(row=1, column=1)[0].nametowidget("description")
                    steam = shell.grid_slaves(row=5, column=0)[0]
                    self.assertEqual(listing.size(), 0)
                    self.assertFalse(listing.curselection())
                    self.assertGreater(len(actions), 0)
                    self.assertTrue(all(action.instate(["disabled"]) for action in actions))
                    self.assertTrue(steam.winfo_viewable())
                    self.assertEqual(steam.cget("text"), "Steam 快捷方式")
                    description = detail.get("1.0", "end")
                    self.assertIn(expected, description)
                    self.assertIn("Steam 快捷方式", description)
                    self.assertNotIn("未加载", description)
                    self.assertNotIn("未找到", description)
                finally:
                    root.destroy()

    def test_existing_window_button_checks_platform_candidate_only_on_explicit_request(self):
        import tkinter as tk

        from platform_core.https_transport import ReleaseSourceUnavailable
        from platform_core.signed_release import SignedReleaseInfo

        def open_window(**options):
            with patch("desktop.steam_shortcuts.is_windows", return_value=True):
                try:
                    return make_window([self.row], **options)
                except tk.TclError:
                    if os.environ.get("MIRA_TEST_TK") == "1":
                        raise
                    self.skipTest("requires a desktop Tk display")

        def widgets(root, listing):
            detail = listing.master.grid_slaves(row=1, column=1)[0]
            return (detail.nametowidget("description"), detail.nametowidget("check_mira_candidate"),
                    listing.master.nametowidget("preview_help"))

        root, listing, _, _ = open_window()
        try:
            root.update()
            body, button, help_button = widgets(root, listing)
            self.assertFalse(button.winfo_ismapped())
            help_button.invoke()
            root.update()
            self.assertTrue(button.winfo_viewable())
            self.assertTrue(button.instate(["disabled"]))
            self.assertIn("未配置经独立批准的 MIRA 候选版本。没有联网。", body.get("1.0", "end"))
        finally:
            root.destroy()

        source = Mock(side_effect=[
            SignedReleaseInfo("4-test", 4, 12345),
            ReleaseSourceUnavailable("internal host https://not-for-support.invalid/"),
            ValueError("internal rejection details and local/cache/root.json"),
        ])
        root, listing, _, actions = open_window(platform_update_check=source)
        try:
            root.update()
            body, button, help_button = widgets(root, listing)
            source.assert_not_called()
            self.assertFalse(button.winfo_ismapped())
            help_button.invoke()
            root.update()
            source.assert_not_called()
            self.assertTrue(button.winfo_viewable())
            self.assertIn("MIRA 本身（不是应用更新）", body.get("1.0", "end"))
            self.assertTrue(all(action.instate(["disabled"]) for action in actions))

            def click_and_wait(expected):
                x, y = button.winfo_width() // 2, button.winfo_height() // 2
                button.event_generate("<Enter>", x=x, y=y)
                button.event_generate("<ButtonPress-1>", x=x, y=y)
                root.update()
                button.event_generate("<ButtonRelease-1>", x=x, y=y)
                deadline = monotonic() + 3
                while monotonic() < deadline:
                    root.update()
                    current = body.get("1.0", "end")
                    if expected in current and button.instate(["!disabled"]):
                        return current
                    sleep(0.01)
                self.fail(expected)

            result = click_and_wait("已核对候选：4-test（发行序号 4）")
            self.assertIn("12345 字节", result)
            self.assertIn("未下载、安装或运行安装器", result)
            source.assert_called_once_with()
            self.assertNotIn("4-test", click_and_wait("已批准的 MIRA 源暂时无法连接"))
            result = click_and_wait("无法确认签名清单与独立批准的候选一致")
            self.assertNotIn("internal", result)
            self.assertNotIn("local/cache", result)
            self.assertNotIn("not-for-support", result)
            self.assertEqual(source.call_count, 3)
            help_button.invoke()
            root.update()
            self.assertFalse(button.winfo_ismapped())
        finally:
            for callback in root.tk.splitlist(root.tk.call("after", "info")):
                root.after_cancel(callback)
            root.destroy()

    def test_existing_window_button_retains_failed_update_until_explicit_retry(self):
        import tkinter as tk
        gc.collect()
        try:
            probe = tk.Tk()
        except tk.TclError:
            if os.environ.get("MIRA_TEST_TK") == "1":
                raise
            self.skipTest("requires a desktop Tk display")
        probe.destroy()

        config, records = self.approved_rollback_state()
        self.set_active(records[1])
        host = replace(config, sequence=1, install_sequence=2, open_updater=nullcontext)
        other = dict(self.row, channel="stable" if self.row["channel"] == "preview" else "preview")
        original_candidate = LocalWindowsTestLaunch.install_candidate
        attempts = []

        def candidate(current, row):
            if row == other:
                return SimpleNamespace(sequence=4, expected_state=(None, None, 0))
            return original_candidate(current, row)

        async def simulated_install(current, row, offer, *, on_local_verification=None):
            attempts.append((row["app_id"], row["channel"], offer.sequence))
            if row == other:
                return current
            if attempts.count((self.row["app_id"], self.row["channel"], 2)) == 1:
                raise OSError("disposable install failure")
            self.set_active(records[2])
            return replace(current, sequence=2)

        with (patch("desktop.steam_shortcuts.is_windows", return_value=True),
              patch.object(installer, "os", SimpleNamespace(name="nt")),
              patch.object(installer, "verify_installer", side_effect=self.signed_fixture),
              patch.object(LocalWindowsTestLaunch, "install_candidate", new=candidate),
              patch.object(LocalWindowsTestLaunch, "install", new=simulated_install),
              patch.object(installer.subprocess, "Popen") as launch):
            root, listing, _, actions = make_window([self.row, other], local_windows_test_launch=host)
            try:
                detail = listing.master.grid_slaves(row=1, column=1)[0]
                body = detail.nametowidget("description")
                support = detail.grid_slaves(row=1, column=0)[0].nametowidget("copy_app_status")

                def select(i):
                    listing.selection_clear(0, "end")
                    listing.selection_set(i)
                    listing.event_generate("<<ListboxSelect>>")
                    root.update()

                def wait_for_text(expected):
                    deadline = monotonic() + 3
                    while monotonic() < deadline:
                        root.update()
                        if expected in body.get("1.0", "end"):
                            return
                        sleep(0.01)
                    self.fail(f"version status not shown: {expected}")

                actions[0].invoke()
                wait_for_text("未确认更新到发行序号 2")
                self.assertIn("若「更新已批准版本」仍可用，可手动重试", body.get("1.0", "end"))
                self.assertIn("未自动重试或启动", body.get("1.0", "end"))
                self.assertEqual(self.store.state()["current"], records[1])
                self.assertTrue(actions[0].instate(["!disabled"]))
                select(1)
                self.assertNotIn("未确认更新到发行序号 2", body.get("1.0", "end"))
                actions[0].invoke()
                wait_for_text("已安装批准版本，未启动")
                support.invoke()
                self.assertNotIn("本次更新", root.clipboard_get())
                select(0)
                support.invoke()
                self.assertIn("本次更新：未确认完成", root.clipboard_get())
                self.assertIn("未确认更新到发行序号 2", body.get("1.0", "end"))
                self.assertTrue(actions[0].instate(["!disabled"]))
                self.assertEqual(len(attempts), 2)
                actions[0].invoke()
                wait_for_text("已更新到获批发行序号 2，未启动")
                support.invoke()
                result_lines = [line for line in root.clipboard_get().splitlines() if line.startswith("本次更新")]
                self.assertEqual(result_lines, ["本次更新：已切换到获批版本，未启动。"])
                self.assertNotIn("未确认更新到发行序号 2", body.get("1.0", "end"))
                self.assertEqual(attempts, [(self.row["app_id"], self.row["channel"], 2),
                                            (other["app_id"], other["channel"], 4),
                                            (self.row["app_id"], self.row["channel"], 2)])
                self.assertEqual(self.store.state()["current"], records[2])
                launch.assert_not_called()
            finally:
                for callback in root.tk.splitlist(root.tk.call("after", "info")):
                    root.after_cancel(callback)
                root.destroy()

    def test_existing_window_button_hosts_install_without_blocking_other_rows(self):
        import tkinter as tk
        gc.collect()
        try:
            probe = tk.Tk()
        except tk.TclError:
            if os.environ.get("MIRA_TEST_TK") == "1":
                raise
            self.skipTest("requires a desktop Tk display")
        probe.destroy()

        config, records = self.approved_rollback_state()
        self.set_active(records[1])
        host = replace(config, sequence=1, install_sequence=2, open_updater=nullcontext)
        started, begin_verification, release = Event(), Event(), Event()
        tk_thread = get_ident()
        other_approved = {"app_id": "another-approved-test", "channel": "preview"}
        real_install_candidate = LocalWindowsTestLaunch.install_candidate
        real_uninstall_candidate = LocalWindowsTestLaunch.uninstall_candidate

        def install_candidate(current, selected):
            if selected == other_approved:
                return SimpleNamespace(sequence=4, expected_state=(None, None, 0))
            return real_install_candidate(current, selected)

        def uninstall_candidate(current, selected):
            if selected == other_approved:
                return (object(), None)
            return real_uninstall_candidate(current, selected)

        async def simulated_install(installing_host, selected, offer, *, on_local_verification):
            self.assertIs(installing_host, host)
            self.assertEqual(selected, self.row)
            self.assertEqual(offer.sequence, 2)
            self.assertNotEqual(get_ident(), tk_thread)
            started.set()
            if not begin_verification.wait(5):
                raise OSError("fixture download synchronization timeout")
            on_local_verification()
            if not release.wait(5):
                raise OSError("fixture synchronization timeout")
            self.set_active(records[2])
            return replace(installing_host, sequence=2)

        with (patch.object(installer, "os", SimpleNamespace(name="nt")),
              patch.object(LocalWindowsTestLaunch, "install", new=simulated_install),
              patch.object(LocalWindowsTestLaunch, "install_candidate", new=install_candidate),
              patch.object(LocalWindowsTestLaunch, "uninstall_candidate", new=uninstall_candidate),
              patch.object(installer.subprocess, "Popen") as process):
            root, listing, _, actions = make_window([self.other, self.row, other_approved], local_windows_test_launch=host)
            try:
                def wait_for(predicate):
                    until = monotonic() + 3
                    while monotonic() < until:
                        root.update()
                        if predicate():
                            return
                        sleep(0.01)
                    self.fail("fixture UI did not reach its expected state")

                def select(i):
                    listing.selection_clear(0, "end")
                    listing.selection_set(i)
                    listing.event_generate("<<ListboxSelect>>")
                    root.update()

                def detail():
                    return listing.master.grid_slaves(row=1, column=1)[0].nametowidget("description").get("1.0", "end")

                root.update()
                self.assertTrue(actions[0].instate(["disabled"]))
                select(1)
                self.assertIn("发行序号 2", detail())
                self.assertIn(f"当前：{records[1].version}", detail())
                self.assertIn("点击更新才会核验并下载", detail())
                self.assertEqual(actions[0].cget("text"), "更新已批准版本")
                self.assertFalse(actions[1].instate(["disabled"]))
                self.assertFalse(started.is_set())
                actions[0].invoke()
                wait_for(started.is_set)
                self.assertIn("正在验证并更新到获批发行序号 2", detail())
                self.assertIn("正在核验发行源与获取制品", detail())
                self.assertNotIn("制品已下载", detail())
                begin_verification.set()
                wait_for(lambda: "制品已下载。正在核验安装文件和发布者" in detail())
                self.assertNotIn("已更新到", detail())
                self.assertEqual(self.store.state()["current"], records[1])
                with patch("tkinter.messagebox.showinfo") as notice:
                    root.tk.call(root.protocol("WM_DELETE_WINDOW"))
                    notice.assert_called_once()
                    self.assertIn("完成后", notice.call_args.args[1])
                    self.assertTrue(root.winfo_exists())
                    self.assertTrue(actions[0].instate(["disabled"]))
                    self.assertEqual(self.store.state()["current"], records[1])
                select(0)  # The worker is still held here; Tk must remain usable.
                self.assertIn("unbroken-frontier", detail())
                self.assertNotIn("正在验证并更新到获批发行序号 2", detail())
                self.assertNotIn("制品已下载", detail())
                self.assertTrue(actions[0].instate(["disabled"]))
                self.assertEqual(self.store.state()["current"], records[1])
                select(2)
                uninstall = actions[0].master.nametowidget("uninstall_approved_test")
                self.assertIn("另一个版本操作正在进行", detail())
                self.assertTrue(actions[0].instate(["disabled"]))
                self.assertTrue(uninstall.instate(["disabled"]))
                release.set()
                wait_for(lambda: actions[0].instate(["!disabled"]) and uninstall.instate(["!disabled"]))
                self.assertEqual(listing.curselection(), (2,))
                self.assertIn("发行序号 4", detail())
                self.assertIn("点击安装才会核验并下载", detail())
                self.assertEqual(actions[0].cget("text"), "安装已批准版本")
                self.assertNotIn("已安装批准版本，未启动", detail())
                self.assertEqual(self.store.state()["current"], records[2])
                select(1)
                wait_for(lambda: "已更新到获批发行序号 2，未启动" in detail())
                self.assertTrue(actions[0].instate(["disabled"]))
                self.assertNotIn("可更新", detail())
                self.assertFalse(actions[1].instate(["disabled"]))
                process.assert_not_called()
                listing.master.nametowidget("preview_help").invoke()
                with patch.object(root, "destroy") as close, patch("tkinter.messagebox.showinfo") as notice:
                    root.tk.call(root.protocol("WM_DELETE_WINDOW"))
                    notice.assert_not_called()
                    close.assert_called_once()
            finally:
                begin_verification.set()
                release.set()
                for callback in root.tk.splitlist(root.tk.call("after", "info")):
                    root.after_cancel(callback)
                root.destroy()

    def test_existing_window_button_opens_only_the_selected_verified_install_folder(self):
        import tkinter as tk
        gc.collect()
        try:
            probe = tk.Tk()
        except tk.TclError:
            if os.environ.get("MIRA_TEST_TK") == "1":
                raise
            self.skipTest("requires a desktop Tk display")
        probe.destroy()

        opened = []
        started, release = Event(), Event()
        ui_thread = get_ident()
        real_open = LocalWindowsTestLaunch.open_install_folder

        def hold_open(host, row):
            self.assertNotEqual(get_ident(), ui_thread)
            started.set()
            if not release.wait(3):
                raise OSError("fixture synchronization timeout")
            return real_open(host, row)

        fake_windows = SimpleNamespace(name="nt", startfile=lambda path, verb: opened.append((path, verb)))
        with (patch.object(installer, "os", fake_windows),
              patch.object(installer, "verify_installer", side_effect=self.signed_fixture),
              patch.object(installer.subprocess, "Popen") as start,
              patch.object(LocalWindowsTestLaunch, "open_install_folder", new=hold_open)):
            root, listing, _, _ = make_window([self.other, self.row], local_windows_test_launch=self.config)

            def cleanup():
                release.set()
                for callback in root.tk.splitlist(root.tk.call("after", "info")):
                    root.after_cancel(callback)
                root.destroy()

            self.addCleanup(cleanup)
            detail = listing.master.grid_slaves(row=1, column=1)[0]
            folder = detail.grid_slaves(row=1, column=0)[0].nametowidget("open_approved_install_folder")

            def wait_notice(expected):
                body = detail.nametowidget("description")
                deadline = monotonic() + 3
                while monotonic() < deadline:
                    root.update()
                    if expected in body.get("1.0", "end"):
                        return
                    sleep(0.01)
                self.fail(f"folder operation notice missing: {expected}")
            root.update()  # Map the native list before generating its selection event.
            self.assertTrue(listing.winfo_ismapped())
            self.assertTrue(folder.instate(["disabled"]))
            folder.invoke()
            self.assertEqual(opened, [])
            listing.selection_clear(0, "end")
            listing.selection_set(1)
            self.assertEqual(listing.curselection(), (1,))
            listing.event_generate("<<ListboxSelect>>")
            root.update()
            self.assertFalse(folder.instate(["disabled"]))
            self.assertEqual(opened, [])
            listing.master.nametowidget("preview_help").invoke()
            self.assertTrue(folder.instate(["disabled"]))
            folder.invoke()
            self.assertEqual(opened, [])
            listing.master.nametowidget("preview_help").invoke()
            self.assertFalse(folder.instate(["disabled"]))
            folder.invoke()
            self.assertTrue(started.wait(1))
            wait_notice("正在核验安装目录")
            self.assertTrue(folder.instate(["disabled"]))
            self.assertEqual(opened, [])
            release.set()
            wait_notice("已请求打开安装目录")
            expected = self.tree
            self.assertEqual(opened, [(str(expected), "open")])
            self.assertFalse(folder.instate(["disabled"]))
            (expected / "game.exe").write_bytes(b"tampered")
            folder.invoke()
            wait_notice("无法打开安装目录")
            self.assertEqual(opened, [(str(expected), "open")])
            start.assert_not_called()

    def test_existing_window_button_only_for_selected_opt_in_version(self):
        import tkinter as tk
        gc.collect()
        try:
            probe = tk.Tk()
        except tk.TclError:
            if os.environ.get("MIRA_TEST_TK") == "1":
                raise
            self.skipTest("requires a desktop Tk display")
        probe.destroy()

        standard, _list, _name, controls = make_window([self.row])
        self.addCleanup(standard.destroy)
        self.assertTrue(controls[1].instate(["disabled"]))
        root, listing, _title, actions = make_window([self.other, self.row],
                                                      local_windows_test_launch=self.config)
        self.addCleanup(root.destroy)
        root.update()
        self.assertTrue(actions[1].instate(["disabled"]))
        with (patch.object(installer, "os", SimpleNamespace(name="nt")),
              patch.object(installer, "verify_installer", side_effect=self.signed_fixture),
              patch.object(installer.subprocess, "Popen") as start):
            listing.selection_clear(0)
            listing.selection_set(1)
            listing.event_generate("<<ListboxSelect>>")
            root.update()
            self.assertFalse(actions[1].instate(["disabled"]))
            start.assert_not_called()
            actions[1].invoke()
            start.assert_called_once()
            listing.selection_clear(1)
            listing.selection_set(0)
            listing.event_generate("<<ListboxSelect>>")
            root.update()
            self.assertTrue(actions[1].instate(["disabled"]))
            actions[1].invoke()
            start.assert_called_once()
