$ErrorActionPreference = 'Stop'
$project = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$repo = (Resolve-Path (Join-Path $project '../..')).Path
$tag = '4.7.2-stable'
$uri = "https://github.com/godotengine/godot/releases/download/$tag"
$scratch = Join-Path ([IO.Path]::GetTempPath()) ("mira-paired-godot-" + [guid]::NewGuid())
$archive = @(
    @{Name = "Godot_v${tag}_win64.exe.zip"; Hash = '731980f9608d61333e5baf54a2ef17210acc7a538446c0cb9969f002aca1e953'},
    @{Name = "Godot_v${tag}_export_templates.tpz"; Hash = 'f298490b8d44d934be425a5a65a51bf15f422428b229a06a6e11d9ffea248011'}
)
$null = New-Item -ItemType Directory $scratch
$oldAppData = $env:APPDATA
$exportFailed = $false
try {
    foreach ($entry in $archive) {
        $target = Join-Path $scratch $entry.Name
        curl.exe --fail --location --silent --show-error "$uri/$($entry.Name)" --output $target
        if ($LASTEXITCODE -ne 0 -or (Get-FileHash -LiteralPath $target -Algorithm SHA256).Hash -ine $entry.Hash) {
            throw "Godot input verification failed: $($entry.Name)"
        }
    }
    $editor = Join-Path $scratch 'editor'
    Expand-Archive -LiteralPath (Join-Path $scratch $archive[0].Name) -DestinationPath $editor
    $env:APPDATA = Join-Path $scratch 'appdata'
    $templates = Join-Path $env:APPDATA 'Godot/export_templates/4.7.2.stable'
    $null = New-Item -ItemType Directory -Force $templates
    $tpz = [IO.Compression.ZipFile]::OpenRead((Join-Path $scratch $archive[1].Name))
    try {
        foreach ($name in @('version.txt', 'windows_release_x86_64.exe')) {
            $entry = $tpz.GetEntry("templates/$name")
            if ($null -eq $entry) { throw "Missing export template: $name" }
            [IO.Compression.ZipFileExtensions]::ExtractToFile($entry, (Join-Path $templates $name), $true)
        }
    } finally {
        $tpz.Dispose()
    }
    $output = Join-Path $repo 'build/assembly-pair'
    $null = New-Item -ItemType Directory -Force $output
    $exe = Join-Path $output 'MIRA-Assembly.exe'
    if (Test-Path -LiteralPath $exe) { Remove-Item -LiteralPath $exe }
    & (Join-Path $editor "Godot_v${tag}_win64_console.exe") '--headless' '--path' $project '--export-release' 'Windows x86_64' $exe
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $exe -PathType Leaf)) {
        throw 'Paired Assembly Field export failed.'
    }
} catch {
    $exportFailed = $true
    throw
} finally {
    $env:APPDATA = $oldAppData
    try {
        # The Windows console wrapper has returned, but the exact editor image
        # can still be held briefly. Wait only for its sharing/lock violation.
        $image = Join-Path $scratch "editor/Godot_v${tag}_win64.exe"
        if (Test-Path -LiteralPath $image -PathType Leaf) {
            for ($attempt = 0; ; $attempt++) {
                try {
                    [IO.File]::Delete($image)
                    break
                } catch {
                    $reason = $_.Exception
                    if ($reason -isnot [IO.IOException]) { $reason = $reason.InnerException }
                    $sharingViolation = $reason -is [IO.IOException] -and (($reason.HResult -band 0xffff) -in 32, 33)
                    if (-not $sharingViolation -or $attempt -ge 6) { throw }
                    if ($attempt -eq 0) { Write-Output 'MIRA_PAIRED_EDITOR_CLEANUP sharing_retry=true' }
                    Start-Sleep -Milliseconds 250
                }
            }
        }
        Remove-Item -LiteralPath $scratch -Recurse -Force
    } catch {
        if (-not $exportFailed) { throw }
        Write-Warning "Scratch cleanup also failed; preserving the original paired export error."
    }
}
