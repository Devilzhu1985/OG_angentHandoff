# Active Session Handoff (OG2 / IMMO)

- **Last Updated**: 2026-12-04 18:07 PST (end-of-day park on `HOT-SEAT-12`)
- **Source Machine**: `HOT-SEAT-12` (`Hongczhu_hot_seat_12_IMMO`, `D:\OG2\UE5\IMMO_Client`)
- **Full Reference Archive**: `handoff/archive/OG2_IMMO_完整交接_2026-11-30.md`
- **Machine-Local State**: `.agents/state/machine.local.json` (gitignored; regenerate on any new box with `.\OG_angentHandoff\setup_box.ps1`)

## Perforce State
- **Active Shelved WIP CL (NEVER submitted)**:
  - **CL `274932`** (`[KWC] WIP sandbox shelve: native PCG garbage scatter system + CineCamera HDR cubemap`, shelved & verified via `p4 describe -S 274932`):
    - `//OG2Content/Develop/Content/Developers/hongczhu/Cubemaps/TC_KWC_TattooShop_CineCube_01.uasset#1` (add, shelved)
    - `//OG2Content/Develop/Content/Developers/hongczhu/PCG_Garbage/BP_PCG_GarbageScatter_01.uasset#1` (add, shelved)
    - `//OG2Content/Develop/Content/Developers/hongczhu/PCG_Garbage/PCG_KWC_GarbageScatter_01.uasset#1` (add, shelved)
  - *Note*: These 3 `+l` files are still opened locally on `HOT-SEAT-12` (pending Hong's confirmation if reverting locally is desired before unshelving on another machine).
- **Submitted Today (2026-12-04/05 by Hong)**:
  - **CL `274962`** — `Env polish --story=138033641`: includes the promoted 9-piece modular alley puddle-river decal kit under `/Game/OG2/IMMOArts/Environments/Decal/Puddle/{MI,Textures}/` (`T_Puddles_KWC_River_01_R` + `MI_Puddle_KWC_River_{Source,Straight,Braided,Pool,SCurve,Tributary,Pinch,Fork,Tail}_01`).
  - **CL `275012`** — `Setdressing change --story=138033641`.
- **Previous Session Submitted (2026-12-03/04)**:
  - **CL `274423`** (`[Lighting] Lighting BP`) & **CL `274425`** (`Eod check in, lighting over all tweak...`).

## Completed Today (2026-12-04 on `HOT-SEAT-12`)
1. **Reusable Headless Offscreen CineCamera 360° HDR Cubemap Pipeline (`workspace-scripts/cubemap/`)**:
   - Built `capture_cubemap_headless.py`, `ue_mrq_cubemap_6face.py`, `stitch_cubemap_equirect.py`, `ue_import_texture_cube.py`, `README.md` (auto-enables MRQ just-in-time via `enable_mrq.py` and always `--restore`s `IMMO_Client.uproject`, uses 4-frame settle holds per face, `disable_tone_curve=True`, verified UE5 `lon_offset=-90°` equirectangular alignment).
   - Installed `OpenEXR` wheel into `toolbuild` Python 3.12 on `HOT-SEAT-12`.
   - Baked & imported full-Lumen HDR cubemap at `(17753.57, -196299.63, 2574.28)`:
     - UE5 `TextureCube` (`TC_HDR`): `/Game/Developers/hongczhu/Cubemaps/TC_KWC_TattooShop_CineCube_01` (shelved in CL `274932`)
     - Local exports: `D:\WorkFiles\OG\Exports\TC_KWC_TattooShop_CineCube_01.hdr` (`2048×1024`, unclamped `0.0–48.755`) & `TC_KWC_TattooShop_CineCube_01_preview.png`.
2. **Modular 9-Piece Alley Puddle-River Decal Kit (Promoted & Submitted in CL `274962`)**:
   - Synthesized `2048×2048` 3×3 atlas `T_Puddles_KWC_River_01_R` with gritty asphalt micro-relief, zero-seam overlap tongues, and 9 MIs (`Use Custom UVs = True`, `NormalStrength = 0.0`, zero master material edits) under `/Game/OG2/IMMOArts/Environments/Decal/Puddle/{MI,Textures}/`.
   - Local exports/reference: `D:\WorkFiles\OG\Exports\PuddleRiver\` (atlas PNG, contact sheet, assembled river preview, pasteable `.T3D`).
   - *Local cleanup note*: Untracked local copies under `Content/Developers/hongczhu/PuddleRiver/` and `Content/OG2/IMMOArts/Environments/Whitebox/{Texture,Material}/*River*` remain untracked on `HOT-SEAT-12` (reverted `-k` from P4); safe to recycle-bin once confirmed no local references remain.
3. **Native UE 5.8 PCG Ground Garbage Scatter System (Shelved in CL `274932`)**:
   - Built `PCG_KWC_GarbageScatter_01` (14 native PCG nodes: Closed Spline Interior Sampler → +80 cm Z Lift → World Ground Raycast Projection → Slope Filter → Perlin2D Cluster Noise → Micro Density Noise → Density Threshold → Transform Randomizer → Self-Pruning → Weighted 18-asset Nanite `NoCollision` ISM spawner from `/Game/OG2/IMMOArts/Environments/Props/Common/Garbage/Mesh`, all verified `minZ ≈ 0.00`).
   - Built drag-and-drop wrapper `BP_PCG_GarbageScatter_01` (closed 3m×3m `ScatterAreaSpline` + `PCGComponent`).
4. **Perforce Forensics Audits (Reported to Hong in Chinese)**:
   - **`LI_KWC_Storefront_RoastGoose_A` missing glass**: `derekrwang` **CL `274414`** (`2026/12/04`) left `XZFQX9GLVJBW57KWLNUCSM.uasset#4` pointing to unsubmitted `/Game/Developers/derekrwang/{SM_Storefront_A_Glass_Partition_A_GLASS_UV4,MI_BlurGlass_Hero_Inst_UV4}` after moving them to `/Game/OG2/IMMOArts/TTP/PW/Art/Env/Props/Kowlooncity/Outdoor/`.
   - **Deleted lights in `LI_LA_KWC_MangaShop_01` (2× `BP_SampleScene_Prop_Lamp_K500_Low_paraexpoed`) & `LI_LA_KWC_TattooShop_01` (2× `BP_TatooWorkLight_ParaExposed`)**: `jiechun_lightpaw` (`art_map@v_xyxyye_PC1_764`) **CL `273625`** (`2026/12/03`) deleted lamps inside shared KWC LIs (`MangaShop -2`, `TattooShop -2`, `Surroundings -8`, `ShackA -2`) while placing all 125 replacement lamps only in `L_HK_Parkour`.
5. **Rules & Crash Log Hardening**:
   - Logged **C11** (`take_high_res_screenshot` D3D12 barrier crash) and **C12** (`SaveLoadedAsset` per-asset loop hitting Windows 10,000 User Object limit Error 1158) in `.agents/skills/og-texture-pipeline/references/ue-crash-log.md`.
   - Added mandatory rule in `GEMINI.md`: **NEVER alter master materials or material templates — only work on Material Instances**.

## Exact Next Step on Resume
1. **Sync P4** (`p4 sync` picks up submitted CLs `274962` & `275012`) and pull this Git repo (`git pull`).
2. **Unshelve CL `274932`** (`p4 -c <P4CLIENT> unshelve -s 274932`) if continuing on another machine to test:
   - **`TC_KWC_TattooShop_CineCube_01`**: assign to `SphereReflectionCapture` (`Specified Cubemap`) or batch-bake additional alley spots with `workspace-scripts/cubemap/capture_cubemap_headless.py`.
   - **`BP_PCG_GarbageScatter_01`**: drag onto alley/sidewalk floors in `L_HK_Map`, tune density/edge falloff/pool weights, and promote out of `Developers/hongczhu/` once happy.
3. **Follow up on broken/deleted shared LI items** (`CL 274414` RoastGoose glass ref; `CL 273625` TattooShop/MangaShop/Surroundings deleted lights) if not yet fixed by `derekrwang` / `jiechun_lightpaw`.
4. **Carry-Over Workstreams**:
   - **Garage 90fps Cloth-Pop Patch Render**: `enable_mrq.py` -> `workspace-scripts/render/launch_90_render.py` -> `flow_smear_gpu.py --sub 3 --k 42 --flow-clamp 200` -> `enable_mrq.py --restore`.
   - **WaterWellBaseSkirt A–D** Nanite keep variants (`50/25/15/5`) in `L_PebbleMesh_Review`.
   - **Ground2 Asphalt 3 MIs** write-back (`M_Variation_Simple`) from `L_Login` once approved.
