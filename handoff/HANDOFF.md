# Active Session Handoff

- **Last Updated**: (pending first task)
- **Active Perforce CL**: None
- **Shelved**: No

## Current Status
- Portable safety guardrails and handoff workflow initialized.

## Next Steps
1. Start first task and create a dedicated numbered Perforce changelist.

## Notes / Decisions
- `p4 submit` is hard-blocked by `.agents/hooks.json`; never submit without explicit approval.
- All code and UE5 assets move across machines via `p4 shelve` / `p4 unshelve` (never pushed to GitHub).
