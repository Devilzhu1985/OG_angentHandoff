# Opens the Art Asset Miro-style board in the default browser (file://).
# Uses an absolute path so the OS resolves the file reliably.
$board = Join-Path $PSScriptRoot "..\board\index.html"
if (-not (Test-Path $board)) {
    Write-Error "Missing board: $board"
    exit 1
}
$full = (Resolve-Path $board).Path
Start-Process $full
Write-Host "Opened: $full"
