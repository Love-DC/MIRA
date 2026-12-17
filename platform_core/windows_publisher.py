"""Verify a private staged Windows installer without executing it."""
from __future__ import annotations

import ctypes
from hashlib import sha256
from hmac import compare_digest
import os
from pathlib import Path
import re
import stat
import subprocess

_POWERSHELL = r"""
$ErrorActionPreference = 'Stop'
$sig = Microsoft.PowerShell.Security\Get-AuthenticodeSignature -LiteralPath $env:MIRA_INSPECT_PATH
if ($null -eq $sig -or $sig.Status.ToString() -ne 'Valid' -or
    $sig.SignatureType.ToString() -ne 'Authenticode' -or $null -eq $sig.SignerCertificate) {
    throw 'Missing valid embedded Authenticode publisher'
}
$algorithm = [Security.Cryptography.SHA256]::Create()
try {
    $pin = [BitConverter]::ToString($algorithm.ComputeHash($sig.SignerCertificate.RawData)).Replace('-', '').ToLowerInvariant()
    [Console]::Write($pin)
} finally {
    $algorithm.Dispose()
}
"""


def _pin(value):
    return type(value) is str and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _windows_verifier(path: Path) -> str:
    if os.name != "nt":
        raise OSError("Authenticode verification requires Windows")
    directory = ctypes.create_unicode_buffer(32768)
    amount = ctypes.windll.kernel32.GetSystemDirectoryW(directory, len(directory))
    if not 0 < amount < len(directory):
        raise OSError("Cannot find the Windows system directory")
    system = Path(directory.value)
    shell = system / "WindowsPowerShell" / "v1.0"
    env = {**os.environ, "PSModulePath": str(shell / "Modules"), "MIRA_INSPECT_PATH": str(path)}
    try:
        result = subprocess.run([str(shell / "powershell.exe"), "-NoLogo", "-NoProfile",
                                 "-NonInteractive", "-Command", _POWERSHELL], cwd=system,
                                env=env, capture_output=True, timeout=45, check=True)
        return result.stdout.decode("ascii")
    except (subprocess.SubprocessError, UnicodeError) as exc:
        raise ValueError("Windows did not verify a valid embedded Authenticode signature") from exc


def _digest(path: Path) -> str:
    attrs = path.lstat()
    if (not stat.S_ISREG(attrs.st_mode)
            or getattr(attrs, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or not 0 < attrs.st_size <= 8 * 1024**3):
        raise ValueError("Expected a bounded regular staged installer")
    digest, size = sha256(), 0
    with path.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            size += len(block)
            if size > attrs.st_size:
                raise ValueError("Staged installer changed size during verification")
            digest.update(block)
    if size != attrs.st_size:
        raise ValueError("Staged installer changed size during verification")
    return digest.hexdigest()


def verify_installer(path: Path, *, expected_sha256: str, publisher_sha256: str) -> None:
    """Require TUF-bound bytes plus an independent embedded certificate pin.

    The staging directory must be private to the caller. Verification does not
    execute or grant persistent authorization to execute the staged installer.
    """
    if not _pin(expected_sha256) or not _pin(publisher_sha256):
        raise ValueError("Expected lowercase SHA-256 pins")
    if not path.is_absolute() or path.suffix.lower() != ".exe":
        raise ValueError("Expected an absolute staged Windows installer .exe path")
    if not compare_digest(_digest(path), expected_sha256):
        raise ValueError("Staged installer SHA-256 differs from TUF")
    signer = _windows_verifier(path)
    if not _pin(signer) or not compare_digest(signer, publisher_sha256):
        raise ValueError("Installer does not have the independently pinned publisher")
    if not compare_digest(_digest(path), expected_sha256):
        raise ValueError("Staged installer changed during publisher verification")
