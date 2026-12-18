param([Parameter(Mandatory = $true)][string]$Setup)

$ErrorActionPreference = 'Stop'
if ($env:GITHUB_ACTIONS -ne 'true' -or -not $env:RUNNER_TEMP) {
    throw 'This wizard check is for an isolated Windows Actions runner.'
}
$setupPath = (Resolve-Path -LiteralPath $Setup).Path

function Get-SetupProcesses($ids) {
    # Inno Setup launches its interactive wizard in a child process.
    foreach ($p in @($ids)) {
        foreach ($child in Get-CimInstance -ClassName Win32_Process -Filter "ParentProcessId = $p") {
            [void]$ids.Add([int]$child.ProcessId)
        }
    }
    Get-Process -Id @($ids) -ErrorAction SilentlyContinue
}

foreach ($language in @(
    @{ Key = 'zhcn'; Caption = '^安装\s*-\s*MIRA Preview(?:\s+版本\s+\d+(?:\.\d+)*)?$' },
    @{ Key = 'english'; Caption = '^Setup\s*-\s*MIRA Preview(?:\s+version\s+\d+(?:\.\d+)*)?$' }
)) {
    $directory = Join-Path $env:RUNNER_TEMP ('mira-language-' + [guid]::NewGuid().ToString('N'))
    $start = Start-Process -FilePath $setupPath -ArgumentList @(
        '/SP-', ('/LANG=' + $language.Key), ('/DIR="' + $directory + '"')
    ) -PassThru
    $owned = [Collections.Generic.HashSet[int]]::new()
    [void]$owned.Add($start.Id)
    $visible = $null
    $seen = @()
    $until = [DateTime]::UtcNow.AddSeconds(20)
    try {
        do {
            $windows = @(Get-SetupProcesses $owned | Where-Object { $_.MainWindowHandle -ne 0 })
            $seen += $windows.MainWindowTitle
            $visible = $windows | Where-Object { $_.MainWindowTitle -cmatch $language.Caption } |
                Select-Object -First 1
            if (-not $visible) { Start-Sleep -Milliseconds 150 }
        } while (-not $visible -and [DateTime]::UtcNow -lt $until)
        if (-not $visible) {
            throw ("No real " + $language.Key + " wizard title. Seen: " + (($seen | Select-Object -Unique) -join ' | '))
        }
        "MIRA_SETUP_LANGUAGE key=$($language.Key) actual_window_title=$($visible.MainWindowTitle)"
    } finally {
        # No generated input presses Install. Stop only this test's setup tree.
        Get-SetupProcesses $owned | Stop-Process -Force -ErrorAction SilentlyContinue
    }
    if (Test-Path -LiteralPath $directory) { throw 'Viewing the wizard must not install anything.' }
}
