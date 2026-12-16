from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

try:
    from platform_core.self_update_ledger import UpdateLedger
except ModuleNotFoundError as error:
    if error.name != "tuf":
        raise
    UpdateLedger = None


def receipt(sequence, digest="a", app="mira"):
    return dict(app_id=app, channel="preview", platform="windows", arch="x86_64",
                sequence=sequence, sha256=digest * 64)


@unittest.skipIf(UpdateLedger is None, "install requirements-release.txt")
class UpdateLedgerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.marker = root / "installed"
        self.marker.write_bytes(b"installed-platform-bytes")
        self.directory = root / "ledger"
        self.directory.mkdir(mode=0o700)
        self.ledger = UpdateLedger(self.directory)
        self.ledger.initialize(lambda: receipt(2))

    def test_verified_advance_reopen_and_confirm_observed_install(self):
        new = self.ledger.accept_verified(lambda floor: receipt(floor + 2, "b"))
        self.assertEqual(new.installed.sequence, 2)
        restarted = UpdateLedger(self.directory)
        self.assertEqual(restarted.read(), new)
        with self.assertRaises(ValueError):
            restarted.accept_verified(lambda floor: receipt(floor))
        with self.assertRaises(ValueError):
            restarted.confirm_installed(lambda: receipt(4))
        self.assertEqual(restarted.confirm_installed(lambda: receipt(4, "b")).installed.sequence, 4)
        self.assertEqual(self.marker.read_bytes(), b"installed-platform-bytes")

    def test_verification_wrong_identity_and_interrupted_commit_leave_state(self):
        before = self.ledger.path.read_bytes()
        with self.assertRaises(ValueError):
            self.ledger.accept_verified(lambda floor: receipt(8, app="platform-check"))
        with self.assertRaises(RuntimeError):
            self.ledger.accept_verified(lambda floor: (_ for _ in ()).throw(RuntimeError("verifier failed")))
        with patch("platform_core.self_update_ledger.os.replace", side_effect=OSError):
            with self.assertRaises(OSError):
                self.ledger.accept_verified(lambda floor: receipt(8))
        self.assertEqual(self.ledger.path.read_bytes(), before)
        self.assertEqual(list(self.directory.iterdir()), [self.ledger.path])
        self.assertEqual(self.marker.read_bytes(), b"installed-platform-bytes")

    def test_malformed_data_refuses_updates_and_reset(self):
        self.ledger.path.write_text('{"schema":1,"schema":1}', encoding="utf-8")
        with self.assertRaises(ValueError):
            self.ledger.accept_verified(lambda floor: receipt(8))
        with self.assertRaises(ValueError):
            self.ledger.initialize(lambda: receipt(1))
        self.assertEqual(self.ledger.path.read_text(encoding="utf-8"), '{"schema":1,"schema":1}')

    def test_accepts_real_tuf_verified_plan_without_installing_it(self):
        from platform_core.self_update import preflight
        from test_self_update import SelfUpdateTests
        signed = SelfUpdateTests()
        signed.setUp()
        self.addCleanup(signed.doCleanups)
        signed.feed("mira")
        state = self.ledger.accept_verified(
            lambda floor: preflight(signed.updater(), highest_sequence=floor))
        self.assertEqual(state.highest.sequence, 4)
        self.assertEqual(state.installed.sequence, 2)
        signed.assert_intact()
        with self.assertRaises(ValueError):
            self.ledger.accept_verified(
                lambda floor: preflight(signed.updater(), highest_sequence=floor))
        self.assertEqual(self.ledger.read(), state)
