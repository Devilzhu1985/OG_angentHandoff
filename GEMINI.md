# OG2 / IMMO_Client Portable Workspace Safety & Workflow Rules

These rules apply to all work in this workspace (UE 5.8.3 custom branch `IMMO_Client`, Perforce, Blender, and imported OG skills).

## 0. Machine-Specific Context (Auto-Detected)

- Before running Perforce, UE headless, Python tool, or Blender commands in a new session, read `.agents/state/machine.local.json` (gitignored, machine-local).
- If `.agents/state/machine.local.json` does not exist yet on this computer, run:
  `python .agents/scripts/detect_machine.py`
- **CRITICAL**: Always trust `.agents/state/machine.local.json`, `p4 info`, and `IMMO_Client/Saved/Config/WindowsEditor/SourceControlSettings.ini` over any hardcoded P4 server/client paths inside older skill docs (`og-material-swap/references/safety.md`, `og-texture-pipeline/references/ue-remote-ops.md`).
- Always pass `-c <P4CLIENT>` explicitly to `p4` commands (default `p4 info` client on PC2 is invalid).

## 1. Perforce Safety Guards (MANDATORY)

- **NEVER Submit Without Explicit User Approval**:
  - Never run `p4 submit` under any circumstance without explicit user confirmation in the conversation.
  - `p4 submit` is hard-blocked by the workspace `PreToolUse` hook (`.agents/hooks.json`).
- **Every Tracked Change Must Be in a Named Pending Changelist**:
  - Never leave edited/added/deleted depot changes sitting in the `default` changelist.
  - Before editing any existing P4-tracked file under `<P4ROOT>`, create/reuse a numbered pending CL and check out directly into it (`p4 -c <P4CLIENT> edit -c <CL> "<path>"`, or via `unreal.SourceControl.check_out_file` in Editor then assign to `<CL>`).
  - **Sandbox vs. Depot New Files**:
    - For production/task files the user wants tracked: add them directly to `<CL>` (`p4 -c <P4CLIENT> add -c <CL> "<path>"`).
    - For experimental sandbox files under `/Game/Developers/hongczhu/...`: UE Editor auto-adds newly saved assets to `default` even when `bSCCAutoAddNewFiles` is off. Confirm whether Hong wants them in `<CL>` or kept local untracked (`p4 revert -k <exact-disk-path>`).
    - **NEVER run `p4 revert -k` on a whole folder** — ONLY on specific individual file paths.
  - Never upload/submit edits to other developers' folders (`dannijia`, `yydswang`).
- **End-of-Task Verification**:
  - Verify with `p4 -c <P4CLIENT> opened` and cross-check `.agents/state/modified_files.jsonl`.
  - Always report the **Changelist number**, its description, and the exact list of files edited/added/checked out.

## 2. UE5 Editor & Crash Iron Rules (C1–C8 + D3D12)

Read `.agents/skills/og-texture-pipeline/references/ue-crash-log.md` before writing new in-editor Python modules.

1. **Never operate in main map `L_HK_Map`**: Do modifications on sandbox copies under `/Game/Developers/hongczhu/<Job>/`.
2. **Single review map**: Use `/Game/Developers/hongczhu/Ground2/L_PebbleMesh_Review` — do not create new review maps per task. Review lighting is strictly 1 movable DirectionalLight (atmosphere sun) + SkyAtmosphere + ExponentialHeightFog + 1 movable real-time SkyLight + 1 unbound PPV.
3. **Write-back originals ONLY in empty map `/Game/OG2/IMMOArts/Maps/Login/L_Login`**: Close all related asset editors first (`close_all_editors_for_asset`) to avoid C6 (`UniformExpressionCache` assert). Never clean the review map and write back in the same session.
4. **Never switch World Partition maps via script** (`new_level` / `load_level` crashes WP). Let Hong open maps; `open_sandbox_map.py` is only allowed from `L_Login` or `/Game/Developers/hongczhu/`.
5. **Batch heavy texture/MI operations**: <= 8 MIs or texture exports per call, with `collect_garbage()` between batches; never do 4K texture work on WP maps (C5: D3D12 descriptor heap). Keep single bridge calls under ~10 minutes.
6. **Crash guards**:
   - Filter by asset registry class before exporting (`Texture2D` only; C3/C4).
   - Never use `SCS_BASE_COLOR` SceneCapture on `L_HK_Map` — use `SCS_FINAL_COLOR_LDR` only (C7).
   - Never call `duplicate_actor` on a Sequencer spawnable object template (C8).
   - Never run two UE Editors simultaneously (they collide on Python remote execution multicast `239.0.0.1:6766`).
   - Never blindly retry after a crash — run `.agents/skills/og-texture-pipeline/scripts/check_last_crash.py`, inspect `Saved/Crashes/*/CrashContext.runtime-xml`, and log our-script crashes to `ue-crash-log.md`.
