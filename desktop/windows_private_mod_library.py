"""Prepare the Windows preview's fixed, explicitly requested private MOD directory."""
from base64 import b64encode
import ctypes
import json
import os
from pathlib import Path
import subprocess


_READ_OR_CREATE = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$sidType = [System.Security.Principal.SecurityIdentifier]
$user = [System.Security.Principal.WindowsIdentity]::GetCurrent().User
$system = New-Object System.Security.Principal.SecurityIdentifier('S-1-5-18')
$full = [System.Security.AccessControl.FileSystemRights]::FullControl
$inherit = [System.Security.AccessControl.InheritanceFlags]'ContainerInherit, ObjectInherit'
$propagate = [System.Security.AccessControl.PropagationFlags]::None
$allow = [System.Security.AccessControl.AccessControlType]::Allow

function Assert-RealDirectory([string]$path) {
    $item = Get-Item -LiteralPath $path -Force
    if (-not $item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw 'Not a real directory'
    }
}

function Assert-PrivateDirectory([string]$path, [bool]$parent) {
    Assert-RealDirectory $path
    $acl = [IO.Directory]::GetAccessControl($path)
    if ($acl.GetOwner($sidType) -ne $user -or ($parent -and -not $acl.AreAccessRulesProtected)) {
        throw 'Unexpected MOD directory owner or inheritance'
    }
    $hasUserFullControl = $false
    foreach ($rule in $acl.GetAccessRules($true, $true, $sidType)) {
        if ($rule.AccessControlType -ne $allow -or ($rule.IdentityReference -ne $user -and $rule.IdentityReference -ne $system)) {
            throw 'Unexpected MOD directory access rule'
        }
        if ($rule.IdentityReference -eq $user -and ($rule.FileSystemRights -band $full) -eq $full -and
            ($rule.InheritanceFlags -band $inherit) -eq $inherit -and $rule.PropagationFlags -eq $propagate) {
            $hasUserFullControl = $true
        }
    }
    if (-not $hasUserFullControl) {
        throw 'Missing private access for the current user and future children'
    }
}

$localData = [Environment]::GetFolderPath([Environment+SpecialFolder]::LocalApplicationData)
if (-not [IO.Path]::IsPathRooted($localData) -or $localData.StartsWith('\\')) {
    throw 'Local application data must be a local directory'
}
$ancestor = [IO.DirectoryInfo]::new($localData)
while ($null -ne $ancestor) {
    Assert-RealDirectory $ancestor.FullName
    $ancestor = $ancestor.Parent
}
$path = Join-Path $localData 'MIRA-Local-MOD-Preview'
if (-not (Test-Path -LiteralPath $path)) {
    if ($requireExisting) { throw 'No existing private MOD directory' }
    $acl = New-Object System.Security.AccessControl.DirectorySecurity
    $acl.SetOwner($user)
    $acl.SetAccessRuleProtection($true, $false)
    foreach ($identity in @($user, $system)) {
        $rule = [System.Security.AccessControl.FileSystemAccessRule]::new($identity, $full, $inherit, $propagate, $allow)
        $acl.AddAccessRule($rule)
    }
    [void][IO.Directory]::CreateDirectory($path, $acl)
}
Assert-PrivateDirectory $path $true
$vault = Join-Path $path 'frontier-hub-mod-preview'
if (Test-Path -LiteralPath $vault) {
    Assert-PrivateDirectory $vault $false
} elseif ($requireExisting) {
    throw 'No existing private MOD vault'
}
@{ path = $path } | ConvertTo-Json -Compress
"""


def _system_powershell():
    folder = ctypes.create_unicode_buffer(32768)
    length = ctypes.windll.kernel32.GetSystemDirectoryW(folder, len(folder))
    if not 0 < length < len(folder):
        raise OSError("Windows system directory unavailable")
    return Path(folder.value) / "WindowsPowerShell" / "v1.0" / "powershell.exe"


def _query_private_parent(*, require_existing):
    if os.name != "nt":
        raise OSError("Windows MOD storage is unavailable")
    mode = "$true" if require_existing else "$false"
    command = f"$requireExisting = {mode}\n" + _READ_OR_CREATE
    encoded = b64encode(command.encode("utf-16-le")).decode("ascii")
    try:
        result = subprocess.run(
            [str(_system_powershell()), "-NoLogo", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
            stdin=subprocess.DEVNULL, capture_output=True, check=True, timeout=12,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        path = Path(json.loads(result.stdout)["path"])
        if not path.is_absolute() or path.name != "MIRA-Local-MOD-Preview":
            raise ValueError("Unexpected private directory")
        return path
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
        raise OSError("Windows private MOD directory unavailable") from None


def open_private_parent():
    """Create with a protected DACL or verify existing ACL; never repair or elevate."""
    return _query_private_parent(require_existing=False)


def find_existing_private_vault():
    """Suggest the already-created, verified MIRA MOD vault; never create or bind it."""
    try:
        return _query_private_parent(require_existing=True) / "frontier-hub-mod-preview"
    except OSError:
        return None
