---
name: resume
description: Hydrate work-in-progress on a new or returning machine: pull handoff Git repo, detect local P4/UE5/Blender environment, unshelve the active Perforce CL, and summarize next steps from HANDOFF.md.
---

# Resume Work on This Machine

Run this procedure when arriving at a different computer or starting a new session from a previous handoff.

## Steps

1. **Pull Latest Handoff & Guardrails**:
   - Run `git -C _agent_handoff pull --ff-only`.
   - If `.agents/state/machine.local.json` is missing (or this is a new box), run `.\_agent_handoff\setup_box.ps1` (or `python .agents/scripts/detect_machine.py`).
   - Do **not** pre-enable `MovieRenderPipeline` in `IMMO_Client.uproject` on resume; run `python .agents/scripts/enable_mrq.py` just-in-time right before launching a render and `python .agents/scripts/enable_mrq.py --restore` afterward.

2. **Read Local Machine Config & Handoff Notes**:
   - Read `.agents/state/machine.local.json` to get this machine's `<P4CLIENT>`, `<P4ROOT>`, and Blender path.
   - Read `_agent_handoff/handoff/HANDOFF.md` and `_agent_handoff/handoff/TASKLIST.md`.

3. **Unshelve Perforce WIP (When a Shelved CL Is Listed)**:
   - Confirm with the user whether to unshelve CL `<SHELVED_CL>` into a new numbered pending changelist on this box's `<P4CLIENT>`:
     1. Create a new pending changelist (`p4 -c <P4CLIENT> change -i`) -> `<NEW_CL>`.
     2. Run `p4 -c <P4CLIENT> unshelve -s <SHELVED_CL> -c <NEW_CL>`.
     3. Verify with `p4 -c <P4CLIENT> opened -c <NEW_CL>`.

4. **Report Ready State**:
   - Summarize: detected `<P4CLIENT>`, Blender version, active `<NEW_CL>`, what was completed on the previous box, and the exact next step from `HANDOFF.md`.
