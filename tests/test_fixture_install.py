from hashlib import sha256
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
