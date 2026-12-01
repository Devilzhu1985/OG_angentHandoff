# Task List (OG2 / IMMO)

| ID | Task | Status | Perforce CL | Notes |
| :--- | :--- | :--- | :--- | :--- |
| T-001 | Portable safety guards, 9 OG skills, 114 scripts & Git handoff repo | Done (ready to push remote) | N/A | `_agent_handoff/` (`hongczhu@tencent.com`) |
| T-002 | Decide Garage delivery: 30fps engine-MB vs 120fps flow-smear render | Waiting Decision | Local graph/queue ready | Use `-ExecCmds` 3 D3D12 cvars; no parallel CUDA |
| T-003 | WaterWellBaseSkirt A–D Nanite keep variants (50/25/15/5) | Ready to Start | New CL on apply | Keep fallback/collision intact; review in `L_PebbleMesh_Review` |
| T-004 | Ground2 Asphalt 3 MIs write-back (`M_Variation_Simple`) | Waiting Approval | New CL on apply | Must run from `L_Login` with MI editors closed |
| T-005 | Decide fate of `MI_GroundPebble_A_ConcreteBC_POM` / `_v2` | Waiting Decision | Sandbox | May be unneeded after `SM_GroundPebble_A` keep 15% |
| T-006 | Optional cleanup: audit CL 253238 over-decimated meshes, fix `CableGizmo_02` compile errors, clean `_wb_probe_tmp` | Backlog | — | Low priority |
