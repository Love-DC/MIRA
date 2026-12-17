# Standalone MIRA Assembly Composer (experiment)

This is a portable authoring tool for the shipped Assembly Field catalogue, not
an installer or a new MIRA Launcher. The recipient does not need Python.
Unpack the whole `MIRA-Composer` directory and open `MIRA-Composer.exe`. Use
**另存为新组合…** to save JSON outside the package. The composer does not run a demo
or resolve any external game executable. The exported Assembly Field sample is
distributed separately; this package does not pair it yet.

## Build and verify

From the checkout root on a native Windows x64 runner, using CPython 3.12 x64
with Tcl/Tk:

```powershell
python -m pip install pyinstaller==6.12.0
python -m PyInstaller --noconfirm --clean experiments/assembly/tools/composer.spec

$exe = (Resolve-Path 'dist/MIRA-Composer/MIRA-Composer.exe').Path
$probe = Join-Path ([IO.Path]::GetTempPath()) "MIRA smoke & $([guid]::NewGuid()).json"
$process = Start-Process -FilePath $exe -ArgumentList @('--verify-save', ('"' + $probe + '"')) -PassThru
if (-not $process.WaitForExit(30000)) {
    Stop-Process -Id $process.Id -Force
    throw 'Frozen composer save test timed out.'
}
if ($process.ExitCode -ne 0 -or -not (Test-Path -LiteralPath $probe)) {
    throw 'Frozen composer save test failed.'
}
$choice = Get-Content -LiteralPath $probe -Raw | ConvertFrom-Json
if ($choice.schema -ne 1 -or $choice.routes -ne 'external' -or $null -ne $choice.fog) {
    throw 'Unexpected composition saved by frozen composer.'
}
Remove-Item -LiteralPath $probe
```

For a Linux cross-platform check, build on Linux with the same PyInstaller
command and invoke `dist/MIRA-Composer/MIRA-Composer --verify-save` with a new
absolute JSON path. This does not produce a Windows package. The smoke exercises
bundled resources, available providers, composition save and validation, and
parent preservation, but does not render the GUI. Do not ship only the
executable: the `_internal` directory contains required Tk and demo files.
