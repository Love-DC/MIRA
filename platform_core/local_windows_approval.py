"""Experimental local approval options; never a source of default platform trust."""
from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass, replace
from hashlib import sha256
import json
from pathlib import Path
from shutil import disk_usage
import stat

from .catalog import METADATA_MAX, _unique, exact, identity, schema
from .https_transport import _private_directory
from .signed_release import SignedReleaseInfo, read_approved_release_info
from .version_store import CachedRelease, VersionStore, activation_identity
from .windows_game_install import (WindowsUninstallApproval, _approved_policy, _sha256,
                                   _windows_launch_supported, launch_approved_windows_app,
                                   install_approved_windows_app, rollback_approved_windows_app,
                                   open_approved_windows_install_folder, uninstall_approved_windows_app,
                                   verify_approved_windows_launch)

_SCOPE = "mira-local-windows-test"


@dataclass(frozen=True)
class _Version:
    sequence: int
    sha256: str
    sidecars: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class LocalWindowsApproval:
    app_id: str
    channel: str
    publisher_sha256: str
    entrypoint: str
    _versions: tuple[_Version, ...]

    def _match_store(self, store: VersionStore):
        if (store.app_id, store.channel) != (self.app_id, self.channel):
            raise ValueError("local approval does not belong to this app and channel")

    def _select(self, sequence: int) -> _Version:
        if type(sequence) is int:
            for version in self._versions:
                if version.sequence == sequence:
                    return version
        raise ValueError("this Windows sequence has no explicit local approval")

    def version_options(self, store: VersionStore, *, sequence: int) -> dict:
        """Arguments for existing install, rollback and read-only verification."""
        self._match_store(store)
        version = self._select(sequence)
        return dict(platform="windows", arch="x86_64", approved_sequence=version.sequence,
                    approved_sha256=version.sha256, publisher_sha256=self.publisher_sha256,
                    entrypoint=self.entrypoint, sidecars=dict(version.sidecars))

    def uninstall_options(self, store: VersionStore, *, current: int, previous: int | None = None) -> dict:
        """Select explicit local versions; the uninstall API still checks its ledger."""
        self._match_store(store)
        versions = (self._select(current),)
        if previous is not None:
            old = self._select(previous)
            if old == versions[0]:
                raise ValueError("duplicate explicit uninstall version")
            versions += (old,)
        return dict(platform="windows", arch="x86_64",
                    approvals=tuple(WindowsUninstallApproval(v.sequence, v.sha256, self.entrypoint,
                                                              dict(v.sidecars)) for v in versions))


