# Standalone MIRA Assembly Composer (experiment)

This is a portable authoring tool for the shipped Assembly Field catalogue, not
an installer or a new MIRA Launcher. The recipient does not need Python.
Unpack the whole `MIRA-Composer` directory and open `MIRA-Composer.exe`. The
first screen is a new composition and needs no parent JSON. Choose components,
use **保存新组合…** to save outside the package, then click **试玩已保存组合**
to open the same-build bundled player. You can also use **打开已有组合…**, select
an existing JSON and play it without making a copy. Changes to a loaded
combination must be saved as a new file before play. Click **新建组合** at any
time to start fresh without changing the current file. Opening or saving never
starts a game and does not rewrite the original. **地图** offers the default
ridge layout (`chunk_map`) and the staggered two-gate map
(`canal_crossings`). Changing the map is a new composition and therefore uses
a separate checkpoint; the old composition and its save remain available. Canal
Crossings alone shows **任务中继站**, where you can choose the existing east station
or the downstream station. An unchanged v1 choice remains v1; choosing a new
site writes a v2 file on **另存为新组合…**. The two v2 sites use separate
checkpoints from each other and from the original v1. Use the matching preview
build: older players reject v2 files rather than loading the default. Leaving
Canal Crossings and saving as a new file removes the relay and returns to v1.
A v1-only player rejects v2 relay choices.
Open v2 using the matching bundled Composer, or pass its absolute JSON path
to that build's player as `MIRA-Assembly.exe -- --composition "C:/path/to/choice.json"`.

The Windows package requires neither a Godot editor install nor terminal commands.
It will not search for or execute another game binary.

## Name the scouts and share a composition

Use **侦察员姓名…** to enter two short display names. **取消** leaves the draft
alone. Leaving both boxes empty and confirming clears the names on the next
new save. Names change only the visible labels: the recipe and its gameplay
checkpoint identity are unchanged. No font is downloaded; a player without a
usable local font will still play normally without labels.

Save the composition once, then choose **分享作品…** to create one
`.mira-assembly.zip` file. Send just that file. The recipient can select it in
**打开组合或作品包…**, see the same scene and names, and explicitly click **试玩已保存组合**.
Opening never launches the game or modifies the received package. After editing,
save as a new composition before sharing or playing again.

A composition with names still creates an adjacent
`my-composition.json.names.json` during normal saving. The share package
includes it automatically when present. No executable, save, resource file or
plugin is included. Both people need the matching local Assembly catalogue
and player. A raw JSON, optionally with its sidecar in the same directory,
also remains supported.

## Build and verify

From the checkout root on a native Windows x64 runner, using CPython 3.12 x64
with Tcl/Tk:

```powershell
./experiments/assembly/tools/export-paired-player.ps1
python -m pip install pyinstaller==6.12.0
python -m PyInstaller --noconfirm --clean experiments/assembly/tools/composer.spec

$exe = (Resolve-Path 'dist/MIRA-Composer/MIRA-Composer.exe').Path
$probe = Join-Path ([IO.Path]::GetTempPath()) "MIRA smoke & $([guid]::NewGuid()).json"
$process = Start-Process -FilePath $exe -ArgumentList @('--verify-save', ('"' + $probe + '"'), '--verify-player') -PassThru
if (-not $process.WaitForExit(30000)) {
    Stop-Process -Id $process.Id -Force
    throw 'Frozen composer save test timed out.'
}
if ($process.ExitCode -ne 0 -or -not (Test-Path -LiteralPath $probe)) {
    throw 'Frozen composer save test failed.'
}
$choice = Get-Content -LiteralPath $probe -Raw | ConvertFrom-Json
if ($choice.schema -ne 2 -or $choice.terrain -ne 'canal_crossings' -or
    $choice.relay_site -ne 'lower_relay' -or
    $choice.routes -ne 'external' -or $null -ne $choice.fog) {
    throw 'Unexpected composition saved by frozen composer.'
}
Remove-Item -LiteralPath $probe, "$probe.player.log"
```

For a Linux cross-platform check, build on Linux with the same PyInstaller
command and invoke `dist/MIRA-Composer/MIRA-Composer --verify-save` with a new
absolute JSON path. Linux has a save-only package without a paired player; it does
not produce a Windows package. The smoke exercises
bundled resources, available providers, and parentless composition save and
validation. On Windows it also starts the paired export in headless
mode and checks the player reports the saved composition. The smoke does not
render the GUI. Do not ship only the
executable: the `_internal` directory contains required Tk and demo files.
