"""Experimental non-launching Windows installation for explicit app policies."""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
import re
import shutil
import stat

from .desktop_bundle import _parts, prepare_desktop_candidate
from .https_transport import _private_directory
from .signed_release import stage_signed_release
from .version_store import CachedRelease, VersionStore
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


async def install_approved_windows_app(updater, store: VersionStore, *,
                                       platform: str, arch: str, approved_sequence: int, approved_sha256: str,
                                       publisher_sha256: str, entrypoint: str,
                                       sidecars: dict[str, str]) -> InstalledWindowsApp:
    """Install, but do not launch, one independently approved Windows ZIP.

    This is an opt-in API with no desktop route or default app strategy.
    The caller supplies a TUF updater with independent trust/transport/cache
    and an OS-private app/channel/platform store. The entrypoint and all
    permitted sidecars and pins come from independent approval, never from a
    release manifest. Previously installed trees are not overwritten.
    """
    if (platform, arch) != ("windows", "x86_64"):
        raise ValueError("an explicit Windows x64 installation target is required")
    if (type(approved_sequence) is not int or not 1 <= approved_sequence < 2**53
            or not _sha256(approved_sha256) or not _sha256(publisher_sha256)):
        raise ValueError("an explicit Windows sequence, package SHA-256 and publisher pin are required")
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

    _real_private_directory(store.home)
    _real_private_directory(store.blobs)
    current = store.verified_state()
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
                actual = {path.relative_to(candidate.directory).as_posix()
                          for path in candidate.directory.rglob("*") if path.is_file()}
                if actual != {entrypoint, *files}:
                    raise ValueError("installed files differ from the explicit app policy")
                for name, pin in files.items():
                    if _digest(candidate.directory / name) != pin:
                        raise ValueError("an approved Windows sidecar does not match")
                verify_installer(candidate.executable, expected_sha256=_digest(candidate.executable),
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
                              highest_sequence=current["highest"]) as release:
        if (release.sequence, release.sha256) != (approved_sequence, approved_sha256):
            raise ValueError("signed Windows candidate changed since approval")
        # Helpers above perform the content checks under the lock. Health/launch
        # is deliberately not part of this installation-only API.
        record = await store.activate(release, validate=lambda *_: True, health=lambda *_: True,
                                      publication=publish)
    return InstalledWindowsApp(record, destination)