def read_local_windows_approval(path: Path, *, expected_sha256: str) -> LocalWindowsApproval:
    """Read exact owner-supplied local bytes against a separately supplied pin.

    This module has no network inputs, trust-root resolution, installation or
    launch actions. A release catalogue, even when TUF-authenticated, cannot
    supply either the local approval or its independent digest.
    """
    path = Path(path)
    if not path.is_absolute() or not _sha256(expected_sha256):
        raise ValueError("an absolute local approval file and independent SHA-256 pin are required")
    _private_directory(path.parent)
    attrs = path.lstat()
    if (not stat.S_ISREG(attrs.st_mode)
            or getattr(attrs, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or not 0 < attrs.st_size <= METADATA_MAX
            or path.resolve(strict=True) != path):
        raise ValueError("local approval must be a bounded regular non-link file")
    with path.open("rb") as stream:
        raw = stream.read(METADATA_MAX + 1)
    if len(raw) != attrs.st_size or sha256(raw).hexdigest() != expected_sha256:
        raise ValueError("local approval bytes differ from their independent SHA-256 pin")
    obj = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    exact(obj, "schema", "scope", "app_id", "channel", "platform", "arch",
          "publisher_sha256", "entrypoint", "versions")
    schema(obj)
    if obj["scope"] != _SCOPE:
        raise ValueError("expected an explicitly local Windows test approval")
    identity(obj["app_id"], obj["channel"])
    versions = obj["versions"]
    if type(versions) is not list or not 1 <= len(versions) <= 32:
        raise ValueError("a local approval needs one to 32 explicitly listed versions")
    sequences, digests, parsed = set(), set(), []
    for version in versions:
        exact(version, "sequence", "sha256", "sidecars")
        seq, zip_sha = version["sequence"], version["sha256"]
        sidecars = _approved_policy(obj["platform"], obj["arch"], seq, zip_sha,
                                    obj["publisher_sha256"], obj["entrypoint"], version["sidecars"])
        if seq in sequences or zip_sha in digests:
            raise ValueError("duplicate Windows approval version or package")
        sequences.add(seq)
        digests.add(zip_sha)
        parsed.append(_Version(seq, zip_sha, tuple(sorted(sidecars.items()))))
    return LocalWindowsApproval(obj["app_id"], obj["channel"], obj["publisher_sha256"],
                                obj["entrypoint"], tuple(parsed))


@dataclass(frozen=True)
class LocalWindowsInstallOffer:
    expected_state: tuple[CachedRelease | None, CachedRelease | None, int]
    sequence: int
    sha256: str


@dataclass(frozen=True)
class LocalWindowsTestLaunch:
    """Explicit host configuration, never constructed from a directory listing."""
    approval: LocalWindowsApproval
    store: VersionStore
    sequence: int
    install_sequence: int | None = None
    open_updater: Callable[[], AbstractContextManager] | None = None

    def _options(self, row, *, sequence=None) -> dict:
        if (row["app_id"], row["channel"]) != (self.approval.app_id, self.approval.channel):
            raise ValueError("selected row is not approved for this Windows test launch")
        if self.approval.app_id == "unbroken-frontier":
            raise ValueError("Unbroken Frontier is not an enabled local launch fixture")
        return self.approval.version_options(self.store, sequence=self.sequence if sequence is None else sequence)

    def available(self, row) -> bool:
        if not _windows_launch_supported():
            return False
        try:
            options = self._options(row)
            current = self.store.state()["current"]
            return current is not None and (current.sequence, current.sha256) == (
                options["approved_sequence"], options["approved_sha256"])
        except (OSError, ValueError):
            return False

    def start(self, row) -> None:
        launch_approved_windows_app(self.store, **self._options(row))


    def verify_installation(self, row, *, expected_current: CachedRelease | None = None) -> str:
        """Run the same approval/publisher/file verification without granting launch."""
        if not _windows_launch_supported():
            raise OSError("检查已安装测试版本仅支持 Windows")
        result = verify_approved_windows_launch(self.store, **self._options(row))
        if expected_current is not None and (result["version"], result["sequence"], result["sha256"]) != (
                expected_current.version, expected_current.sequence, expected_current.sha256):
            raise ValueError("原版本在等待时发生改变")
        return result["version"]

    def open_install_folder(self, row) -> None:
        open_approved_windows_install_folder(self.store, **self._options(row))

    def rollback_candidate(self, row) -> tuple[CachedRelease, CachedRelease] | None:
        if not _windows_launch_supported():
            return None
        try:
            options = self._options(row)
            state = self.store.state()
            current, previous = state["current"], state["previous"]
            if (current is None or previous is None or
                    (current.sequence, current.sha256) !=
                    (options["approved_sequence"], options["approved_sha256"])):
                return None
            prior = self.approval.version_options(self.store, sequence=previous.sequence)
            return (current, previous) if previous.sha256 == prior["approved_sha256"] else None
        except (OSError, ValueError):
            return None

    async def rollback(self, row, shown: tuple[CachedRelease, CachedRelease]) -> "LocalWindowsTestLaunch":
        if shown is None or shown != self.rollback_candidate(row):
            raise ValueError("已显示的回退版本不再可用。")
        prior = self.approval.version_options(self.store, sequence=shown[1].sequence)
        await rollback_approved_windows_app(self.store, expected_state=shown, **prior)
        return replace(self, sequence=shown[1].sequence)


    def install_candidate(self, row) -> LocalWindowsInstallOffer | None:
        if not _windows_launch_supported() or self.open_updater is None or self.install_sequence is None:
            return None
        try:
            current_options = self._options(row)
            target = self._options(row, sequence=self.install_sequence)
            state = activation_identity(self.store.state())
            current, _previous, highest = state
            if current is not None and (current.sequence, current.sha256) != (
                    current_options["approved_sequence"], current_options["approved_sha256"]):
                return None
            if target["approved_sequence"] <= highest:
                return None
            return LocalWindowsInstallOffer(state, target["approved_sequence"], target["approved_sha256"])
        except (OSError, ValueError):
            return None

    def install_free_bytes(self, row, shown: LocalWindowsInstallOffer) -> int:
        """Query just the destination volume of the still-approved local offer."""
        if shown is None or shown != self.install_candidate(row):
            raise ValueError("显示的安装状态或批准目标已经变更")
        return disk_usage(self.store.home).free

    def install_offer_info(self, row, shown: LocalWindowsInstallOffer) -> SignedReleaseInfo:
        if shown is None or shown != self.install_candidate(row):
            raise ValueError("显示的安装状态或批准目标已经变更")
        options = self._options(row, sequence=shown.sequence)
        with self.open_updater() as updater:
            info = read_approved_release_info(
                updater, app_id=self.store.app_id, channel=self.store.channel,
                platform=options["platform"], arch=options["arch"],
                highest_sequence=shown.expected_state[2],
                expected_candidate=(options["approved_sequence"], options["approved_sha256"]),
            )
        if shown != self.install_candidate(row):
            raise ValueError("查询期间安装状态已变更")
        return info

    async def install(self, row, shown: LocalWindowsInstallOffer, *,
                      on_local_verification=None) -> "LocalWindowsTestLaunch":
        if shown is None or shown != self.install_candidate(row):
            raise ValueError("显示的安装状态或批准目标已经变更")
        options = self._options(row, sequence=shown.sequence)
        with self.open_updater() as updater:
            await install_approved_windows_app(updater, self.store,
                                               expected_state=shown.expected_state,
                                               on_local_verification=on_local_verification, **options)
        return replace(self, sequence=shown.sequence)


    def uninstall_candidate(self, row) -> tuple[CachedRelease, CachedRelease | None, int] | None:
        if not _windows_launch_supported():
            return None
        try:
            options = self._options(row)
            state = activation_identity(self.store.state())
            current, previous, _highest = state
            if current is None or (current.sequence, current.sha256) != (
                    options["approved_sequence"], options["approved_sha256"]):
                return None
            if previous is not None:
                prior = self.approval.version_options(self.store, sequence=previous.sequence)
                if previous.sha256 != prior["approved_sha256"]:
                    return None
            return state
        except (OSError, ValueError):
            return None

    def uninstall(self, row, shown: tuple[CachedRelease, CachedRelease | None, int]):
        if shown is None or shown != self.uninstall_candidate(row):
            raise ValueError("已显示的卸载版本不再可用。")
        current, previous, _highest = shown
        options = self.approval.uninstall_options(self.store, current=current.sequence,
                                                  previous=previous.sequence if previous is not None else None)
        return uninstall_approved_windows_app(self.store, expected_state=shown, **options)
