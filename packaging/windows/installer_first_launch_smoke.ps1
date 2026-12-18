param([Parameter(Mandatory = $true)][string]$Setup)

$ErrorActionPreference = 'Stop'
if ($env:GITHUB_ACTIONS -ne 'true' -or -not $env:RUNNER_TEMP) {
    throw 'This integration test installs a preview only on an isolated Actions runner.'
}
$setupPath = (Resolve-Path -LiteralPath $Setup).Path
$appKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\MIRA Preview_is1'
if (Test-Path -LiteralPath $appKey) { throw 'Refusing to change a preexisting MIRA Preview installation.' }

Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
using System.Text;
public static class MiraSetupControls {
    private delegate bool EnumProc(IntPtr window, IntPtr data);
    [StructLayout(LayoutKind.Sequential)] private struct Rect { public int L, T, R, B; }
    [DllImport("user32.dll")] private static extern bool EnumChildWindows(IntPtr parent, EnumProc cb, IntPtr data);
    [DllImport("user32.dll")] private static extern bool IsWindowVisible(IntPtr window);
    [DllImport("user32.dll")] private static extern bool IsWindowEnabled(IntPtr window);
    [DllImport("user32.dll")] private static extern bool GetWindowRect(IntPtr window, out Rect rect);
    [DllImport("user32.dll")] private static extern bool SetCursorPos(int x, int y);
    [DllImport("user32.dll")] private static extern void mouse_event(uint flags, uint x, uint y, uint data, IntPtr extra);
    [DllImport("user32.dll", EntryPoint="GetClassNameW", CharSet=CharSet.Unicode)]
    private static extern int GetClassName(IntPtr window, StringBuilder text, int max);
    [DllImport("user32.dll", EntryPoint="SendMessageTimeoutW", CharSet=CharSet.Unicode)]
    private static extern IntPtr TextMessage(IntPtr window, uint msg, IntPtr wParam, StringBuilder text,
        uint mode, uint milliseconds, out IntPtr result);
    [DllImport("user32.dll", EntryPoint="SendMessageTimeoutW")]
    private static extern IntPtr NumberMessage(IntPtr window, uint msg, IntPtr wParam, IntPtr lParam,
        uint mode, uint milliseconds, out IntPtr result);
    public static IntPtr Button(IntPtr parent, string caption) {
        IntPtr found = IntPtr.Zero;
        EnumChildWindows(parent, delegate(IntPtr child, IntPtr unused) {
            if (!IsWindowVisible(child) || !IsWindowEnabled(child)) return true;
            StringBuilder cls = new StringBuilder(64);
            GetClassName(child, cls, cls.Capacity);
            if (!cls.ToString().EndsWith("Button", StringComparison.OrdinalIgnoreCase)) return true;
            StringBuilder text = new StringBuilder(128);
            IntPtr ignored;
            TextMessage(child, 0x000D, (IntPtr)text.Capacity, text, 2, 400, out ignored);
            if (text.ToString().Replace("&", "").Replace(">", "").Trim() != caption) return true;
            found = child;
            return false;
        }, IntPtr.Zero);
        return found;
    }
    public static IntPtr SingleRunChoice(IntPtr parent) {
        IntPtr found = IntPtr.Zero;
        EnumChildWindows(parent, delegate(IntPtr child, IntPtr unused) {
            if (!IsWindowVisible(child)) return true;
            StringBuilder cls = new StringBuilder(64);
            GetClassName(child, cls, cls.Capacity);
            if (!cls.ToString().EndsWith("CheckListBox", StringComparison.OrdinalIgnoreCase)) return true;
            IntPtr count;
            if (NumberMessage(child, 0x018B, IntPtr.Zero, IntPtr.Zero, 2, 400, out count) == IntPtr.Zero ||
                count.ToInt64() != 1) return true;
            found = child;
            return false;
        }, IntPtr.Zero);
        return found;
    }
    public static void Click(IntPtr control, bool firstCheckBox) {
        Rect box;
        if (control == IntPtr.Zero || !GetWindowRect(control, out box)) throw new InvalidOperationException();
        int x = (box.L + box.R) / 2, y = (box.T + box.B) / 2;
        if (firstCheckBox) {
            IntPtr height;
            NumberMessage(control, 0x01A1, IntPtr.Zero, IntPtr.Zero, 2, 400, out height);
            int first = height.ToInt32() > 0 ? height.ToInt32() : 22;
            x = box.L + 9;
            y = box.T + 2 + first / 2;
        }
        if (!SetCursorPos(x, y)) throw new InvalidOperationException();
        mouse_event(2, 0, 0, 0, IntPtr.Zero);
        mouse_event(4, 0, 0, 0, IntPtr.Zero);
    }
}
'@

