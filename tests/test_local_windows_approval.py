import json
from hashlib import sha256
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from platform_core.local_windows_approval import read_local_windows_approval
from platform_core.version_store import VersionStore


class LocalWindowsApprovalTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.file = self.root / "owner-local.json"
        self.ledger = VersionStore(self.root / "other-than-config", "independent-demo", "preview")
        self.plan = dict(schema=1, scope="mira-local-windows-test", app_id="independent-demo",
                         channel="preview", platform="windows", arch="x86_64",
                         publisher_sha256="a" * 64, entrypoint="demo.exe", versions=[
                            dict(sequence=1, sha256="b" * 64, sidecars={"data/demo.txt": "c" * 64}),
                            dict(sequence=2, sha256="d" * 64, sidecars={}),
                         ])

    def write_plan(self, obj=None):
        raw = json.dumps(self.plan if obj is None else obj).encode()
        self.file.write_bytes(raw)
        return sha256(raw).hexdigest()

    def load(self, pin):
        return read_local_windows_approval(self.file, expected_sha256=pin)

    def test_shared_independent_options_do_not_write_or_alias(self):
        approval = self.load(self.write_plan())
        first = approval.version_options(self.ledger, sequence=1)
        self.assertEqual(first, dict(platform="windows", arch="x86_64", approved_sequence=1,
                                     approved_sha256="b" * 64, entrypoint="demo.exe",
                                     publisher_sha256="a" * 64, sidecars={"data/demo.txt": "c" * 64}))
        first["sidecars"]["unexpected"] = "e" * 64
        self.assertEqual(approval.version_options(self.ledger, sequence=1)["sidecars"], {"data/demo.txt": "c" * 64})
        items = approval.uninstall_options(self.ledger, current=2, previous=1)["approvals"]
        self.assertEqual([(v.sequence, v.sha256) for v in items], [(2, "d" * 64), (1, "b" * 64)])
        self.assertFalse(self.ledger.pointer.exists())
        self.assertFalse((self.ledger.home / ".writer").exists())

    def test_modified_bytes_rejected_using_the_original_pin(self):
        pin = self.write_plan()
        self.plan["publisher_sha256"] = "f" * 64
        self.write_plan()
        with self.assertRaisesRegex(ValueError, "independent SHA-256"):
            self.load(pin)
        self.assertFalse(self.ledger.pointer.exists())

    def test_no_scope_defaults_or_remote_fields(self):
        for field, value in (("url", "https://example.invalid/"), ("command", "demo.exe"),
                             ("root", "feed-root.json"), ("default", True), ("scope", "catalog")):
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.load(self.write_plan({**self.plan, field: value}))
        with self.assertRaises(ValueError):
            self.load(self.write_plan({"schema": 1, "apps": []}))
        raw = self.file.read_bytes()
        duplicated = b'{"apps":[],' + raw[1:]
        self.file.write_bytes(duplicated)
        with self.assertRaisesRegex(ValueError, "JSON"):
            self.load(sha256(duplicated).hexdigest())

    def test_unknown_version_wrong_store_and_bad_member_rejected(self):
        approval = self.load(self.write_plan())
        for sequence in (True, 3):
            with self.assertRaisesRegex(ValueError, "explicit local approval"):
                approval.version_options(self.ledger, sequence=sequence)
        wrong = VersionStore(self.root / "wrong", "independent-demo", "stable")
        with self.assertRaisesRegex(ValueError, "app and channel"):
            approval.version_options(wrong, sequence=1)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            approval.uninstall_options(self.ledger, current=1, previous=1)
        duplicate = {**self.plan, "versions": [self.plan["versions"][0]] * 2}
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.load(self.write_plan(duplicate))
        with self.assertRaises(ValueError):
            self.load(self.write_plan({**self.plan, "entrypoint": "../demo.exe"}))
        self.plan["versions"][0]["sidecars"] = {"DEMO.exe": "d" * 64}
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.load(self.write_plan())
        self.assertFalse(wrong.pointer.exists())
        self.assertFalse(self.ledger.pointer.exists())

    @unittest.skipIf(os.name == "nt", "symbolic-link creation may require Windows privileges")
    def test_does_not_follow_a_local_approval_link(self):
        pin = self.write_plan()
        alias = self.root / "alias.json"
        alias.symlink_to(self.file)
        with self.assertRaisesRegex(ValueError, "non-link"):
            read_local_windows_approval(alias, expected_sha256=pin)
