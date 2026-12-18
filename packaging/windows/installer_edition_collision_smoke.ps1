param(
    [Parameter(Mandatory)][string]$StandardSetup,
    [Parameter(Mandatory)][string]$CreatorSetup
)

$ErrorActionPreference = 'Stop'
if ($env:GITHUB_ACTIONS -ne 'true' -or -not $env:RUNNER_TEMP) {
    throw 'Run the isolated two-edition installer witness on a Windows Actions runner only.'
}
$reg = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall'
$standardKey = Join-Path $reg 'MIRA Preview_is1'
$creatorKey = Join-Path $reg 'MIRA Preview with Creator_is1'
if ((Test-Path $standardKey) -or (Test-Path $creatorKey)) { throw 'Refusing to touch existing installations.' }
$base = Join-Path $env:RUNNER_TEMP ('mira-edition-test-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $base | Out-Null
$standard = Join-Path $base 'Standard App'
$creator = Join-Path $base 'Creator App'
$standardExe = Join-Path $standard 'FrontierHub.exe'
$creatorExe = Join-Path $creator 'FrontierHub.exe'

function Install-Edition([string]$Setup, [string]$Dir, [string]$Name) {
    $log = Join-Path $base ($Name + '.log')
    $args = @('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/SP-', '/LANG=english',
        '/TASKS=""', ('/DIR="' + $Dir + '"'), ('/LOG="' + $log + '"'))
    $process = Start-Process -FilePath $Setup -ArgumentList $args -PassThru
    if (-not $process.WaitForExit(25000)) {
        $process.Kill()
        throw "Installer did not finish for $Name."
    }
    return @{ Code = $process.ExitCode; Log = $log }
}

function Assert-Install([string]$Key, [string]$Dir, [string]$Label) {
    $location = (Get-ItemProperty -LiteralPath $Key -Name InstallLocation).InstallLocation.TrimEnd('\')
    if ($location -ine $Dir) { throw "Wrong edition installation record for $Label." }
    $marker = Get-Content -LiteralPath (Join-Path $Dir 'FrontierHub.exe') -Raw
    if ($marker -cne $Label) { throw "Unexpected file content for $Label." }
}

function Remove-Edition([string]$Dir) {
    $exe = Join-Path $Dir 'unins000.exe'
    if (Test-Path -LiteralPath $exe) {
        $p = Start-Process -FilePath $exe -ArgumentList '/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART' -Wait -PassThru
        if ($p.ExitCode -ne 0) { throw 'Failed to clean up isolated edition.' }
    }
}

try {
    if ((Install-Edition $StandardSetup $standard 'standard').Code -ne 0) { throw 'Initial standard install failed.' }
    Assert-Install $standardKey $standard 'standard-edition-fixture'
    $stdHash = (Get-FileHash -LiteralPath $standardExe).Hash

    $rejected = Install-Edition $CreatorSetup ($standard.ToUpperInvariant() + '\') 'reject-creator'
    if ($rejected.Code -eq 0 -or -not (Select-String -LiteralPath $rejected.Log -SimpleMatch 'Another edition of MIRA is already installed in this folder.')) {
        throw 'Creator install into the standard directory did not reach the exact product guard.'
    }
    if ((Test-Path $creatorKey) -or (Get-FileHash -LiteralPath $standardExe).Hash -cne $stdHash) {
        throw 'Refused Creator install changed the standard installation.'
    }
    Assert-Install $standardKey $standard 'standard-edition-fixture'

    if ((Install-Edition $StandardSetup $standard 'same-edition-reinstall').Code -ne 0) {
        throw 'Guard unexpectedly blocked standard reinstall.'
    }
    if ((Install-Edition $CreatorSetup $creator 'creator-separate').Code -ne 0) {
        throw 'Guard unexpectedly blocked Creator in a separate directory.'
    }
    Assert-Install $creatorKey $creator 'creator-edition-fixture'
    $creatorHash = (Get-FileHash -LiteralPath $creatorExe).Hash

    $rejected = Install-Edition $StandardSetup $creator 'reject-standard'
    if ($rejected.Code -eq 0 -or -not (Select-String -LiteralPath $rejected.Log -SimpleMatch 'Another edition of MIRA is already installed in this folder.')) {
        throw 'Standard install into the Creator directory did not reach the exact product guard.'
    }
    if ((Get-FileHash -LiteralPath $creatorExe).Hash -cne $creatorHash) {
        throw 'Refused standard install changed the Creator installation.'
    }
    Assert-Install $standardKey $standard 'standard-edition-fixture'
    Assert-Install $creatorKey $creator 'creator-edition-fixture'
    Remove-Edition $standard
    if ((Test-Path -LiteralPath $standardKey) -or (Test-Path -LiteralPath $standardExe)) {
        throw 'Standard edition did not uninstall.'
    }
    Assert-Install $creatorKey $creator 'creator-edition-fixture'
    'MIRA_SETUP_EDITIONS collision_both_directions=blocked case_slash_variant=blocked registered_files_unchanged=true reinstall=ok separate_install=ok independent_uninstall=ok'
} finally {
    Remove-Edition $creator
    Remove-Edition $standard
}
