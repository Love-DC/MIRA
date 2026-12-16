from hashlib import sha256
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from platform_core.fixture_install import FixtureStore


class FixtureInstallTest(unittest.TestCase):
    def test_switch_reopen_invalid_version_and_rollback(self):
        with TemporaryDirectory() as tmp, patch("platform_core.fixture_install.platform.system", return_value="Linux"), patch(
            "platform_core.fixture_install.platform.machine", return_value="x86_64"
        ), patch("platform_core.fixture_install.PINS", {"Linux": {
                slot: sha256(slot.encode()).hexdigest() for slot in ("A", "B")}}), patch(
            "platform_core.fixture_install.launch", return_value=0
        ) as execute:
            root = Path(tmp)
            a, b = root / "A", root / "B"
            a.write_bytes(b"A")
            b.write_bytes(b"B")
            store = FixtureStore(root / "store")
            self.assertEqual(store.state(), (None, None))
            store.install("A", a)
            with self.assertRaises(ValueError):
                store.install("B", a)
            self.assertEqual(store.state(), ("A", None))
            store.install("B", b)
            new = FixtureStore(root / "store")
            self.assertEqual(new.state(), ("B", "A"))
            self.assertEqual(new.launch(), 0)
            self.assertEqual(execute.call_args.args[1], "B")
            self.assertEqual(new.rollback(), "A")
            self.assertEqual(new.state(), ("A", "B"))
            a.unlink()
            self.assertEqual(new.launch(), 0)
            self.assertEqual(execute.call_args.args[1], "A")
            (root / "store" / "linux-B.bin").write_bytes(b"changed")
            with self.assertRaises(ValueError):
                new.rollback()
            self.assertEqual(new.state(), ("A", "B"))

    def test_uninstall_keeps_data_and_retry_cleans_only_owned_payloads(self):
        with TemporaryDirectory() as tmp, patch("platform_core.fixture_install.platform.system", return_value="Linux"), patch(
            "platform_core.fixture_install.platform.machine", return_value="x86_64"
        ), patch("platform_core.fixture_install.PINS", {"Linux": {
                slot: sha256(slot.encode()).hexdigest() for slot in ("A", "B")}}):
            root = Path(tmp)
            a, b = root / "A", root / "B"
            a.write_bytes(b"A")
            b.write_bytes(b"B")
            store = FixtureStore(root / "store")
            store.install("A", a)
            store.install("B", b)
            marker = store.root / "marker"
            marker.write_bytes(b"test data")
            outside = root / "other.bin"
            outside.write_bytes(b"other")
            slot_b = store.root / "linux-B.bin"
            slot_b.write_bytes(b"not an owned payload")
            with self.assertRaises(ValueError):
                store.uninstall()
            self.assertEqual(store.state(), ("B", "A"))
            self.assertEqual(slot_b.read_bytes(), b"not an owned payload")
            if os.name == "posix":
                slot_b.unlink()
                slot_b.symlink_to(outside)
                with self.assertRaises(ValueError):
                    store.uninstall()
                self.assertEqual(store.state(), ("B", "A"))
                self.assertTrue(slot_b.is_symlink())
            store.install("B", b)

            unlink = Path.unlink

            def interrupted(path, *args, **kwargs):
                if path == slot_b:
                    raise OSError("interrupted after deactivation")
                return unlink(path, *args, **kwargs)

            with patch.object(Path, "unlink", interrupted), self.assertRaises(OSError):
                store.uninstall()
            self.assertEqual(FixtureStore(store.root).state(), (None, None))
            with self.assertRaises(ValueError):
                store.launch()
            self.assertTrue(slot_b.is_file())
            store.uninstall()
            store.uninstall()
            self.assertEqual(sorted(p.name for p in store.root.iterdir()), ["marker"])
            self.assertEqual(marker.read_bytes(), b"test data")
            self.assertEqual(outside.read_bytes(), b"other")
            self.assertEqual((a.read_bytes(), b.read_bytes()), (b"A", b"B"))
