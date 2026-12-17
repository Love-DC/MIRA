import asyncio
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from platform_core.signed_release import StagedRelease
from platform_core.version_store import VersionStore


def okay(path, record):
    return sha256(path.read_bytes()).hexdigest() == record.sha256


class StoreTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / "app"
        self.store = VersionStore(self.home, "test-app", "preview")
        self.saved = self.root / "save.txt"
        self.saved.write_bytes(b"player data, not part of an update")

    def artifact(self, seq, payload):
        path = self.root / f"incoming-{seq}"
        path.write_bytes(payload)
        return StagedRelease("test-app", "preview", str(seq), seq, "zip", sha256(payload).hexdigest(), path)

    async def activate(self, seq, payload):
        return await self.store.activate(self.artifact(seq, payload), validate=okay, health=okay)

    async def test_two_versions_rollback_and_prevent_replay_across_reopen(self):
        a = await self.activate(1, b"Version A")
        b = await self.activate(2, b"Version B")
        reopened = VersionStore(self.home, "test-app", "preview")
        self.assertEqual(reopened.state()["current"], b)
        self.assertEqual(await reopened.rollback(validate=okay, health=okay), a)
        self.assertEqual(reopened.state(), {"current": a, "previous": b, "highest": 2})
        with self.assertRaisesRegex(ValueError, "旧版本"):
            await self.activate(2, b"Version B")
        self.assertEqual(self.saved.read_bytes(), b"player data, not part of an update")

    async def test_invalid_stream_preserves_current_pointer(self):
        await self.activate(1, b"A")
        before = self.store.pointer.read_bytes()
        bad = self.artifact(2, b"B")
        bad.path.write_bytes(b"C")
        with self.assertRaisesRegex(ValueError, "摘要"):
            await self.store.activate(bad, validate=okay, health=okay)
        self.assertEqual(self.store.pointer.read_bytes(), before)

    async def test_async_health_failure_or_edit_leaves_current(self):
        await self.activate(1, b"A")
        before = self.store.pointer.read_bytes()

        async def false(path, record):
            await asyncio.sleep(0)
            return False

        async def edits(path, record):
            await asyncio.sleep(0)
            path.write_bytes(b"edited")
            return True

        for health in [false, edits]:
            with self.subTest(callback=health.__name__), self.assertRaises(ValueError):
                await self.store.activate(self.artifact(2, b"B"), validate=okay, health=health)
            self.assertEqual(self.store.pointer.read_bytes(), before)
        self.assertFalse((self.home / ".writer").exists())

    async def test_previous_modified_and_commit_failure_preserve_current(self):
        a = await self.activate(1, b"A")
        await self.activate(2, b"B")
        before = self.store.pointer.read_bytes()
        (self.store.blobs / a.sha256).write_bytes(b"modified")
        with self.assertRaises(ValueError):
            await self.store.rollback(validate=okay, health=okay)
        write_failure = OSError("simulated failure before pointer publication")
        with patch.object(self.store, "_commit", side_effect=write_failure), self.assertRaises(OSError):
            await self.activate(3, b"C")
        self.assertEqual(self.store.pointer.read_bytes(), before)

    async def test_uninstalled_ledger_preserves_highest_and_cached_release(self):
        old = await self.activate(1, b"A")
        cached = self.store.blobs / old.sha256
        events = []

        def verify(state):
            self.assertEqual(state["current"], old)
            self.assertEqual(self.store.state(), state)
            events.append("verified")

        def cleanup(state):
            self.assertEqual(state["highest"], 1)
            self.assertEqual(self.store.state(), {"current": None, "previous": None, "highest": 1})
            self.assertEqual(cached.read_bytes(), b"A")
            events.append("cleaned")

        self.store.deactivate(verify=verify, cleanup=cleanup)
        self.assertEqual(events, ["verified", "cleaned"])
        reopened = VersionStore(self.store.home, self.store.app_id, self.store.channel, create=False)
        self.assertEqual(reopened.verified_state(), {"current": None, "previous": None, "highest": 1})
        with self.assertRaises(ValueError):
            await reopened.rollback(validate=okay, health=okay)
        with self.assertRaises(ValueError):
            await self.activate(1, b"A")
        self.assertEqual(cached.read_bytes(), b"A")
        new = await self.activate(2, b"B")
        self.assertEqual(reopened.verified_state(), {"current": new, "previous": None, "highest": 2})

    async def test_deactivation_commit_failure_does_not_call_cleanup(self):
        old = await self.activate(1, b"A")
        with patch.object(self.store, "_commit", side_effect=OSError("commit failed")):
            with self.assertRaisesRegex(OSError, "commit failed"):
                self.store.deactivate(verify=lambda _: None, cleanup=lambda _: self.fail("deleted too early"))
        self.assertEqual(self.store.verified_state(), {"current": old, "previous": None, "highest": 1})

    async def test_competing_writer_does_not_take_another_lock(self):
        await self.activate(1, b"A")
        ready = asyncio.Event()
        complete = asyncio.Event()

        async def pending(path, record):
            ready.set()
            await complete.wait()
            return okay(path, record)

        first = asyncio.create_task(self.store.activate(self.artifact(2, b"B"), validate=okay, health=pending))
        await ready.wait()
        self.assertEqual(self.store.state()["current"].sequence, 1)
        with self.assertRaises(RuntimeError):
            await self.activate(3, b"C")
        complete.set()
        self.assertEqual((await first).sequence, 2)
