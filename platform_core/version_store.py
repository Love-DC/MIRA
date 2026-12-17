"""Store opaque verified artifacts and switch a private version pointer.

Callers supply an independently trusted TUF result and native eligibility
callbacks. No extraction, installation, process launch or player-data access.
Use a different private store per app, channel, platform and architecture.
"""
from __future__ import annotations

from contextlib import contextmanager, nullcontext
from dataclasses import asdict, dataclass
from hashlib import sha256
from inspect import isawaitable
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from .catalog import ARTIFACT_MAX, TARGETS, exact, identity, matches, read_json, require
from .signed_release import StagedRelease

MAX_SEQUENCE = 2**53 - 1
KINDS = {kind for _, _, kind in TARGETS}


@dataclass(frozen=True)
class CachedRelease:
    version: str
    sequence: int
    kind: str
    sha256: str
    size: int

    def check(self):
        require(matches(self.version, r"[0-9A-Za-z][0-9A-Za-z.+_-]{0,63}"), "无效的显示版本")
        require(type(self.sequence) is int and 1 <= self.sequence <= MAX_SEQUENCE, "无效的发行序号")
        require(type(self.kind) is str and self.kind in KINDS, "无效的制品类型")
        require(matches(self.sha256, r"[0-9a-f]{64}"), "无效的制品摘要")
        require(type(self.size) is int and 0 < self.size <= ARTIFACT_MAX, "无效的制品大小")
        return self

    @classmethod
    def parse(cls, raw):
        if raw is None:
            return None
        exact(raw, "version", "sequence", "kind", "sha256", "size")
        return cls(**raw).check()


def _stream(path, out=None):
    require(path.is_file() and not path.is_symlink(), "不是普通制品文件")
    count, digest = 0, sha256()
    with path.open("rb") as stream:
        for part in iter(lambda: stream.read(1024 * 1024), b""):
            count += len(part)
            require(count <= ARTIFACT_MAX, "制品超出大小上限")
            digest.update(part)
            if out is not None:
                out.write(part)
    return count, digest.hexdigest()


def _verify(path, release):
    require(_stream(path) == (release.size, release.sha256), "制品在校验后发生变化")


def activation_identity(state):
    """The ledger records shown before an explicit installation."""
    return state["current"], state["previous"], state["highest"]


