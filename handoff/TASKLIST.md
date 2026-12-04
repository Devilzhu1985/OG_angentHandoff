# Task List (OG2 / IMMO)

| ID | Task | Status | Perforce CL | Notes |
| :--- | :--- | :--- | :--- | :--- |
| T-001 | Portable safety guards, 12 skills (incl. `og-lighting-bp`), workflow scripts & GitHub handoff repo | Done (pushed) | N/A | `OG_angentHandoff` (`Devilzhu1985/OG_angentHandoff`) |
| T-002 | Garage 120fps updated lighting + 125% supersampled render + GPU smear + MP4 | Done (verified) | N/A | `Garage_Full_flowsmear_v2_30fps.mp4` (146.45 MB, 1,857 frames, decode OK) |
| T-003 | Garage 90fps alternate render + GPU smear (`SUB=3, K=42`) to patch mid-video cloth pop | Ready to Launch | N/A | Enable MRQ just-in-time (`enable_mrq.py`), run `launch_90_render.py` from `L_Login`, then `--restore` |
| T-004 | WaterWellBaseSkirt A–D Nanite keep variants (50/25/15/5) | Ready to Start | New CL on apply | Keep fallback/collision intact; review in `L_PebbleMesh_Review` |
| T-005 | Ground2 Asphalt 3 MIs write-back (`M_Variation_Simple`) | Waiting Approval | New CL on apply | Must run from `L_Login` with MI editors closed |
| T-006 | Decide fate of `MI_GroundPebble_A_ConcreteBC_POM` / `_v2` | Waiting Decision | Sandbox | May be unneeded after `SM_GroundPebble_A` keep 15% |
| T-007 | Optional cleanup: audit CL 253238 over-decimated meshes, fix `CableGizmo_02` compile errors, clean `_wb_probe_tmp` | Backlog | — | Low priority |
| T-008 | KWC Lighting BPs (`BP_Lamp_KWC_Hanging_A_ParaExposed`, `BP_TatooWorkLight_Rigged_ParaExposed`, `BP_IndustrialWallLight_W_ParaExposed`, `BP_CeillingLight_01` uplight fix) | Done (submitted) | 274423 | All 10 assets verified & submitted by Hong; EOD level pass submitted in CL `274425` |
| T-009 | Export 3-bay MangaShop `SM_ShopWindow_Shelves_Open` at baked 100% scale FBX | Done (local export) | N/A | `D:\WorkFiles\OG\Exports\SM_ShopWindow_Shelves_Open_3Bay_100pct.fbx` (4,890 full-res tris, `48.07 × 184.86 × 74.02 cm`) |
