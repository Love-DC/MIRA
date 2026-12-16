"""Private anti-rollback state for MIRA Windows preview.

Only the initial installed receipt and two verified callbacks can provide values.
The caller must establish a user-private OS directory/ACL, and verify that an
installed receipt came from the platform actually on disk. A copied or deleted
ledger by the same user is outside this boundary. No install files are touched.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import tempfile

from .https_transport import _private_directory


@dataclass(frozen=True)
class Receipt:
    sequence: int
    sha256: str

    @classmethod
    def parse(cls, raw):
        if (type(raw) is not dict or set(raw) != {"sequence", "sha256"}
                or type(raw["sequence"]) is not int or not 1 <= raw["sequence"] < 2**53
                or type(raw["sha256"]) is not str or not re.fullmatch(r"[0-9a-f]{64}", raw["sha256"])):
            raise ValueError("invalid MIRA platform receipt")
        return cls(**raw)

    @classmethod
    def from_verified(cls, plan):
        if (type(plan) is not dict
                or tuple(plan.get(k) for k in ("app_id", "channel", "platform", "arch"))
                != ("mira", "preview", "windows", "x86_64")):
            raise ValueError("receipt is not for MIRA Windows preview")
        return cls.parse({k: plan.get(k) for k in ("sequence", "sha256")})

    def payload(self):
        return {"sequence": self.sequence, "sha256": self.sha256}


@dataclass(frozen=True)
class LedgerState:
    installed: Receipt
    highest: Receipt


class UpdateLedger:
    def __init__(self, directory: Path):
        _private_directory(directory)
        self.directory = directory
        self.path = directory / "mira-self-update-state.json"

    def read(self):
        def pairs(items):
            value = dict(items)
            if len(value) != len(items):
                raise ValueError("duplicate ledger key")
            return value
        if self.path.is_symlink() or not self.path.is_file():
            raise ValueError("platform update state is absent or is not a real file")
        with self.path.open("rb") as handle:
            data = handle.read(4097)
        if len(data) > 4096:
            raise ValueError("oversized platform update state")
        raw = json.loads(data, object_pairs_hook=pairs)
        if (type(raw) is not dict or set(raw) != {"schema", "installed", "highest"}
                or type(raw["schema"]) is not int or raw["schema"] != 1):
            raise ValueError("invalid platform update state")
        installed, highest = (Receipt.parse(raw[key]) for key in ("installed", "highest"))
        if highest.sequence < installed.sequence or (highest.sequence == installed.sequence
                                                       and installed != highest):
            raise ValueError("inconsistent platform update state")
        return LedgerState(installed, highest)

    @contextmanager
    def _writer(self):
        lock = self.directory / ".mira-update-ledger.lock"
        fd = os.open(lock, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            os.close(fd)
            yield
        finally:
            lock.unlink()

    def _save(self, state):
        data = {"schema": 1, "installed": state.installed.payload(), "highest": state.highest.payload()}
        fd, name = tempfile.mkstemp(prefix=".mira-ledger-", dir=self.directory)
        temporary = Path(name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(data, handle, sort_keys=True)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, self.path)
        finally:
            temporary.unlink(missing_ok=True)

    def initialize(self, verify_installed):
        """First install only. The callback verifies the actual installed build."""
        with self._writer():
            if self.path.exists() or self.path.is_symlink():
                raise ValueError("refusing to reset existing MIRA update state")
            actual = Receipt.from_verified(verify_installed())
            state = LedgerState(actual, actual)
            self._save(state)
            return state

    def accept_verified(self, verify):
        """Verify a candidate against the current floor, then remember it atomically.

        A callback taking the floor must perform cryptographic verification itself,
        e.g. using self_update.preflight. Previously serialized plans are not proof.
        """
        with self._writer():
            old = self.read()
            candidate = Receipt.from_verified(verify(old.highest.sequence))
            if candidate.sequence <= old.highest.sequence:
                raise ValueError("replayed or stale MIRA update")
            state = LedgerState(old.installed, candidate)
            self._save(state)
            return state

    def confirm_installed(self, verify_installed):
        """Record installation only after independent verification of the actual build."""
        with self._writer():
            old = self.read()
            actual = Receipt.from_verified(verify_installed())
            if actual != old.highest:
                raise ValueError("installed build does not match the accepted MIRA receipt")
            state = LedgerState(actual, old.highest)
            self._save(state)
            return state
