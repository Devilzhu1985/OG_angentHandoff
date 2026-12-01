# After editing board/data/default_project.json or board/board-app.js, run this to refresh index.html
# (embedded JSON + inlined app script so file:// works without a local server).
$embed = Join-Path $PSScriptRoot "embed_default_json.py"
$inline = Join-Path $PSScriptRoot "inline_board_app.py"
py -3 $embed
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
py -3 $inline
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host "Done. board/index.html updated (JSON embed + inlined board-app.js)."