7. **MRQ / D3D12 Rendering**:
   - **Just-in-time MRQ plugin toggle**: Do NOT leave `MovieRenderPipeline` enabled in `IMMO_Client.uproject` during normal work, `setup_box.ps1`, or `resume`. Enable it right before launching a render (`python .agents/scripts/enable_mrq.py`) and restore the original `.uproject` right after (`python .agents/scripts/enable_mrq.py --restore`).
   - Never run CUDA workloads in parallel with MRQ rendering (VRAM OOM / RayTracingPageFault).
   - Never use `MoviePipelineNewProcessExecutor` (`MissionGraphEditor` is `UncookedOnly` and asserts `GEditor` in `-game`).
   - Launch Editor with `-ExecCmds="d3d12.AllowDiscardResources 0,d3d12.BatchResourceBarriers 0,d3d12.DisableDiscardOfDepthResources 1"` before MRQ renders (PIE startup assert can fire before graph/job cvars apply).
   - If headless editor fails with DDC fatal (`Failed to create cache graph 'Default'`), verify `Engine/Config/BaseEngine.ini` exists (engine sync may be mid-flight).
8. **Headless Python & Git Bash**:
   - Use `-SCCProvider=None -nullrhi` for pure asset operations (`UnrealEditor-Cmd.exe`).
   - In Git Bash, always set `MSYS_NO_PATHCONV=1` before passing `/Game/...` paths.
   - Use `toolbuild` Python 3.12 (see `machine.local.json`) for scripts needing `numpy`/`Pillow`/`tkinter` (e.g., `mro_packer.py`).

## 3. Project Art & Material Conventions

- **NEVER Alter Master Materials or Material Templates (MANDATORY)**: Never edit or save any master material (`M_*`), material template (`MT_*`), or shared material function (`MF_*`). Only create/edit Material Instances (`MI_*`) and textures.
- **Approved Material Root**: `/Game/OG2/IMMOArts/Materials/` (props template: `03_MaterialTemplates/GenericShaders/MT_Props_MS`; scanned Nanite props: `M_Variation_Simple`).
- **Textures**: Store under `.../Texture/` (or `<Category>/Textures/` under `Environments/Decal/`), max resolution 4096 (4K), `_MRO` passes project validator (`_SRO` does not). R = studio-band metal+spec, G = roughness, B = AO.
- **Dry-run first**: Always preview/dry-run and get Hong's confirmation before `--apply` or write-back.

## 4. Version Control, IP & File Safety Boundaries

- **Game Client (`IMMO_Client/`)**: Perforce ONLY — never run `git` commands inside `<P4ROOT>`.
- **Engine (`Engine/`)**: Do NOT modify engine files without explicit user permission. Note: local `Engine/Source` has headers only (no `.cpp`).
- **Handoff Git Repo (`_agent_handoff/`)**: Portable AI rules, hooks, skills, pre-written workflow scripts (`workspace-scripts/`), and handoff docs (`handoff/`). Never commit `.uasset`/`.umap`, `_libs/` binaries, credentials, or `.agents/state/`.
- **No Force-Deletes**: Never run `rm -rf`, `Remove-Item -Force`, `del /f`, or `rmdir /s`. Use `p4 delete -c <CL>` for tracked files or `AgentHub/scripts/safe_del.py` (Recycle Bin) for untracked files.
- **Language**: Write code, comments, logs, and Perforce changelist descriptions in English.

## 5. Blender Asset Creation -> UE5 Pipeline

- Check `.agents/state/machine.local.json` for installed Blender executables (default to newest installed version unless user specifies otherwise).
- Run headless scripts via `blender --background --python <script.py>` for procedural mesh/UV/LOD/collision/decal-card generation and UE5-ready `.fbx`/`.glb` export.
- Keep scratch `.blend` files outside `<P4ROOT>` unless requested in depot; track imported/exported depot assets properly in `<CL>`.

## 6. Installed Skills & Pre-Written Scripts

All skills live in `.agents/skills/` (use their pre-written CLIs/scripts instead of rewriting inline code):
- `og-lighting-bp` — Build and verify parameterized `ParaExposed` UE5 lighting Blueprints from pasted/placed mesh actors or existing lamp BPs (`scripts/ue/probe_lamp.py`, `build_para_lamp_bp.py`, `verify_para_lamp_bp.py`).
- `og-material-swap` — Audit/convert/review/write-back legacy MIs onto approved master materials (`scripts/swap.py`).
- `og-texture-pipeline` — Texture survey, MRO packing, SRO repair, UE remote bridge (`ue_run.py`, `check_last_crash.py`, `ue-crash-log.md`).
- `og-mesh-importer` — Mesh Importer v1.0.6 CLI (`scripts/mesh_import_cli.py scan / import / --apply`).
- `og-mesh-decal` — Deferred decal -> 4K atlased mesh decal + POM pipeline (`scripts/md.py`, Blender card builder).
- `og2-unreal-asset-import` — Unknown OBJ/MTL package ingest pipeline.
- `hunyuan3d-props-pipeline` — Hunyuan 3D v3.1 prop batch generation, scaling & viewer gallery.
- `h-art-asset-planner` — Gated game art asset planning board + bilingual HTML/xlsx export.
- `static-html-bundle` — Self-contained offline single-file HTML bundler.
- `grill-me` — Relentless design/plan stress-test interview.
- `park` / `resume` — Multi-machine Perforce shelve + Git handoff workflows.
- Pre-written session scripts (120fps MRG rebuild/verify, headless runner, headless offscreen CineCamera 360 cubemap capture in `workspace-scripts/cubemap/`, ground2/rubble/skirt/render helpers): `_agent_handoff/workspace-scripts/`.