function Get-SetupProcesses($ids) {
    foreach ($id in @($ids)) {
        foreach ($child in Get-CimInstance -ClassName Win32_Process -Filter "ParentProcessId = $id") {
            [void]$ids.Add([int]$child.ProcessId)
        }
    }
    Get-Process -Id @($ids) -ErrorAction SilentlyContinue
}
function Wait-Wizard($ids) {
    $until = [DateTime]::UtcNow.AddSeconds(12)
    do {
        $match = Get-SetupProcesses $ids | Where-Object {
            $_.MainWindowHandle -ne 0 -and $_.MainWindowTitle -match '^Setup\s*-\s*MIRA Preview'
        } | Select-Object -First 1
        if ($match) { return $match }
        Start-Sleep -Milliseconds 130
    } while ([DateTime]::UtcNow -lt $until)
    throw 'The native MIRA setup wizard did not appear.'
}
function Get-InstalledLauncher([string]$Executable) {
    Get-Process -Name FrontierHub -ErrorAction SilentlyContinue | Where-Object {
        $_.Path -ieq $Executable
    } | Select-Object -First 1
}

$shell = New-Object -ComObject WScript.Shell
foreach ($mode in @('default', 'opt-in', 'silent')) {
    $install = Join-Path $env:RUNNER_TEMP ('mira-install-finish-' + [guid]::NewGuid().ToString('N'))
    $launcher = Join-Path $install 'FrontierHub.exe'
    $group = 'MIRA Finish Test ' + [guid]::NewGuid().ToString('N')
    $setupArgs = @('/SP-', '/LANG=english', '/NORESTART', ('/DIR="' + $install + '"'), ('/GROUP="' + $group + '"'))
    if ($mode -eq 'silent') { $setupArgs += @('/VERYSILENT', '/SUPPRESSMSGBOXES') }
    $stub = Start-Process -FilePath $setupPath -ArgumentList $setupArgs -PassThru
    $owned = [Collections.Generic.HashSet[int]]::new()
    [void]$owned.Add($stub.Id)
    try {
        if ($mode -ne 'silent') {
            $wizard = Wait-Wizard $owned
            $until = [DateTime]::UtcNow.AddSeconds(30)
            $finished = $false
            do {
                $wizard.Refresh()
                if ($wizard.HasExited) { throw 'The wizard exited before the Finish page.' }
                $hwnd = $wizard.MainWindowHandle
                $finish = [MiraSetupControls]::Button($hwnd, 'Finish')
                if ($finish -ne [IntPtr]::Zero) {
                    $choice = [MiraSetupControls]::SingleRunChoice($hwnd)
                    if ($choice -eq [IntPtr]::Zero) { throw 'The optional native first-launch checkbox was not found.' }
                    if (Get-InstalledLauncher $launcher) { throw 'The installed app started before Finish.' }
                    if (-not $shell.AppActivate($wizard.Id)) { throw 'Could not focus the actual Finish page.' }
                    if ($mode -eq 'opt-in') {
                        [MiraSetupControls]::Click($choice, $true)
                        Start-Sleep -Milliseconds 180
                    }
                    [MiraSetupControls]::Click($finish, $false)
                    $finished = $true
                    break
                }
                foreach ($label in @('Next', 'Install')) {
                    $button = [MiraSetupControls]::Button($hwnd, $label)
                    if ($button -ne [IntPtr]::Zero) {
                        if (-not $shell.AppActivate($wizard.Id)) { throw 'Could not focus the actual setup wizard.' }
                        [MiraSetupControls]::Click($button, $false)
                        break
                    }
                }
                Start-Sleep -Milliseconds 250
            } while ([DateTime]::UtcNow -lt $until)
            if (-not $finished) { throw 'Could not complete the normal native setup wizard.' }
        }
        if (-not $stub.WaitForExit(12000) -or $stub.ExitCode -ne 0) { throw "Setup did not complete in mode $mode." }
        if (-not (Test-Path -LiteralPath $launcher -PathType Leaf)) { throw 'The actual installed GUI is absent.' }
        $until = [DateTime]::UtcNow.AddSeconds($(if ($mode -eq 'opt-in') { 12 } else { 3 }))
        do {
            $gui = Get-InstalledLauncher $launcher
            if ($mode -eq 'opt-in' -and $gui -and $gui.MainWindowTitle -ceq 'MIRA · 应用库') { break }
            if ($mode -ne 'opt-in' -and $gui) { throw "Unexpected app launch during $mode setup." }
            Start-Sleep -Milliseconds 150
        } while ([DateTime]::UtcNow -lt $until)
        if ($mode -eq 'opt-in' -and (-not $gui -or $gui.MainWindowTitle -cne 'MIRA · 应用库')) {
            throw 'Opting in must open the correct installed MIRA GUI, not an installer, CLI or test app.'
        }
        "MIRA_SETUP_FINISH mode=$mode installed=true correct_gui_launched=$([bool]$gui)"
    } finally {
        $running = Get-InstalledLauncher $launcher
        if ($running) {
            [void]$running.CloseMainWindow()
            if (-not $running.WaitForExit(5000)) { $running.Kill() }
        }
        Get-SetupProcesses $owned | Stop-Process -Force -ErrorAction SilentlyContinue
        $unins = Join-Path $install 'unins000.exe'
        if (Test-Path -LiteralPath $unins -PathType Leaf) {
            $remove = Start-Process -FilePath $unins -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART' -Wait -PassThru
            if ($remove.ExitCode -ne 0) { throw 'Could not clean up the isolated test install.' }
        }
    }
    if (Test-Path -LiteralPath $appKey) { throw 'The test setup did not remove its own registry entry.' }
}
