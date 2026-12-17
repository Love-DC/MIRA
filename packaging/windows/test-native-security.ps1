# Test-only. Run on the hosted Windows preview job, after the pinned fixture
# binaries have been downloaded. Never alter a Windows trusted root store.
[CmdletBinding()]
param([Parameter(Mandatory)][string]$FixtureRoot)

$ErrorActionPreference = 'Stop'
if (-not $IsWindows -or $env:GITHUB_ACTIONS -cne 'true' -or -not $env:RUNNER_TEMP) {
    throw 'This probe only runs on the disposable GitHub Actions Windows job'
}
$runnerTemp = [IO.Path]::GetFullPath($env:RUNNER_TEMP).TrimEnd('\') + '\'
$fixtureRootPath = [IO.Path]::GetFullPath($FixtureRoot)
if (-not $fixtureRootPath.StartsWith($runnerTemp, [StringComparison]::OrdinalIgnoreCase)) {
    throw 'Fixture path must be in this job temporary directory'
}
@'
from hashlib import sha256
from pathlib import Path
import sys

from platform_core.preview_launch import PINS

directory = Path(sys.argv[1])
for slot, expected in PINS["Windows"].items():
    path = directory / slot / "platform-check.exe"
    if path.is_symlink() or sha256(path.read_bytes()).hexdigest() != expected:
        raise SystemExit("The native security probe requires the exact built-in fixture")
'@ | python - $fixtureRootPath
if ($LASTEXITCODE -ne 0) { throw 'Pinned fixture validation failed' }

$id = [Guid]::NewGuid().ToString('N')
$work = Join-Path $env:RUNNER_TEMP ('mira-native-security-' + $id)
$cert = $null
try {
  New-Item -Type Directory -Path $work | Out-Null
  $binary = Join-Path $work 'fixture-to-sign.exe'
  Copy-Item -LiteralPath (Join-Path $fixtureRootPath 'A/platform-check.exe') -Destination $binary
  $cert = New-SelfSignedCertificate -Type CodeSigningCert -Subject ('CN=MIRA CI fixture ' + $id) -CertStoreLocation Cert:\CurrentUser\My -KeyExportPolicy NonExportable -HashAlgorithm SHA256 -NotAfter (Get-Date).AddHours(1)
  Write-Output 'MIRA_NATIVE_AUTHENTICODE certificate=generated'
  $sign = Set-AuthenticodeSignature -LiteralPath $binary -Certificate $cert -HashAlgorithm SHA256
  if ($null -eq $sign.SignerCertificate -or $sign.SignerCertificate.Thumbprint -cne $cert.Thumbprint) {
    throw 'Test fixture certificate did not sign its single executable'
  }
  if ((Get-AuthenticodeSignature -LiteralPath $binary).Status.ToString() -eq 'Valid') {
    throw 'Untrusted fixture must not be accepted'
  }
  Write-Output 'MIRA_NATIVE_AUTHENTICODE fixture=signed_untrusted'
  # Use an installed Microsoft tool only as a read-only data fixture.
  # This probe never trusts the self-signed certificate or makes it a release option.
  # The leaf pin comes from that independently selected installed file,
  # not from the temporary TUF feed or the signed candidate ZIP.
  $paths = @(
    (Join-Path $PSHOME 'pwsh.exe'),
    (Join-Path $env:ProgramFiles 'dotnet\dotnet.exe'),
    (Join-Path $env:ProgramFiles 'Microsoft Visual Studio\2022\Enterprise\Common7\IDE\devenv.exe'),
    (Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe')
  )
  $trusted = $null
  $trustedPath = $null
  foreach ($candidate in $paths) {
    if (-not (Test-Path -LiteralPath $candidate -PathType Leaf)) { continue }
    $candidateSignature = Get-AuthenticodeSignature -LiteralPath $candidate
    if ($candidateSignature.Status.ToString() -eq 'Valid' -and
        $candidateSignature.SignatureType.ToString() -eq 'Authenticode' -and
        $candidateSignature.SignerCertificate.Subject -match '(^|,\s*)O=Microsoft Corporation(,|$)') {
      $trusted = $candidateSignature
      $trustedPath = $candidate
      break
    }
  }
  if ($null -eq $trusted) { throw 'No known embedded-signed Microsoft data fixture on this hosted runner' }
  $approvedFixture = Join-Path $work 'already-trusted.exe'
  Copy-Item -LiteralPath $trustedPath -Destination $approvedFixture
  Write-Output 'MIRA_NATIVE_AUTHENTICODE fixture=installed_trust_selected'
  $sha = [System.Security.Cryptography.SHA256]::Create()
  try {
    $env:MIRA_NATIVE_PUBLISHER_SHA256 = [Convert]::ToHexString($sha.ComputeHash($trusted.SignerCertificate.RawData)).ToLowerInvariant()
    $env:MIRA_NATIVE_SIGNED_FIXTURE = $approvedFixture
    $env:MIRA_NATIVE_UNTRUSTED_FIXTURE = $binary
    $env:MIRA_NATIVE_UNTRUSTED_SHA256 = [Convert]::ToHexString($sha.ComputeHash($cert.RawData)).ToLowerInvariant()
    python -m unittest discover -s tests -p test_self_update_approved.py -v
    if ($LASTEXITCODE -ne 0) { throw 'Native publisher and TUF tests failed' }
    $env:MIRA_NATIVE_STAGE_FIXTURES = $fixtureRootPath
    python -m unittest discover -s tests -p test_native_stage_switch.py -v
    if ($LASTEXITCODE -ne 0) { throw 'Virtual app eligibility and health transaction failed' }
    python -m unittest discover -s tests -p test_windows_game_install.py -v
    if ($LASTEXITCODE -ne 0) { throw 'Independent Windows installation transaction failed' }
  } finally {
    $sha.Dispose()
  }
} finally {
  try {
    Remove-Item Env:\MIRA_NATIVE_PUBLISHER_SHA256,Env:\MIRA_NATIVE_SIGNED_FIXTURE,Env:\MIRA_NATIVE_UNTRUSTED_FIXTURE,Env:\MIRA_NATIVE_UNTRUSTED_SHA256,Env:\MIRA_NATIVE_STAGE_FIXTURES -ErrorAction SilentlyContinue
    if ($null -ne $cert) {
      $runnerKey = 'Cert:\CurrentUser\My\' + $cert.Thumbprint
      if (Test-Path -LiteralPath $runnerKey) { Remove-Item -LiteralPath $runnerKey -DeleteKey -Force }
    }
  } finally {
    if (Test-Path -LiteralPath $work) { Remove-Item -LiteralPath $work -Recurse -Force }
  }
}
Write-Output 'MIRA_NATIVE_AUTHENTICODE_TUF result=passed'