class VersionStore:
    """One cooperating writer; a crashed writer leaves a lock for recovery."""
    def __init__(self, home: Path, app_id: str, channel: str, *, create: bool = True):
        identity(app_id, channel)
        self.app_id, self.channel = app_id, channel
        self.home = Path(home)
        if create:
            self.home.mkdir(mode=0o700, parents=True, exist_ok=True)
        require(self.home.is_dir() and not self.home.is_symlink(), "版本仓不是普通目录")
        self.blobs = self.home / "blobs"
        if create:
            self.blobs.mkdir(mode=0o700, exist_ok=True)
        require(self.blobs.is_dir() and not self.blobs.is_symlink(), "制品仓不是普通目录")
        self.pointer = self.home / "active.json"

    @contextmanager
    def _writer(self):
        lock = self.home / ".writer"
        try:
            fd = os.open(lock, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError as error:
            raise RuntimeError("版本仓已有写入任务；过期锁需离线核实后处理") from error
        try:
            os.close(fd)
            yield
        finally:
            lock.unlink()

    def state(self):
        require(not self.pointer.is_symlink(), "活动版本指针无效")
        if not self.pointer.exists():
            return {"current": None, "previous": None, "highest": 0}
        data = read_json(self.pointer)
        exact(data, "app_id", "channel", "current", "previous", "highest")
        require((data["app_id"], data["channel"]) == (self.app_id, self.channel), "版本仓身份不匹配")
        current, previous = CachedRelease.parse(data["current"]), CachedRelease.parse(data["previous"])
        highest = data["highest"]
        require(type(highest) is int and 1 <= highest <= MAX_SEQUENCE
                and (current is not None or previous is None)
                and (current is None or current.sequence <= highest)
                and (previous is None or previous.sequence <= highest), "活动版本指针无效")
        return {"current": current, "previous": previous, "highest": highest}

    def verified_state(self):
        """Read the pointer once and verify its current cached artifact."""
        state = self.state()
        current = state["current"]
        if current is not None:
            _verify(self.blobs / current.sha256, current)
        return state

    def _commit(self, current, previous, highest, scratch):
        state = {"app_id": self.app_id, "channel": self.channel, "current": None if current is None else asdict(current),
                 "previous": None if previous is None else asdict(previous), "highest": highest}
        temp = scratch / "active.json"
        with temp.open("xb") as stream:
            stream.write(json.dumps(state, separators=(",", ":")).encode("utf-8"))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, self.pointer)

    async def _check_candidate(self, path, record, validate, health):
        for check in (validate, health):
            result = check(path, record)
            require((await result if isawaitable(result) else result) is True, "候选版本未通过校验或健康检查")
            _verify(path, record)

    async def activate(self, release: StagedRelease, *, validate, health, publication=None,
                       expected_state=None):
        """Publish an optional verified install tree under the same writer lock.

        The caller's context manager must remove its published tree if pointer
        publication fails. It must not execute the candidate or change trust.
        """
        require(type(release) is StagedRelease and (release.app_id, release.channel) ==
                (self.app_id, self.channel), "不是此版本仓的发行制品")
        require(type(release.sequence) is int and 1 <= release.sequence <= MAX_SEQUENCE, "无效的发行序号")
        with self._writer():
            old = self.state()
            if expected_state is not None:
                require(activation_identity(old) == expected_state, "显示的安装状态已经变更")
            require(release.sequence > old["highest"], "已检查过该发行序号或发现旧版本")
            with TemporaryDirectory(dir=self.home, prefix=".stage-", ignore_cleanup_errors=True) as temp:
                scratch = Path(temp)
                path = scratch / "candidate"
                with path.open("xb") as stream:
                    size, digest = _stream(release.path, stream)
                    require(digest == release.sha256, "暂存制品摘要不匹配")
                    stream.flush()
                    os.fsync(stream.fileno())
                record = CachedRelease(release.version, release.sequence, release.kind, digest, size).check()
                await self._check_candidate(path, record, validate, health)
                destination = self.blobs / record.sha256
                created = False
                with (publication(path, record) if publication else nullcontext()):
                    try:
                        if destination.exists() or destination.is_symlink():
                            _verify(destination, record)
                        else:
                            os.replace(path, destination)
                            created = True
                            _verify(destination, record)
                        if expected_state is not None:
                            require(self.state() == old, "安装验证期间活动版本记录发生变化")
                        self._commit(record, old["current"], record.sequence, scratch)
                    except BaseException:
                        if created:
                            destination.unlink()
                        raise
                return record

    def deactivate(self, *, verify, cleanup):
        """Under the normal writer lock, commit an inactive ledger before cleanup.

        The caller must verify its explicit ownership and approved trees in
        verify(). Cleanup must never remove another app's data. A cleanup error
        cannot undo deactivation or erase the highest observed sequence.
        """
        with self._writer():
            old = self.state()
            require(old["current"] is not None, "没有可卸载的活动版本")
            verify(old)
            with TemporaryDirectory(dir=self.home, prefix=".deactivate-", ignore_cleanup_errors=True) as temp:
                self._commit(None, None, old["highest"], Path(temp))
            return cleanup(old)

    async def rollback(self, *, validate, health, expected_state=None):
        with self._writer():
            old = self.state()
            previous = old["previous"]
            require(previous is not None, "没有可恢复的上一个版本")
            if expected_state is not None:
                require((old["current"], previous) == expected_state, "显示的回退版本已经变更")
            source = self.blobs / previous.sha256
            with TemporaryDirectory(dir=self.home, prefix=".undo-", ignore_cleanup_errors=True) as temp:
                scratch = Path(temp)
                path = scratch / "candidate"
                # Give callbacks a copy, never the active content-addressed file.
                with path.open("xb") as stream:
                    require(_stream(source, stream) == (previous.size, previous.sha256), "已保存的上一个版本发生变化")
                await self._check_candidate(path, previous, validate, health)
                _verify(source, previous)
                if expected_state is not None:
                    require(self.state() == old, "回退校验期间活动版本记录发生变化")
                self._commit(previous, old["current"], old["highest"], scratch)
                return previous
