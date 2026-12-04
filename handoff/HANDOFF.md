# Active Session Handoff (OG2 / IMMO)

- **Last Updated**: 2026-12-03 19:33 PST (end-of-day park on `HOT-SEAT-12`)
- **Source Machine**: `HOT-SEAT-12` (`Hongczhu_hot_seat_12_IMMO`, `D:\OG2\UE5\IMMO_Client`)
- **Full Reference Archive**: `handoff/archive/OG2_IMMO_完整交接_2026-11-30.md`
- **Machine-Local State**: `.agents/state/machine.local.json` (gitignored; regenerate on any new box with `.\OG_angentHandoff\setup_box.ps1`)

## Perforce State (Clean — Already Submitted by Hong)
- **Active Shelved CLs**: None (`p4 opened` = `0` files on `Hongczhu_hot_seat_12_IMMO`).
- **Submitted Today**:
  - **CL `274423`** — `[Lighting] Lighting BP --story=138033641`:
    - `BP_Lamp_KWC_Hanging_A_ParaExposed` (new hanging lamp BP, Slot 1 bulb DMI)
    - `BP_TatooWorkLight_Rigged_ParaExposed` + `MI_KWC_TattooShop_StandLight_02_Off` + 4 full-res `SOURCE_MODEL` modular meshes (`SM_KWC_TattooShop_StandLight_{Base,GooseneckSeg,Head,Phone}`) with flexible `SplineMeshComponent` goosenecks, 3 `Transform` gizmo/numeric controls, and `LightOff` TRUE-only branch
    - `BP_IndustrialWallLight_W_ParaExposed` + `MI_Props_Lighting_IndustrialLighting_01_03_Off` (`EmissiveBrightness = 0.0`)
    - `BP_CeillingLight_01#14` (fixed `BackLightOn` exec-order bug, defaulted `BackLightOn = True`, exposed `BackLightIntensity = 4.0` EV)
  - **CL `274425`** — `Eod check in, lighting over all tweak, npc lighting tweak, setdressing mod` (Atrium, MangaShop, TattooShop, BlackJiao, ApartmentLobby, `L_HK_Map` updates)
- **Note**: 3 empty pending CL shells (`274275`, `274287`, `274377`, 0 open files / 0 shelved files) remain on `Hongczhu_hot_seat_12_IMMO` and can be deleted anytime.

## Completed Today (2026-12-03 on `HOT-SEAT-12`)
1. **Bootstrapped `HOT-SEAT-12` Workspace & Handoff Improvements**:
   - Linked `OG_angentHandoff` (`GEMINI.md`, `.agents/`) on `HOT-SEAT-12` with Python 3.12 (`toolbuild`), Git, `gh`, and Blender 5.2.1 LTS.
   - Updated `enable_mrq.py` (`--restore`), `setup_box.ps1`, `resume/SKILL.md`, and `GEMINI.md` for **just-in-time MRQ toggling** (never pre-enables `MovieRenderPipeline` in `IMMO_Client.uproject`).
   - Added `from __future__ import annotations` in `p4_safety_guard.py` and `enable_mrq.py` for Python 3.9 compatibility.
   - Logged **C10** (`RenderResource.cpp:254` when toggling Nanite right before `fast_build=True` in interactive Editor) in `ue-crash-log.md`.
2. **Created Portable Skill `og-lighting-bp`**:
   - Added `.agents/skills/og-lighting-bp/` (`SKILL.md`, `references/handoff-spec.md`, `scripts/ue/{probe_lamp,build_para_lamp_bp,verify_para_lamp_bp}.py`) and registered it in `GEMINI.md`.
3. **Built, Render-Verified & Shipped 4 Lighting BPs (Submitted in CL `274423`)**:
   - `BP_Lamp_KWC_Hanging_A_ParaExposed`
   - `BP_TatooWorkLight_Rigged_ParaExposed` (with `Transform` controls + `SplineMeshComponent` goosenecks + full-res `SOURCE_MODEL` split)
   - `BP_IndustrialWallLight_W_ParaExposed` + `MI_Props_Lighting_IndustrialLighting_01_03_Off`
   - `BP_CeillingLight_01` uplight fix (`BackLightOn` + `BackLightIntensity`)
4. **Exported Local DCC Reference FBX (Not in Perforce)**:
   - `D:\WorkFiles\OG\Exports\SM_ShopWindow_Shelves_Open_3Bay_100pct.fbx` — 3 placed MangaShop `SM_ShopWindow_Shelves_Open` instances merged from full-res `SOURCE_MODEL` (`4,890` tris), baked scale `(0.695735, 0.6175, 0.705)` at `100%` FBX scale (`48.07 × 184.86 × 74.02 cm`), axis-aligned at origin. *(Copy manually if needed on another machine.)*

## Exact Next Step on Resume
1. **Sync P4** on the next machine (`p4 sync` picks up submitted CLs `274423` & `274425`) and pull this Git repo (`git pull`) to get the new `og-lighting-bp` skill + MRQ/hook fixes.
2. **If continuing MangaShop shelves DCC edit**: copy `D:\WorkFiles\OG\Exports\SM_ShopWindow_Shelves_Open_3Bay_100pct.fbx` from `HOT-SEAT-12` (or re-export via `GeometryScript` `SOURCE_MODEL`).
3. **Carry-Over Workstreams (from 2026-12-01)**:
   - **Garage 90fps Cloth-Pop Patch Render**: Run `enable_mrq.py` just-in-time on `L_Login`, run `workspace-scripts/render/launch_90_render.py` (~19 min -> `D:\OG2\_renders\Garage_D_90_Full`), run `flow_smear_gpu.py --sub 3 --k 42 --flow-clamp 200`, then `enable_mrq.py --restore`.
   - **WaterWellBaseSkirt A–D** Nanite keep variants (`50/25/15/5`) in `L_PebbleMesh_Review` (preserve CL `252398` collision edits).
   - **Ground2 Asphalt 3 MIs** write-back (`M_Variation_Simple`) from `L_Login` once approved.
   - Decide fate of `MI_GroundPebble_A_ConcreteBC_POM` / `_v2`.
