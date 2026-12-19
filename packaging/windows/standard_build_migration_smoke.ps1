param(
    [Parameter(Mandatory)][string]$ArchiveA,
    [Parameter(Mandatory)][string]$ArchiveB
)
$ErrorActionPreference = 'Stop'
if (-not $IsWindows -or $env:GITHUB_ACTIONS -ne 'true' -or $env:MIRA_MIGRATION_RUNNER -ne 'github-hosted' -or
    $env:GITHUB_REPOSITORY -ne 'Love-DC/MIRA' -or -not $env:RUNNER_TEMP) {
    throw 'Run only on the isolated GitHub-hosted MIRA Windows test runner.'
}

$commitA = '4c3cce28d63ec4590828f5ba68a33183723ffab8'
$commitB = '34c2607b32ecfb3b6cb45c32368927027fd32b41'
$shaA = '4eb4ea9b03a1d969f41d194e3ef0d7721ef0148bd99df7897913689ebf8ade29'
$shaB = '7c9325b0c1368cbc060cc822a1d5b67851a2e8ec7a4b0c38cc5a5e97dfcbd7b2'
$root = Join-Path $env:RUNNER_TEMP ('mira-build-migration-' + [guid]::NewGuid().ToString('N'))
$install = Join-Path $root 'installed'
$profile = Join-Path $root 'profile'
$save = Join-Path $profile 'independent-test-save'
$group = 'MIRA Migration Fixture ' + [guid]::NewGuid().ToString('N')
$programs = [Environment]::GetFolderPath('Programs')
$groupDir = Join-Path $programs $group
$shortcut = Join-Path $groupDir 'MIRA Preview.lnk'
$reg = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall'
$key = Join-Path $reg 'MIRA Preview_is1'
$launcher = Join-Path $install 'FrontierHub.exe'
$cli = Join-Path $install 'FrontierHub-CLI.exe'
$uninstall = Join-Path $install 'unins000.exe'
$marker = Join-Path $save 'platform-check-fixture-v1.marker'
$outerLocal = $env:LOCALAPPDATA
$outerRoaming = $env:APPDATA

function Registrations {
    Get-ChildItem -LiteralPath $reg -ErrorAction SilentlyContinue | ForEach-Object {
        $entry = Get-ItemProperty -LiteralPath $_.PSPath -ErrorAction SilentlyContinue
        if ($entry.DisplayName -like 'MIRA Preview*') { $entry }
    }
}
if ((Test-Path $key) -or (Test-Path $groupDir) -or @(Registrations).Count -ne 0) {
    throw 'This runner already has a MIRA installation; refuse to replace it.'
}
New-Item -Path $root,$profile,$save -ItemType Directory | Out-Null

