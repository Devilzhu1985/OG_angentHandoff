# Task List (OG2 / IMMO)

| ID | Task | Status | Perforce CL | Notes |
| :--- | :--- | :--- | :--- | :--- |
| T-001 | Portable safety guards, 11 skills, workflow scripts & GitHub handoff repo | Done (ready to push) | N/A | `_agent_handoff/` (`devilzhu1985@gmail.com`) |
| T-002 | Garage 120fps updated lighting + 125% supersampled render + GPU smear + MP4 | Done (verified) | N/A | `Garage_Full_flowsmear_v2_30fps.mp4` (146.45 MB, 1,857 frames, decode OK) |
| T-003 | Garage 90fps alternate render + GPU smear (`SUB=3, K=42`) to patch mid-video cloth pop | Ready to Launch | N/A | Script ready: `workspace-scripts/render/launch_90_render.py`; run from `L_Login` |
| T-004 | WaterWellBaseSkirt A–D Nanite keep variants (50/25/15/5) | Ready to Start | New CL on apply | Keep fallback/collision intact; review in `L_PebbleMesh_Review` |
| T-005 | Ground2 Asphalt 3 MIs write-back (`M_Variation_Simple`) | Waiting Approval | New CL on apply | Must run from `L_Login` with MI editors closed |
| T-006 | Decide fate of `MI_GroundPebble_A_ConcreteBC_POM` / `_v2` | Waiting Decision | Sandbox | May be unneeded after `SM_GroundPebble_A` keep 15% |
| T-007 | Optional cleanup: audit CL 253238 over-decimated meshes, fix `CableGizmo_02` compile errors, clean `_wb_probe_tmp` | Backlog | — | Low priority |
