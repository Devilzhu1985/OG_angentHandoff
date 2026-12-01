---
name: park
description: Save local work-in-progress safely before switching computers: verify Perforce changelist, shelve WIP without submitting, update HANDOFF.md/TASKLIST.md, and push handoff notes to the handoff Git remote.
---

# Park & Shelve (End-of-Session Handoff)

Run this procedure whenever the user is finishing a session or switching to another machine.

## Safety Rules (NON-NEGOTIABLE)
- **NEVER run `p4 submit`.** Only `p4 shelve`.
- **NEVER commit `.uasset`/`.umap` binaries, game source files, credentials, or `.agents/state/`** into `_agent_handoff/`.

## Steps

1. **Load Machine Config**:
   - Read `.agents/state/machine.local.json` (run `python .agents/scripts/detect_machine.py` if missing) to get `<P4CLIENT>` and `<P4ROOT>`.

2. **Reconcile All Local Project Changes Into `<CL>`**:
   - Inspect `.agents/state/modified_files.jsonl` and run:
     - `p4 -c <P4CLIENT> opened`
     - `p4 -c <P4CLIENT> status` (preview only)
   - Move any files sitting in `default` into the task changelist (`p4 -c <P4CLIENT> reopen -c <CL> ...`) and add any new untracked task files (`p4 -c <P4CLIENT> add -c <CL> ...`).

3. **Shelve the Pending Changelist (NEVER Submit)**:
   - Run `p4 -c <P4CLIENT> shelve -f -c <CL>`.
   - Verify the shelf contents with `p4 -c <P4CLIENT> describe -S <CL>`.
   - Ask the user whether any exclusive-locked binary assets (`.uasset` / `.umap`) should be reverted locally on this box *after* shelf verification so the next machine can unshelve and edit them without lock conflicts. (Do NOT run `p4 revert` without explicit user confirmation.)

4. **Update Handoff Docs (`_agent_handoff/handoff/`)**:
   - Update `HANDOFF.md` with:
     - Date/time and source machine label
     - Active shelved Perforce **CL number(s)** and description
     - What is completed vs. in progress
     - Key decisions and blockers
     - Exact next step to resume on the next machine
     - Any external Blender files synced separately
   - Update `TASKLIST.md` with current task statuses.

5. **Push Handoff Repo to Git Remote**:
   - Inspect `git -C _agent_handoff status` and `git -C _agent_handoff diff` to confirm no binaries, game source code, or local machine state files are staged.
   - Commit and push:
     - `git -C _agent_handoff add handoff/ GEMINI.md setup_box.ps1 .gitignore README.md .agents/`
     - `git -C _agent_handoff commit -m "handoff: update status for CL <CL>"`
     - `git -C _agent_handoff push`

6. **Print Resume Summary**:
   - Report the shelved CL number, shelf verification status, and Git commit hash pushed.
