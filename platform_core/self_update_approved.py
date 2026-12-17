"""Verify one explicitly approved Windows self-update ZIP without activation."""
from pathlib import Path
import re

from .desktop_bundle import prepare_desktop_candidate
from .https_transport import _private_directory
from .signed_release import stage_signed_release
from .version_store import CachedRelease
from .windows_publisher import _digest, verify_installer

# Fixed by the MIRA Windows build, not by TUF metadata or the package.
INSTALLER = "FrontierHub-Preview-Windows-x64.exe"


def verify_approved_update(updater, *, highest_sequence: int, approved_sequence: int,
                           approved_sha256: str, publisher_sha256: str, scratch: Path) -> dict:
    """Compare independent pins and return a receipt, never the staged path.

    The user-approved sequence and ZIP SHA-256 come from the trusted preview.
    Publisher pin is separate trusted application configuration (not from the
    ZIP/feed). The caller serializes access to the independently rooted updater
    and controls the private scratch Windows ACL. This neither starts nor marks
    an installed attempt, and must not be used as later proof of runtime health.
    """
    if (type(highest_sequence) is not int or type(approved_sequence) is not int
            or not 1 <= highest_sequence < approved_sequence < 2**53):
        raise ValueError("approved MIRA sequence must advance the trusted installed sequence")
    for digest in (approved_sha256, publisher_sha256):
        if type(digest) is not str or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError("an explicit lowercase SHA-256 pin is required")
    _private_directory(scratch)
    with stage_signed_release(updater, app_id="mira", channel="preview", platform="windows",
                              arch="x86_64", highest_sequence=highest_sequence) as package:
        if (package.sequence, package.sha256) != (approved_sequence, approved_sha256):
            raise ValueError("signed MIRA candidate changed since approval")
        record = CachedRelease(package.version, package.sequence, package.kind, package.sha256,
                               package.path.stat().st_size)
        with prepare_desktop_candidate(package.path, record, scratch=scratch,
                                       entrypoint=INSTALLER) as candidate:
            # The installer is one exact, extracted member of the approved TUF
            # archive. Authenticate the leaf signer and verify bytes again.
            installer_sha256 = _digest(candidate.executable)
            verify_installer(candidate.executable, expected_sha256=installer_sha256,
                             publisher_sha256=publisher_sha256)
        return dict(app_id="mira", channel="preview", platform="windows", arch="x86_64",
                    version=record.version, sequence=record.sequence, sha256=record.sha256,
                    installer_sha256=installer_sha256, activation="not-performed")
