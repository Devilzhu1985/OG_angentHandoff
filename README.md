# Portable UE5 + Perforce + Blender AI Handoff Kit (OG2 / IMMO)

Private GitHub repository (`devilzhu1985@gmail.com`) carrying Antigravity workspace guardrails, 11 OG/handoff skills, pre-written workflow scripts, and task handoff notes across multiple machines.

> **Repository Boundary**: Contains portable AI rules, safety hooks, skills, workflow scripts (`workspace-scripts/`), and handoff docs (`handoff/`). Excludes `.uasset`/`.umap` binaries, `_libs/` compiled binaries (`cv2.pyd` / OpenCV DLLs), credentials, and machine-local state (`.agents/state/`). Actual UE5 project WIP migrates across machines via **Perforce Shelving** (`p4 shelve` / `p4 unshelve`).

## First-Time Setup on a New Computer

1. Clone this private repo into your workspace root (sibling to `MMO/`, never inside `MMO/`):
   ```powershell
   cd D:\OG2
   git clone <your-repo-url> _agent_handoff
   ```
2. Run the bootstrap script (links/syncs `GEMINI.md` & `.agents/` and auto-detects local Perforce/UE5/Blender/Python/ffmpeg paths into gitignored `.agents/state/machine.local.json`):
   ```powershell
   .\_agent_handoff\setup_box.ps1
   ```
3. *(Optional for `og-mesh-decal`)*: Install `opencv-python-headless` into your Python venv if `_libs/` was not copied separately.

## Daily Multi-Box Flow

- **Before leaving Box A**: Tell Antigravity `"park my work"` (uses the `park` skill: verifies CL, runs `p4 shelve -f -c <CL>`, updates `handoff/HANDOFF.md`, pushes to Git).
- **When arriving at Box B**: Tell Antigravity `"resume from handoff"` (uses the `resume` skill: pulls this repo, unshelves `<CL>` into a fresh CL on Box B, reads `handoff/HANDOFF.md`).
