param([Parameter(Mandatory = $true)][string]$Preview)

$ErrorActionPreference = 'Stop'
if ($env:GITHUB_ACTIONS -ne 'true' -or -not $env:RUNNER_TEMP) {
    throw 'This check damages only a disposable copy on an isolated Windows runner.'
}
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
using System.Text;
public static class MiraDialogText {
    private delegate bool EnumProc(IntPtr window, IntPtr data);
    [DllImport("user32.dll")]
    private static extern bool EnumChildWindows(IntPtr parent, EnumProc cb, IntPtr data);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)]
    private static extern int GetClassName(IntPtr window, StringBuilder text, int max);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)]
    private static extern IntPtr SendMessageTimeout(IntPtr window, uint msg, UIntPtr max, StringBuilder text,
        uint mode, uint milliseconds, out UIntPtr result);
    public static string Read(IntPtr parent) {
        StringBuilder result = new StringBuilder();
        EnumChildWindows(parent, delegate(IntPtr child, IntPtr unused) {
            StringBuilder name = new StringBuilder(64);
            GetClassName(child, name, name.Capacity);
            if (name.ToString() == "Static") {
                StringBuilder payload = new StringBuilder(512);
                UIntPtr chars;
                SendMessageTimeout(child, 0x000D, (UIntPtr)payload.Capacity, payload, 2, 500, out chars);
                result.Append(payload.ToString());
            }
            return true;
        }, IntPtr.Zero);
        return result.ToString();
    }
}
'@

$source = (Resolve-Path -LiteralPath $Preview).Path
$work = Join-Path $env:RUNNER_TEMP ('mira-startup-failure-' + [guid]::NewGuid().ToString('N'))
$copy = Join-Path $work 'damaged'
New-Item -ItemType Directory -Path $work | Out-Null
Copy-Item -LiteralPath $source -Destination $copy -Recurse
$catalog = Join-Path $copy '_internal\fixtures\preview\catalog.json'
if (-not (Test-Path -LiteralPath $catalog -PathType Leaf)) { throw 'Missing packaged catalog in test copy.' }
$healthy = & (Join-Path $source 'FrontierHub-CLI.exe') --headless
if ($LASTEXITCODE -ne 0 -or @($healthy | ConvertFrom-Json).Count -ne 2) {
    throw 'Original preview could not read its own catalog.'
}
'{' | Set-Content -LiteralPath $catalog -Encoding utf8

$cliArgs = @{
    FilePath = Join-Path $copy 'FrontierHub-CLI.exe'
    ArgumentList = '--headless'
    PassThru = $true
    RedirectStandardOutput = Join-Path $work 'cli.out'
    RedirectStandardError = Join-Path $work 'cli.err'
}
$cli = Start-Process @cliArgs
try {
    if (-not $cli.WaitForExit(10000) -or $cli.ExitCode -ne 2 -or
        (Get-Item -LiteralPath $cliArgs.RedirectStandardError).Length -eq 0) {
        throw 'Damaged catalog must retain CLI exit 2 and stderr diagnostics.'
    }
} finally {
    if (-not $cli.HasExited) { $cli.Kill() }
}

$gui = Start-Process -FilePath (Join-Path $copy 'FrontierHub.exe') -PassThru
try {
    $until = [DateTime]::UtcNow.AddSeconds(15)
    do {
        $gui.Refresh()
        if ($gui.HasExited) { throw 'GUI exited without showing a recovery prompt.' }
        if ($gui.MainWindowTitle -ceq '无法打开 MIRA') { break }
        Start-Sleep -Milliseconds 150
    } while ([DateTime]::UtcNow -lt $until)
    if ($gui.MainWindowTitle -cne '无法打开 MIRA') { throw 'No actual Windows error dialog found.' }
    $body = [MiraDialogText]::Read($gui.MainWindowHandle)
    if ($body -cne '无法读取 MIRA 预览所需的应用目录。请从原来的可信渠道重新获取安装包，再安装 MIRA。') {
        throw 'Recovery prompt did not match the short fixed message.'
    }
    if (-not $gui.CloseMainWindow() -or -not $gui.WaitForExit(10000) -or $gui.ExitCode -ne 2) {
        throw 'Dismissing the recovery dialog must retain a nonzero exit of 2.'
    }
    'MIRA_STARTUP_RECOVERY gui_dialog=visible fixed_zh_message=exact exit=2 cli_exit=2 healthy_catalog=read'
} finally {
    if (-not $gui.HasExited) { $gui.Kill() }
}
