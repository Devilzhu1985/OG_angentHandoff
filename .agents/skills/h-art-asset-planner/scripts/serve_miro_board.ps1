# Serves the board over HTTP (useful if you prefer fetch() over embedded JSON).
# Starts Python http.server in a separate window, waits, then opens the browser.
param([int]$Port = 8765)

$boardDir = (Resolve-Path (Join-Path $PSScriptRoot "..\board")).Path
$url = "http://127.0.0.1:$Port/"

$proc = Start-Process -FilePath "py" -ArgumentList @(
    "-3", "-m", "http.server", $Port.ToString()
) -WorkingDirectory $boardDir -PassThru -WindowStyle Normal

if (-not $proc) {
    Write-Error "Failed to start Python http.server. Is py on PATH?"
    exit 1
}

Start-Sleep -Seconds 1
Start-Process $url

Write-Host "Serving $boardDir"
Write-Host "Opened $url"
Write-Host "HTTP server PID $($proc.Id) — close that console window to stop the server."
