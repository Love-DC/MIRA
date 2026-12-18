param(
    [Parameter(Mandatory = $true)][string]$Preview,
    [Parameter(Mandatory = $true)][ValidatePattern('^[0-9a-f]{40}$')][string]$ExpectedCommit
)

$ErrorActionPreference = 'Stop'
if ($env:GITHUB_ACTIONS -ne 'true' -or -not $env:RUNNER_TEMP) {
    throw 'This packaged GUI test is restricted to an isolated Windows Actions runner.'
}
$bundle = (Resolve-Path -LiteralPath $Preview).Path
$raw = & (Join-Path $bundle 'FrontierHub-CLI.exe') --build-info
if ($LASTEXITCODE -ne 0 -or ($raw | ConvertFrom-Json).build_base_commit -cne $ExpectedCommit) {
    throw 'The packaged CLI did not show the actual build checkout.'
}
$short = $ExpectedCommit.Substring(0, 12)
$normalTitle = 'MIRA · 应用库'
$helpTitle = 'MIRA · 预览说明 · 构建 ' + $short
$gui = Start-Process -FilePath (Join-Path $bundle 'FrontierHub.exe') -PassThru
try {
    $until = [DateTime]::UtcNow.AddSeconds(15)
    do {
        $gui.Refresh()
        if ($gui.HasExited) { throw 'The packaged preview GUI exited before its library appeared.' }
        if ($gui.MainWindowTitle -ceq $normalTitle) { break }
        Start-Sleep -Milliseconds 150
    } while ([DateTime]::UtcNow -lt $until)
    if ($gui.MainWindowTitle -cne $normalTitle) { throw 'The normal preview library window did not appear.' }
    $shell = New-Object -ComObject WScript.Shell
    if (-not $shell.AppActivate($gui.Id)) { throw 'The runner did not focus the preview window.' }
    $shell.SendKeys('{F1}')
    $until = [DateTime]::UtcNow.AddSeconds(10)
    do {
        $gui.Refresh()
        if ($gui.HasExited) { throw 'The preview exited while opening help.' }
        if ($gui.MainWindowTitle -ceq $helpTitle) { break }
        Start-Sleep -Milliseconds 150
    } while ([DateTime]::UtcNow -lt $until)
    if ($gui.MainWindowTitle -cne $helpTitle) {
        throw 'The actual packaged GUI help did not match the short build label from the packaged CLI.'
    }
    "MIRA_WINDOWS_BUILD_IDENTITY gui_help=$short cli_matches_exact=true normal_window=unchanged"
    if (-not $gui.CloseMainWindow() -or -not $gui.WaitForExit(10000) -or $gui.ExitCode -ne 0) {
        throw 'Preview GUI did not close normally.'
    }
} finally {
    if (-not $gui.HasExited) { $gui.Kill() }
}
