# Active Session Handoff (OG2 / IMMO)

- **Last Updated**: 2026-11-30 (imported from WorkBuddy complete handoff)
- **Full Reference Archive**: `handoff/archive/OG2_IMMO_完整交接_2026-11-30.md`
- **Active Perforce State (PC2)**:
  - Default CL checkout: `//OG2Content/Develop/Content/Developers/hongczhu/Cinematic_Temp/LocalTemp/shot/LightingSetup.uasset#15` (`binary+l` exclusive)
  - Recently submitted: **CL 270896** (`RubbleA` 4 MIs -> `M_Variation_Simple`, `SM_GroundPebble_A` keep 15%, Atrium external actors)
  - Local untracked sandbox assets on PC2: `Garage_D_120_Full_RenderGraph` / `_RenderQueue_MRG` (rebuilt & 12-check verified 2026-11-30 19:20), `Garage_raw_root_*`, `RubbleA/`, `Ground2/`, `_wb_probe_tmp/`
  - Source machine exclusive checkouts still held: `DemoGarage_Fight_RenderGraph`, `DemoGarage_Fight_RenderQueue_MRG`, `LightingSetup#14` (shelve/release before editing across boxes)

## Current Workstream Summary

| Workstream | Status | Next Step |
| :--- | :--- | :--- |
| RubbleA 4 MIs swap | Done (CL 270896) | None |
| `SM_GroundPebble_A` Nanite keep 15% | Done (CL 270896) | Decide whether to keep `ConcreteBC` sandbox MI |
| Ground2 Asphalt 3 MIs (`AsphaltPatch*` -> `M_Variation_Simple`) | A/B passed, awaiting approval | Write back from `L_Login` into new pending CL |
| WaterWellBaseSkirt A–D Nanite triangles | Diagnosed (cannot roll back to #1 due to CL 252398 collision change) | Make 50/25/15/5 keep variants in `L_PebbleMesh_Review` -> pick -> `set_nanite_keep.py` in new CL |
| Garage full 30fps engine-MB render | Done (`Garage_A_S1_30fps.mp4` / `Garage_Final_S4_30fps.mp4` on source box) | Deliver if look is approved |
| Garage 120fps + optical-flow smear | Blocked by D3D12 barrier assert (`HandleResourceDiscardTransitions`); 120fps graph/queue rebuilt on PC2 | Launch Editor with `-ExecCmds` (3 D3D12 cvars), render `Garage_D_120_Full_RenderQueue_MRG`, run `post_render.py` (no parallel CUDA) |
| Chaos cloth x temporal 8 (Plan A') | Shelved (bypassed via temporal 1 + TSR) | Revisit only if temporal 8 is needed later |

## Open Decisions for Hong
1. Deliver existing 30fps engine-MB full cut, or pursue 120fps + optical-flow smear?
2. If D3D12 barrier assert still fires with `-ExecCmds`, is `r.RayTracing 0` acceptable?
3. Add the sandbox graph/queue assets to P4 for multi-box sync, or rebuild locally per box via `workspace-scripts/handoff/rebuild_120_graph.py`?
4. Approve Ground2 Asphalt 3 MIs write-back on `L_Login`?
5. Keep or discard `MI_GroundPebble_A_ConcreteBC_POM` / `_v2`?

## Imported Tooling
- **9 OG Skills** integrated into `.agents/skills/` (`og-material-swap`, `og-texture-pipeline`, `og-mesh-importer`, `og-mesh-decal`, `og2-unreal-asset-import`, `hunyuan3d-props-pipeline`, `h-art-asset-planner`, `static-html-bundle`, `grill-me`) + `park` & `resume`.
- **114 pre-written scripts** integrated into `_agent_handoff/workspace-scripts/` (`ground2/`, `handoff/`, `render/`, `rubble/`, `skirt/`).
- `og-mesh-decal/_libs/` (125 MB cv2 binaries for Python 3.12) kept local in `d:\OG2\.agents\skills\og-mesh-decal\_libs\` and gitignored.
