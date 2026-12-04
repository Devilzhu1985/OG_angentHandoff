<#
.SYNOPSIS
    Bootstrap the portable AI safety guards and handoff workspace on a new Windows machine.

.DESCRIPTION
    Run this inside `<workspace>\_agent_handoff` after cloning your private GitHub handoff repo.
    1. Optionally configures the repo-local Git identity (personal Gmail) without touching global Git config.
    2. Links `<workspace>\GEMINI.md` (hardlink) and `<workspace>\.agents` (directory junction)
       to `_agent_handoff` so Antigravity discovers them without placing a `.git` folder above the P4 depot.
       Falls back cleanly to copying if filesystem link creation is restricted.
    3. Auto-detects local Perforce client/root, UE5 project, and Blender installations into
       gitignored `.agents\state\machine.local.json`.
#>
[CmdletBinding()]
param(
    [string]$GitUserName = "",
    [string]$GitUserEmail = ""
)

$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$WorkspaceRoot = Split-Path -Parent $RepoRoot

Write-Host "Repo root:      $RepoRoot"
Write-Host "Workspace root: $WorkspaceRoot"

# 1. Configure repo-local Git identity if provided; otherwise verify effective Git author
if ($GitUserName) {
    git -C $RepoRoot config --local user.name $GitUserName
}
if ($GitUserEmail) {
    git -C $RepoRoot config --local user.email $GitUserEmail
}

$localEmail = git -C $RepoRoot config --local --get user.email 2>$null
$localName = git -C $RepoRoot config --local --get user.name 2>$null
if (-not $localEmail) {
    git -C $RepoRoot config --local user.email "devilzhu1985@gmail.com"
    if (-not $localName) {
        git -C $RepoRoot config --local user.name "hongczhu"
    }
    $localEmail = "devilzhu1985@gmail.com"
    $localName = git -C $RepoRoot config --local --get user.name 2>$null
}
Write-Host "Repo-local Git author: $localName <$localEmail>"

function Try-CmdLink([string]$Flag, [string]$LinkPath, [string]$TargetPath) {
    $prev = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $p = Start-Process -FilePath "cmd.exe" -ArgumentList "/c mklink $Flag `"$LinkPath`" `"$TargetPath`" >nul 2>&1" -NoNewWindow -Wait -PassThru
        return ($p.ExitCode -eq 0 -and (Test-Path $LinkPath))
    } catch {
        return $false
    } finally {
        $ErrorActionPreference = $prev
    }
}

# 2. Link (or copy fallback) <WorkspaceRoot>\GEMINI.md -> <RepoRoot>\GEMINI.md
$TargetGemini = Join-Path $WorkspaceRoot "GEMINI.md"
$SourceGemini = Join-Path $RepoRoot "GEMINI.md"
if (Test-Path $TargetGemini) {
    $item = Get-Item $TargetGemini -Force
    if (-not ($item.LinkType -eq "HardLink" -or $item.LinkType -eq "SymbolicLink")) {
        Copy-Item -Path $SourceGemini -Destination $TargetGemini -Force
        Write-Host "Updated $TargetGemini (copy mode)"
    } else {
        Write-Host "Existing link $TargetGemini preserved"
    }
} else {
    if (Try-CmdLink "/H" $TargetGemini $SourceGemini) {
        Write-Host "Hardlinked $TargetGemini -> $SourceGemini"
    } else {
        Copy-Item -Path $SourceGemini -Destination $TargetGemini -Force
        Write-Host "Copied $SourceGemini -> $TargetGemini (link restricted; using copy mode)"
    }
}

# 3. Link (or copy fallback) <WorkspaceRoot>\.agents -> <RepoRoot>\.agents
$TargetAgents = Join-Path $WorkspaceRoot ".agents"
$SourceAgents = Join-Path $RepoRoot ".agents"
$linkedAgents = $false
if (Test-Path $TargetAgents) {
    $item = Get-Item $TargetAgents -Force
    if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
        $linkedAgents = $true
        Write-Host "Existing junction $TargetAgents preserved"
    }
}
if (-not $linkedAgents) {
    if (-not (Test-Path $TargetAgents) -and (Try-CmdLink "/J" $TargetAgents $SourceAgents)) {
        $linkedAgents = $true
        Write-Host "Junctioned $TargetAgents -> $SourceAgents"
    }
    if (-not $linkedAgents) {
        New-Item -ItemType Directory -Path $TargetAgents -Force | Out-Null
        New-Item -ItemType Directory -Path (Join-Path $TargetAgents "scripts") -Force | Out-Null
        New-Item -ItemType Directory -Path (Join-Path $TargetAgents "skills") -Force | Out-Null
        Copy-Item -Path (Join-Path $SourceAgents "hooks.json") -Destination (Join-Path $TargetAgents "hooks.json") -Force
        Copy-Item -Path (Join-Path $SourceAgents "scripts\*") -Destination (Join-Path $TargetAgents "scripts") -Recurse -Force
        Copy-Item -Path (Join-Path $SourceAgents "skills\*") -Destination (Join-Path $TargetAgents "skills") -Recurse -Force
        Write-Host "Synced $SourceAgents -> $TargetAgents (copy mode)"
    }
}

# 4. Run machine auto-detection (writes gitignored .agents\state\machine.local.json)
python (Join-Path $TargetAgents "scripts\detect_machine.py")
if (-not $linkedAgents) {
    # Also keep repo's gitignored state copy refreshed
    python (Join-Path $RepoRoot ".agents\scripts\detect_machine.py") | Out-Null
}

# 5. Note: Do NOT pre-enable MovieRenderPipeline in IMMO_Client.uproject here.
#    Run `python .agents\scripts\enable_mrq.py` just-in-time right before launching a render,
#    and `python .agents\scripts\enable_mrq.py --restore` afterward.

Write-Host "`nBootstrap complete! Antigravity will now automatically load GEMINI.md, hooks, and park/resume skills."
