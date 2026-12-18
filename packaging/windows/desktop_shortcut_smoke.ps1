param(
    [Parameter(Mandatory = $true)][string]$Setup,
    [ValidateSet('MIRA Preview', 'MIRA Preview with Creator')][string]$AppName = 'MIRA Preview'
)

$ErrorActionPreference = 'Stop'
if ($env:GITHUB_ACTIONS -ne 'true' -or -not $env:RUNNER_TEMP) {
    throw 'This integration test installs a preview and may only run on an isolated Actions runner.'
}
$setupPath = (Resolve-Path -LiteralPath $Setup).Path
$work = Join-Path $env:RUNNER_TEMP ('mira-desktop-shortcut-' + [guid]::NewGuid().ToString('N'))
$deskDir = [Environment]::GetFolderPath([Environment+SpecialFolder]::DesktopDirectory,
    [Environment+SpecialFolderOption]::DoNotVerify)
$programs = [Environment]::GetFolderPath([Environment+SpecialFolder]::Programs)
$uninstallKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall'
$appKey = Join-Path $uninstallKey ($AppName + '_is1')
$desktopLink = Join-Path $deskDir ($AppName + '.lnk')
if ((Test-Path -LiteralPath $desktopLink) -or (Test-Path -LiteralPath $appKey)) {
    throw 'Refusing to run with a preexisting preview install or desktop shortcut.'
}
New-Item -Path $work -ItemType Directory | Out-Null
$marker = Join-Path $work 'unrelated-user-file.txt'
'keep' | Set-Content -LiteralPath $marker
$wscript = New-Object -ComObject WScript.Shell

function Assert-LauncherLink([string]$LinkPath, [string]$Launcher) {
    if (-not (Test-Path -LiteralPath $LinkPath -PathType Leaf)) { throw 'Expected shortcut was not created.' }
    $item = $wscript.CreateShortcut($LinkPath)
    if ($item.TargetPath -ine $Launcher -or $item.Arguments) {
        throw 'Shortcut does not directly target the installed GUI without arguments.'
    }
}

foreach ($optIn in @($false, $true)) {
    $label = if ($optIn) { 'opt-in' } else { 'default' }
    $install = Join-Path $work $label
    $group = 'MIRA Desktop Shortcut Test ' + [guid]::NewGuid().ToString('N')
    $startLink = Join-Path (Join-Path $programs $group) ($AppName + '.lnk')
    $launcher = Join-Path $install 'FrontierHub.exe'
    $uninstaller = Join-Path $install 'unins000.exe'
    $setupLog = Join-Path $work ($label + '-setup.log')
    $setupArgs = @('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/SP-',
        ('/DIR="' + $install + '"'), ('/GROUP="' + $group + '"'), ('/LOG="' + $setupLog + '"'))
    if ($optIn) { $setupArgs += '/TASKS=desktopicon' }
    try {
        $process = Start-Process -FilePath $setupPath -ArgumentList $setupArgs -Wait -PassThru
        if ($process.ExitCode -ne 0) { throw "Installing the $label preview failed: $($process.ExitCode)" }
        if (-not (Test-Path -LiteralPath $launcher -PathType Leaf)) { throw 'The GUI executable is missing.' }
        Assert-LauncherLink $startLink $launcher
        if ($optIn) {
            Assert-LauncherLink $desktopLink $launcher
        } elseif (Test-Path -LiteralPath $desktopLink) {
            throw 'Default installation must not create a desktop shortcut.'
        }
        $unexpected = Get-Process -Name FrontierHub -ErrorAction SilentlyContinue |
            Where-Object { $_.Path -ieq $launcher }
        if ($unexpected) { throw 'Installing the shortcut must not cause the launcher to start.' }
        "MIRA_DESKTOP_SHORTCUT stage=$label shortcut=$(Test-Path -LiteralPath $desktopLink) start_menu=direct_gui"
    } finally {
        if (Test-Path -LiteralPath $uninstaller -PathType Leaf) {
            $remove = Start-Process -FilePath $uninstaller -ArgumentList @('/VERYSILENT',
                '/SUPPRESSMSGBOXES', '/NORESTART') -Wait -PassThru
            if ($remove.ExitCode -ne 0) { throw "Preview uninstall failed: $($remove.ExitCode)" }
        }
    }
    if ((Test-Path -LiteralPath $desktopLink) -or (Test-Path -LiteralPath $startLink) -or
            (Test-Path -LiteralPath $launcher) -or (Test-Path -LiteralPath $appKey)) {
        throw 'Uninstall left a preview executable, shortcut, or registration.'
    }
    if ((Get-Content -LiteralPath $marker -Raw).Trim() -ne 'keep') { throw 'Uninstall affected an unrelated file.' }
    "MIRA_DESKTOP_SHORTCUT stage=$label uninstall=clean unrelated=preserved"
}
