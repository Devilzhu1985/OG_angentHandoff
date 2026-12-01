# UE5 + Perforce + Blender Portable Workspace Safety Rules

These rules apply to all work in this workspace (an Unreal Engine 5 project tracked in Perforce).

## 0. Machine-Specific Context (Auto-Detected)

- Before running Perforce or Blender commands in a new session, read `.agents/state/machine.local.json` (gitignored, machine-local).
- If `.agents/state/machine.local.json` does not exist yet on this computer, run:
  `python .agents/scripts/detect_machine.py`
- Always use the detected `p4.client` (`-c <P4CLIENT>`) and `p4.root` for all Perforce operations on the current machine.

## 1. Perforce Safety Guards (MANDATORY)

- **NEVER Submit Without Explicit User Approval**:
  - Never run `p4 submit` under any circumstance without explicit user confirmation in the conversation.
  - `p4 submit` is hard-blocked by the workspace `PreToolUse` hook (`.agents/hooks.json`).
  - Leave all completed work in a pending numbered changelist for the user to inspect and submit (or shelve when switching machines).
- **Every Change Must Be in a Numbered Changelist**:
  - Never leave modified, added, or deleted files untracked or sitting in the `default` changelist.
  - Before making changes for a task, create (or reuse, if the user specifies) a dedicated numbered pending changelist with a clear English description (`p4 -c <P4CLIENT> change -i`).
  - Before editing any existing P4-tracked file under `<P4ROOT>`, check it out directly into the task changelist:
    `p4 -c <P4CLIENT> edit -c <CL> "<path>"`
  - After creating any new file under `<P4ROOT>`, add it directly to the task changelist:
    `p4 -c <P4CLIENT> add -c <CL> "<path>"`
  - To delete a P4-tracked file, use:
    `p4 -c <P4CLIENT> delete -c <CL> "<path>"`
  - After any Unreal Editor / AI MCP operation that modifies or creates assets (`.uasset`, `.umap`, etc.), inspect `p4 -c <P4CLIENT> opened` and `p4 -c <P4CLIENT> status` (or `reconcile -n`), move any files from `default` into `<CL>` (`p4 -c <P4CLIENT> reopen -c <CL>`), and `p4 -c <P4CLIENT> add -c <CL>` any newly created project files.
- **End-of-Task Verification**:
  - Before concluding any task that modified files, verify with `p4 -c <P4CLIENT> opened -c <CL>` and cross-check `.agents/state/modified_files.jsonl`.
  - Report the **Changelist number**, its description, and the exact list of files added/edited/deleted in the final response.

## 2. Version Control, IP & File Safety Boundaries

- **Game Client (`IMMO_Client/`)**: Perforce ONLY — never run `git` commands inside the Perforce depot.
- **Engine (`Engine/`)**: Git — do NOT modify engine files without explicit user permission; never run `p4` commands here.
- **Handoff Git Repo (`_agent_handoff/`)**:
  - Used ONLY for portable AI rules/hooks/skills, bootstrap scripts, and task handoff notes (`handoff/HANDOFF.md`, `handoff/TASKLIST.md`).
  - NEVER commit `.uasset`/`.umap` binaries, game source files, credentials, or `.agents/state/` files into `_agent_handoff/` (actual code & asset WIP migrates via `p4 shelve` / `p4 unshelve`).
- **No Force-Deletes**: Never run `rm -rf`, `Remove-Item -Force`, `del /f`, or `rmdir /s`. Use `p4 delete -c <CL>` for tracked files or the project's Recycle-Bin safe-delete script for untracked files.
- **Language**: Write code, comments, logs, and Perforce changelist descriptions in English.

## 3. Blender Asset Creation -> UE5 Pipeline

- Check `.agents/state/machine.local.json` for installed Blender executables on the current machine (default to the newest installed version unless the user specifies otherwise).
- Run headless Python scripts via `blender --background --python <script.py>` to procedurally generate/edit meshes, UVs, materials, LODs, collisions, and export UE5-ready `.fbx` / `.gltf` / `.glb` (metric scale, UE-compatible axes, smoothing groups).
- Keep intermediate `.blend` and scratch generation scripts outside `<P4ROOT>` unless explicitly requested in the depot. Any exported/imported assets saved inside `<P4ROOT>` MUST be added/reopened into `<CL>`.

## 4. Multi-Machine Handoff

- Use the `park` skill before leaving a machine (verify CL -> `p4 shelve -f -c <CL>` -> update `handoff/HANDOFF.md` -> push `_agent_handoff/` to your handoff Git remote).
- Use the `resume` skill on a new machine (pull `_agent_handoff/` -> run `setup_box.ps1` if first time -> `p4 unshelve -s <CL>` -> read `handoff/HANDOFF.md`).