function Resolve-Setup([string]$Archive, [string]$Expected, [string]$Label) {
    $zip = (Resolve-Path -LiteralPath $Archive).Path
    if ((Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash -ine $Expected) {
        throw "Unexpected bytes for the fixed $Label test artifact."
    }
    $dest = Join-Path $root $Label
    Expand-Archive -LiteralPath $zip -DestinationPath $dest
    $exe = @(Get-ChildItem -LiteralPath $dest -File -Recurse -Filter '*.exe')
    if ($exe.Count -ne 1 -or $exe[0].Name -cne 'FrontierHub-Preview-Windows-x64.exe') {
        throw "The fixed $Label artifact does not contain its expected Inno Setup executable."
    }
    return $exe[0].FullName
}

function Run-Setup([string]$Exe, [string[]]$Parameters, [string]$Phase) {
    # Never unblock a file, alter Windows protection or dismiss an OS prompt.
    $process = Start-Process -FilePath $Exe -ArgumentList $Parameters -PassThru
    if (-not $process.WaitForExit(60000)) {
        $process.Kill()
        throw "The isolated $Phase did not finish; possible OS block. Do not bypass."
    }
    if ($process.ExitCode -ne 0) {
        throw "The isolated $Phase did not complete (exit $($process.ExitCode))."
    }
}

function Install-Build([string]$Setup, [string]$Phase) {
    Run-Setup $Setup @('/VERYSILENT', '/NORESTART', '/SP-',
        ('/DIR="' + $install + '"'), ('/GROUP="' + $group + '"'),
        ('/LOG="' + (Join-Path $root "$Phase.log") + '"')) $Phase
    $entries = @(Registrations)
    if ($entries.Count -ne 1 -or -not (Test-Path -LiteralPath $key) -or
        $entries[0].InstallLocation.TrimEnd('\') -ine $install -or -not (Test-Path -LiteralPath $uninstall)) {
        throw "The $Phase install was not exactly one registration at the original Standard location."
    }
    if (-not (Test-Path -LiteralPath $shortcut)) { throw 'The Standard Start menu shortcut is absent.' }
    $link = (New-Object -ComObject WScript.Shell).CreateShortcut($shortcut)
    if ($link.TargetPath -ine $launcher -or $link.Arguments -or
        @(Get-ChildItem -LiteralPath $groupDir -File -Filter '*.lnk').Count -ne 1) {
        throw "The $Phase Start menu shortcut is not one unchanged GUI entry."
    }
}

function Test-Identity([string]$Commit) {
    & (Join-Path $PSScriptRoot 'build_identity_smoke.ps1') -Preview $install -ExpectedCommit $Commit
    if (-not $?) { throw 'The installed GUI/CLI identity check failed.' }
}

function Data-Hashes {
    @(Get-ChildItem -LiteralPath $profile -File -Recurse | Sort-Object FullName | ForEach-Object {
        $_.FullName.Substring($profile.Length) + '=' + (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash
    }) -join [Environment]::NewLine
}

try {
    $a = Resolve-Setup $ArchiveA $shaA 'standard-a'
    $b = Resolve-Setup $ArchiveB $shaB 'standard-b'
    Install-Build $a 'initial-a'
    $env:LOCALAPPDATA = $profile
    $env:APPDATA = $profile
    Test-Identity $commitA
    $fixture = Join-Path $install '_internal\fixtures\platform-check-preview\A\platform-check.exe'
    @'
from pathlib import Path
import sys
from desktop.fixture_ui import default_store
from platform_core.fixture_install import FixtureStore

store = FixtureStore(default_store())
store.install("A", Path(sys.argv[1]))
if store.launch(action="write", state_dir=Path(sys.argv[2])) != 0:
    raise SystemExit("Could not create the isolated test-app save marker")
'@ | python - $fixture $save
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $marker -PathType Leaf)) {
        throw 'Could not prepare actual isolated Platform Check state under A.'
    }
    $before = (& $cli --fixture-status) -join [Environment]::NewLine
    if ($LASTEXITCODE -ne 0) { throw 'Installed A did not read fixture state.' }
    $state = $before | ConvertFrom-Json
    if ($state.current.slot -ne 'A' -or -not $state.current.verified -or $null -ne $state.previous) {
        throw 'Need verified A fixture and no previous fixture version before migrating the launcher.'
    }
    $snapshot = Data-Hashes
    $env:LOCALAPPDATA = $outerLocal
    $env:APPDATA = $outerRoaming
    Install-Build $b 'in-place-b-without-uninstalling-a'
    $env:LOCALAPPDATA = $profile
    $env:APPDATA = $profile
    Test-Identity $commitB
    $after = (& $cli --fixture-status) -join [Environment]::NewLine
    if ($LASTEXITCODE -ne 0 -or $after -cne $before -or (Data-Hashes) -cne $snapshot) {
        throw 'B failed to read the same isolated A state or changed its files.'
    }
} finally {
    $env:LOCALAPPDATA = $outerLocal
    $env:APPDATA = $outerRoaming
    if ((Test-Path -LiteralPath $key) -and (Test-Path -LiteralPath $uninstall -PathType Leaf)) {
        if ((Get-ItemProperty -LiteralPath $key).InstallLocation.TrimEnd('\') -ine $install) {
            throw 'This registry record is no longer ours; refuse to uninstall.'
        }
        Run-Setup $uninstall @('/VERYSILENT', '/NORESTART', ('/LOG="' + (Join-Path $root 'cleanup.log') + '"')) 'uninstall-test-copy'
    }
}
if (@(Registrations).Count -ne 0 -or (Test-Path -LiteralPath $shortcut) -or (Test-Path -LiteralPath $launcher) -or
    (Data-Hashes) -cne $snapshot) {
    throw 'Uninstall did not remove just the tested launcher while preserving isolated state.'
}
'MIRA_STANDARD_BUILD_MIGRATION same_appid=1 installs=2 pre_b_uninstall=0 one_registration=1 shortcut=1 A_exact=1 B_exact=1 old_state_unchanged=1 final_uninstall=1'
