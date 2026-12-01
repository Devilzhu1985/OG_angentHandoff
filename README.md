# Portable UE5 + Perforce + Blender AI Handoff Kit

Private Git repository (`hongczhu@tencent.com`) for carrying Antigravity workspace guardrails, skills, and task handoff notes across multiple machines.

> **Repository Boundary**: This repo contains **only** portable AI rules, safety hooks, bootstrap scripts, and handoff notes (`handoff/`). Do not commit game source code, `.uasset`/`.umap` binaries, credentials, or machine-local state here. Actual project WIP migrates across machines via **Perforce Shelving** (`p4 shelve` / `p4 unshelve`).

## First-Time Setup on a New Computer

1. Clone this private repo into your workspace root (sibling to `MMO/`, never inside `MMO/`):
   ```powershell
   cd D:\OG2
   git clone <your-repo-url> _agent_handoff
   ```
2. Run the bootstrap script (links/syncs `GEMINI.md` & `.agents/` and auto-detects local Perforce/UE5/Blender paths into gitignored `.agents/state/machine.local.json`):
   ```powershell
   .\_agent_handoff\setup_box.ps1
   ```

## Daily Multi-Box Flow

- **Before leaving Box A**: Tell Antigravity `"park my work"` (uses the `park` skill: verifies CL, runs `p4 shelve -f -c <CL>`, updates `handoff/HANDOFF.md`, pushes to Git).
- **When arriving at Box B**: Tell Antigravity `"resume from handoff"` (uses the `resume` skill: pulls this repo, unshelves `<CL>` into a fresh CL on Box B, reads `handoff/HANDOFF.md`).
