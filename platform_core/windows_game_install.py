"""Experimental non-launching Windows installation for explicit app policies."""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import file_digest
from pathlib import Path
import os
import re
import shutil
import stat
import subprocess
from typing import BinaryIO
from zipfile import BadZipFile, ZipFile

from .desktop_bundle import _MAX_FILES, _parts, _plan, prepare_desktop_candidate
from .https_transport import _private_directory
from .signed_release import stage_signed_release
from .version_store import CachedRelease, VersionStore, activation_identity
from .windows_publisher import _digest, verify_installer


@dataclass(frozen=True)
class InstalledWindowsApp:
    record: CachedRelease
    directory: Path


def _sha256(value):
    return type(value) is str and re.fullmatch(r"[a-f0-9]{64}", value) is not None


def _real_private_directory(directory: Path):
    _private_directory(directory)
    if getattr(directory.lstat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError("private installation directory cannot be a reparse point")


def _approved_windows_target(platform, arch, approved_sequence, approved_sha256):
    if (platform, arch) != ("windows", "x86_64"):
        raise ValueError("an explicit Windows x64 installation target is required")
    if (type(approved_sequence) is not int or not 1 <= approved_sequence < 2**53
            or not _sha256(approved_sha256)):
        raise ValueError("an explicit Windows sequence and package SHA-256 are required")


def _approved_members(entrypoint, sidecars):
    if type(entrypoint) is not str or not entrypoint.lower().endswith(".exe"):
        raise ValueError("a fixed Windows executable entrypoint is required")
    _parts(entrypoint)
    if type(sidecars) is not dict:
        raise ValueError("explicit approved sidecar hashes are required")
    files = dict(sidecars)
    paths = {entrypoint.casefold()}
    for path, pin in files.items():
        if type(path) is not str or not _sha256(pin):
            raise ValueError("invalid approved sidecar path or hash")
        _parts(path)
        if path.casefold() in paths:
            raise ValueError("duplicate approved Windows install member")
        paths.add(path.casefold())
    return files


def _approved_policy(platform, arch, approved_sequence, approved_sha256, publisher_sha256,
                     entrypoint, sidecars):
    _approved_windows_target(platform, arch, approved_sequence, approved_sha256)
    if not _sha256(publisher_sha256):
        raise ValueError("an independently approved Windows publisher pin is required")
    return _approved_members(entrypoint, sidecars)


def _entry_digest(directory: Path, entrypoint: str, files: dict[str, str], *,
                  permit_only_member_parents: bool = False) -> str:
    _real_private_directory(directory)
    expected = {entrypoint, *files}
    permitted_directories = set()
    if permit_only_member_parents:
        for name in expected:
            parts = name.split("/")
            permitted_directories.update("/".join(parts[:i]) for i in range(1, len(parts)))
    found = set()
    waiting = [directory]
    entries = 0
    while waiting:
        for path in waiting.pop().iterdir():
            entries += 1
            if entries > _MAX_FILES * 12:
                raise ValueError("installed tree is larger than the supported Windows layout")
            relative = path.relative_to(directory).as_posix()
            _parts(relative)
            attrs = path.lstat()
            if (stat.S_ISLNK(attrs.st_mode)
                    or getattr(attrs, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                raise ValueError("installed tree contains a link or reparse point")
            if stat.S_ISDIR(attrs.st_mode):
                if permit_only_member_parents and relative not in permitted_directories:
                    raise ValueError("Windows uninstall tree contains an unapproved directory")
                waiting.append(path)
            elif stat.S_ISREG(attrs.st_mode) and relative in expected:
                found.add(relative)
            else:
                raise ValueError("installed files differ from the explicit app policy")
    if found != expected:
        raise ValueError("installed files differ from the explicit app policy")
    for name, pin in files.items():
        if _digest(directory / name) != pin:
            raise ValueError("an approved Windows sidecar does not match")
    return _digest(directory / entrypoint)


def _cached_entry_digest(archive: Path | BinaryIO, entrypoint: str, files: dict[str, str]) -> str:
    """Hash approved contents from the verified cache without extracting it."""
    with ZipFile(archive) as bundle:
        members = {"/".join(parts): item for item, parts, directory
                   in _plan(bundle, _parts(entrypoint)) if not directory}
        if set(members) != {entrypoint, *files}:
            raise ValueError("cached files differ from the explicit app policy")
        for name, pin in files.items():
            with bundle.open(members[name]) as stream:
                if file_digest(stream, "sha256").hexdigest() != pin:
                    raise ValueError("cached Windows sidecar differs from the approved hash")
        with bundle.open(members[entrypoint]) as stream:
            return file_digest(stream, "sha256").hexdigest()


def _verify_installed_tree(archive: Path, installed: Path, entrypoint: str,
                           files: dict[str, str], publisher_sha256: str, *, label: str):
    if not installed.is_dir():
        raise ValueError(f"{label} installed Windows tree is missing")
    installed_entry = _entry_digest(installed, entrypoint, files)
    expected_entry = _cached_entry_digest(archive, entrypoint, files)
    if installed_entry != expected_entry:
        raise ValueError(f"{label} installed executable differs from the approved ZIP")
    verify_installer(installed / entrypoint, expected_sha256=expected_entry,
                     publisher_sha256=publisher_sha256)
    # The native signature query can take time. Check the tree again at the
    # end rather than returning approval from a snapshot taken before it.
    if _entry_digest(installed, entrypoint, files) != expected_entry:
        raise ValueError(f"{label} installed executable changed during verification")


async def install_approved_windows_app(updater, store: VersionStore, *,
                                       platform: str, arch: str, approved_sequence: int, approved_sha256: str,
                                       publisher_sha256: str, entrypoint: str,
                                       sidecars: dict[str, str],
                                       expected_state=None, on_local_verification=None) -> InstalledWindowsApp:
    """Install, but do not launch, one independently approved Windows ZIP.

    This is an opt-in API with no desktop route or default app strategy.
    The caller supplies a TUF updater with independent trust/transport/cache
    and an OS-private app/channel/platform store. The entrypoint and all
    permitted sidecars and pins come from independent approval, never from a
    release manifest. Previously installed trees are not overwritten. The optional
    no-argument observer runs after signed staging and before local verification.
    """
    files = _approved_policy(platform, arch, approved_sequence, approved_sha256,
                             publisher_sha256, entrypoint, sidecars)
    _real_private_directory(store.home)
    _real_private_directory(store.blobs)
    current = store.verified_state()
    if expected_state is not None and activation_identity(current) != expected_state:
        raise ValueError("显示的安装状态已经变更")
    if approved_sequence <= current["highest"]:
        raise ValueError("the approved Windows sequence does not advance the current ledger")

    install_root = store.home / "installed"
    destination = install_root / approved_sha256

    @contextmanager
    def publish(archive, record):
        # VersionStore calls this under its existing writer lock.
        install_root.mkdir(mode=0o700, exist_ok=True)
        _real_private_directory(install_root)
        try:
            destination.lstat()
        except FileNotFoundError:
            pass
        else:
            raise FileExistsError("an installation directory already exists for this package")
        published = False
        try:
            with prepare_desktop_candidate(archive, record, scratch=store.home,
                                           entrypoint=entrypoint) as candidate:
                executable_sha = _entry_digest(candidate.directory, entrypoint, files)
                verify_installer(candidate.executable, expected_sha256=executable_sha,
                                 publisher_sha256=publisher_sha256)
                # The pointer is not committed until this same-volume rename succeeds.
                candidate.directory.rename(destination)
                published = True
            # Close the verification ZIP handle before VersionStore can rename
            # its archive on Windows. The installed tree remains private.
            yield
        except BaseException:
            if published:
                # The directory is ours, and the writer lock is still held.
                shutil.rmtree(destination)
            raise

    with stage_signed_release(updater, app_id=store.app_id, channel=store.channel,
                              platform=platform, arch=arch,
                              highest_sequence=current["highest"],
                              expected_candidate=(approved_sequence, approved_sha256)) as release:
        if (release.sequence, release.sha256) != (approved_sequence, approved_sha256):
            raise ValueError("signed Windows candidate changed since approval")
        if on_local_verification is not None:
            on_local_verification()
        # Helpers above perform the content checks under the lock. Health/launch
        # is deliberately not part of this installation-only API.
        record = await store.activate(release, validate=lambda *_: True, health=lambda *_: True,
                                      publication=publish, expected_state=expected_state)
    return InstalledWindowsApp(record, destination)


async def rollback_approved_windows_app(store: VersionStore, *, platform: str, arch: str,
                                        approved_sequence: int, approved_sha256: str,
                                        publisher_sha256: str, entrypoint: str,
                                        sidecars: dict[str, str],
                                        expected_state: tuple[CachedRelease, CachedRelease] | None = None
                                        ) -> InstalledWindowsApp:
    """Select the approved previous installed tree without reinstalling or launching.

    Reuse the existing per-app VersionStore transaction. The verified cached
    ZIP supplies the expected executable bytes, and the independent policy
    supplies the publisher and sidecar pins. Missing or changed files do not
    trigger automatic repair or a pointer change.
    """
    files = _approved_policy(platform, arch, approved_sequence, approved_sha256,
                             publisher_sha256, entrypoint, sidecars)
    _real_private_directory(store.home)
    _real_private_directory(store.blobs)
    install_root = store.home / "installed"
    _real_private_directory(install_root)

    def validate(archive, record):
        if (record.sequence, record.sha256) != (approved_sequence, approved_sha256):
            raise ValueError("previous installed Windows version changed since approval")
        _verify_installed_tree(archive, install_root / record.sha256, entrypoint, files,
                               publisher_sha256, label="previous")
        return True

    record = await store.rollback(validate=validate, health=lambda *_: True,
                                  expected_state=expected_state)
    return InstalledWindowsApp(record, install_root / record.sha256)


def verify_approved_windows_launch(store: VersionStore, *, platform: str, arch: str,
                                   approved_sequence: int, approved_sha256: str,
                                   publisher_sha256: str, entrypoint: str,
                                   sidecars: dict[str, str]) -> dict:
    """Inspect the explicitly approved active version, but never launch it.

    The caller supplies the app store and approval independently of the game
    catalogue. The receipt is a read-only observation, not a launch grant:
    no executable path is returned, and a future explicit launcher must check
    again at use. This does not acquire the writer lock or change any state.
    """
    files = _approved_policy(platform, arch, approved_sequence, approved_sha256,
                             publisher_sha256, entrypoint, sidecars)
    _real_private_directory(store.home)
    _real_private_directory(store.blobs)
    root = store.home / "installed"
    _real_private_directory(root)
    before = store.verified_state()
    record = before["current"]
    if record is None or (record.sequence, record.sha256) != (approved_sequence, approved_sha256):
        raise ValueError("active installed Windows version differs from the explicit approval")
    _verify_installed_tree(store.blobs / record.sha256, root / record.sha256,
                           entrypoint, files, publisher_sha256, label="active")
    if store.verified_state() != before:
        raise ValueError("active installed Windows version changed during verification")
    return dict(app_id=store.app_id, channel=store.channel, version=record.version,
                sequence=record.sequence, sha256=record.sha256, launch="not-performed")


def _windows_launch_supported() -> bool:
    return os.name == "nt"


def launch_approved_windows_app(store: VersionStore, *, platform: str, arch: str,
                                approved_sequence: int, approved_sha256: str,
                                publisher_sha256: str, entrypoint: str,
                                sidecars: dict[str, str]) -> None:
    """Launch an explicitly chosen test version, not a portable or catalogue EXE.

    The installation directory must already be private to the operating user.
    The lease only serializes cooperating changes made through this store.
    """
    if not _windows_launch_supported() or (platform, arch) != ("windows", "x86_64"):
        raise OSError("Windows x64 launch requires the Windows test mode")
    _real_private_directory(store.home)
    if store.home.resolve(strict=True) != store.home:
        raise ValueError("the Windows test store must have a canonical path")
    with store._writer():
        verify_approved_windows_launch(
            store, platform=platform, arch=arch, approved_sequence=approved_sequence,
            approved_sha256=approved_sha256, publisher_sha256=publisher_sha256,
            entrypoint=entrypoint, sidecars=sidecars)
        installed = store.home / "installed" / approved_sha256
        executable = installed.joinpath(*_parts(entrypoint))
        for member in (entrypoint, *sidecars):
            path = installed.joinpath(*_parts(member))
            if path.resolve(strict=True) != path or path.lstat().st_nlink != 1:
                raise ValueError("an approved Windows launch member has a writable alias")
        subprocess.Popen([str(executable)], cwd=installed, shell=False)


def open_approved_windows_install_folder(store: VersionStore, **options) -> None:
    """Open the exact active, approved payload directory; never open a file."""
    if not _windows_launch_supported():
        raise OSError("opening an installed Windows folder requires Windows")
    _real_private_directory(store.home)
    if store.home.resolve(strict=True) != store.home:
        raise ValueError("the Windows test store must have a canonical path")
    with store._writer():
        receipt = verify_approved_windows_launch(store, **options)
        installed = store.home / "installed" / receipt["sha256"]
        _real_private_directory(installed.parent)
        _real_private_directory(installed)
        if installed.resolve(strict=True) != installed:
            raise ValueError("the approved Windows folder must have a canonical path")
        os.startfile(str(installed), "open")


@dataclass(frozen=True)
class WindowsUninstallApproval:
    sequence: int
    sha256: str
    entrypoint: str
    sidecars: dict[str, str]


@dataclass(frozen=True)
class WindowsUninstallResult:
    highest: int
    removed: tuple[str, ...]
    remaining: tuple[str, ...]


def uninstall_approved_windows_app(store: VersionStore, *, platform: str, arch: str,
                                    approvals: tuple[WindowsUninstallApproval, ...],
                                    expected_state=None) -> WindowsUninstallResult:
    """Opt-in deactivation and narrow cleanup of the approved current/previous trees.

    The ledger remains at its previous highest sequence. Cache, orphan trees,
    platform, other apps and save locations are never cleanup inputs. Uninstall
    does not use publisher trust to grant execution or open a network source.
    """
    if os.name != "nt":
        raise OSError("Windows uninstall requires Windows")
    if type(approvals) is not tuple or not 1 <= len(approvals) <= 2:
        raise ValueError("explicit Windows uninstall approvals are required")
    approved = {}
    for item in approvals:
        if type(item) is not WindowsUninstallApproval:
            raise ValueError("invalid Windows uninstall approval")
        _approved_windows_target(platform, arch, item.sequence, item.sha256)
        if item.sha256 in approved:
            raise ValueError("duplicate Windows uninstall approval")
        approved[item.sha256] = (item.sequence, item.entrypoint,
                                 _approved_members(item.entrypoint, item.sidecars))

    root = store.home / "installed"

    def private_layout():
        for directory in (store.home, store.blobs, root):
            _real_private_directory(directory)
            if directory.resolve(strict=True) != directory:
                raise ValueError("Windows uninstall parent directory is not canonical")

    def checked_tree(record):
        private_layout()
        _, entrypoint, files = approved[record.sha256]
        archive = store.blobs / record.sha256
        if _digest(archive) != record.sha256 or archive.stat().st_size != record.size:
            raise ValueError("Windows uninstall cache bytes differ from the approved ZIP")
        installed = root / record.sha256
        if installed.resolve(strict=True) != installed:
            raise ValueError("Windows uninstall tree is not in its approved directory")
        actual = _entry_digest(installed, entrypoint, files, permit_only_member_parents=True)
        if actual != _cached_entry_digest(archive, entrypoint, files):
            raise ValueError("Windows uninstall tree differs from the approved ZIP")
        return installed

    def targets(state):
        return tuple(record for record in (state["current"], state["previous"]) if record is not None)

    def verify(state):
        if expected_state is not None and activation_identity(state) != expected_state:
            raise ValueError("显示的卸载版本已经变更")
        records = targets(state)
        if {record.sha256: record.sequence for record in records} != {
                sha: policy[0] for sha, policy in approved.items()} or len(records) != len(approved):
            raise ValueError("Windows uninstall approvals do not match the installed version records")
        for record in records:
            checked_tree(record)
        if expected_state is not None and store.state() != state:
            raise ValueError("卸载校验期间活动版本记录发生变化")

    def cleanup(state):
        removed, remaining = [], []
        for record in targets(state):
            try:
                # Recheck at the destructive boundary. Only this exact tree,
                # not its parent or any extra user files, can be removed.
                shutil.rmtree(checked_tree(record))
            except (OSError, ValueError, BadZipFile):
                remaining.append(record.sha256)
            else:
                removed.append(record.sha256)
        return WindowsUninstallResult(state["highest"], tuple(removed), tuple(remaining))

    return store.deactivate(verify=verify, cleanup=cleanup)
