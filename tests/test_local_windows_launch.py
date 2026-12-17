"""Application identity, publisher and launch boundaries with a synthetic ZIP."""
from dataclasses import asdict
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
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
        self.store.pointer.write_text(json.dumps({**self.row, "current": asdict(record),
                                                  "previous": None, "highest": record.sequence}))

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

    def test_existing_window_button_only_for_selected_opt_in_version(self):
        import tkinter as tk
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
