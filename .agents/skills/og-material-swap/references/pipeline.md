# Pipeline details and recipes

Reference job: LI_LA_KWC_Atrium_01 emissive swap, 2026-11-18. Workspace:
`C:\Users\hot_seat_12\WorkBuddy\2026-11-18-10-32-56\ue\` (old PC, not on this machine) with `atrium/` (all JSON/CSV/HTML outputs).

## 1. Audit
`ue/audit_material_parents.py {"map": "/Game/...", "out_path": "<job>/x_audit.json"}` walks the asset registry (map +
`__ExternalActors__`/`__ExternalObjects__` → hard deps recursively, + 1 soft hop) and resolves each MI to its root. It
takes about 22 s for L_HK_Map, and about 5 s for a level instance. `offline/analyze_audit.py <audit.json> <out_dir>` buckets the roots
(legacy IMMO MaterialLibrary, third party, char/vehicle/FX/UI, system, generated, dev) and writes `roots.csv` / `instances.csv`.

## 2. Objects actually rendered
Needs the map (or the LI inside L_HK_Map) loaded. `ue/collect_objects.py {"worlds": [<audit worlds_walked>],
"out_path": ...}` records every static mesh / ISM / decal component with its per-slot materials, plus resolved
feature parameters per material. `offline/classify_emissive_objects.py` then:
- decides per material whether the feature is **really in use**. Hong's rules:
  - an emissive master with an empty/black emissive slot (`T_Simple_E` is pure black) is a *normal material use*, so it is not swapped;
  - ignore `M_Window_FakeInterior`;
  - approved masters with the switch off are their own group (OFF), not part of the job;
- maps MIDs to their parent MI;
- dedupes into unique mesh+material combos;
- writes `emissive_objects_v2.csv`, `review_layout.json`.

## 3. Recipe → proposal
`offline/build_convert_proposal.py` (reads `convert_state.json` from `probe_mi_full`, old-master defaults from
`probe_master_params`) builds the **effective** params per kind (scalars / vectors / textures / switches kept
apart, because names collide) from the master defaults ← parent MIs ← MI, then applies the recipe.

### Emissive recipe: M_EV_Scene_Emissive(1) → 02_MasterMaterials/M_Emissive_Lit_Simple
- Old: `Mask × Color × Brightness × (1−TurnOffLight) ÷ EyeAdaptation`. This is exposure-relative: the brightness on
  screen doesn't change with exposure. New: `EmissiveMap × Color × lerp(Cat_Min, Cat_Max, Intensity) × MPC_Global.Emissive_Global × EmissiveSwitch × Emissive_TOD`.
  This is absolute. So brightness **cannot** match at every exposure; this is policy, not math.
- MPC_Global category ranges:
  - 1 candle 0.16–0.48
  - 2 40W 12.7–14.3
  - 3 60W/9W LED 25.5–27.1
  - 4 100W 47–54
  - 5 tube 81–99
  - 6 car low 22–48
  - 7 car high/LED 64–127
  - 8 LED street 134–716
  - 9 high-bay 446–1528
  - 10 stadium 1630–7639
- Exact: Emissive Color = old; real `_E` mask → Emissive Map; real BaseColor → BaseColor Map; Tint = BaseColor
  vec × BaseColorIntensity; Normal + NormalStrength → NormalIntensity. Constant Roughness/Spec/AO → `Roughness Control (r,r,1)`,
  `Specular Control (0.5,0.5,1)`, `AO Control (1,1,1)`, since `MF_MapControl` = lerp(Min, Max, In^Gamma).
  MRO + Use MRO → Surface slot (flag it).
- Hong's CL 265296 conventions: drop junk masks (`T_skin_H`, `T_Simple_*`); placeholder base → `BaseColorTint` =
  emissive colour; TOD Off dropped (global `Emissive_TOD`). Brightness 0 / TurnOffLight / `_Off` → EmissiveSwitch 0.
- Category by light type (keyword rules in the script: sign 1 with I = clamp(5b, 1, 10), light/sign/screen/window 2,
  traffic 3, tube 5, bulb 7, street lamp 8, flood 9). Then tune by A/B: very dim old signs (b ≤ 0.5) need cat 1 /
  I 0; cat 2's I range is useless for dimming (< 0.2 EV). Overrides go in `brightness_overrides.json` (key = MI name or
  `name@old_root`).
- Group B masters (LDtemp, TTP `m_EmissiveLight` unlit → lit, PW `M_Env_Base` carries its own category,
  `M_PureEmissive`, Dynomega `M_Glow`) map to the same target.
- Masked cutout / decal emissive: **no approved target** (the allowed masked/decal masters have no emissive map). Skip and
  report.
- Perf: base pass PS goes from 192 to 389 instructions; 8 permutations become 0 new ones; T_skin_H / Perlin no longer referenced.

## 4. Copies
`ue/make_copies.py {"proposal_path": ...}` duplicates each MI into `<sandbox>/Copies/<mirrored /Game path>`. The mirror
avoids name clashes between same-named MIs. It clears params, reparents and writes values. Children copies point at
parent copies. Verify by read-back (`probe_mi_full` on the `dst` list) against the proposal. Then `p4 revert -k`.

## 5. Review map + A/B
- `create_review_map.py` (empty level, not opened) → Hong opens it → **`setup_review_env.py`** → `populate_review_map.py`
  (`dry_run` first). Rows per group: original (white label) | converted (green; yellow = flagged). Then `verify_review_map.py`.
- **Lighting rule (Hong, 2026-11-18): every review/test map uses the standard setup and nothing else** — exactly ONE sun
  (DirectionalLight, movable, atmosphere sun light), SkyAtmosphere, ExponentialHeightFog, SkyLight (movable, real-time
  capture) and ONE unbound PostProcessVolume. Never spawn key/fill pairs or a second directional light; populate scripts
  must not spawn lights at all. `setup_review_env.py` deletes any other DirectionalLight / SkyLight / SkyAtmosphere / fog /
  PPV in the review map first, so re-running is safe. Options: `sun_lux` (default 10), `night=True` (sun 0.5 lux for emissive
  reviews; keep the L_HK_Map night exposure in the capture, not by adding lights), `exposure="manual", ev100=N`.
  Refuses unless the current world is the given map under `/Game/Developers/hongczhu/`.
- Capture exposure on this branch: SceneCapture manual mode treats `auto_exposure_bias` as **−EV100** (higher = darker).
  With the standard env (10 lux sun + sky light) use `exposure_bias -11.5` for lit props.
- After creating a NEW static permutation (e.g. a `_TwoSided` MI child, blend/shading overrides) the meshes render with a
  placeholder grey/noise material until the shaders finish compiling. Do not judge or capture those right away — wait
  and re-capture; check that the same textures/UVs look right on a non-new permutation first. (Seen in the Type C test:
  768 two-sided copies looked untextured, fixed itself after compile.)
- `capture_pairs.py` captures 4 views per actor, show-only, black background, MANUAL exposure. Run it twice: `exposure_bias 0.55`
  (≈ EV100 0.5 night floor) and `-3.95` (EV100 5 ceiling) into `report/ab` and `report/ab_ev5`. Batches of 30.
- `build_ab_report.py` computes the linear-luminance ΔEV (mean + top-5 % "peak") and CIE76 ΔE, and builds a mobile HTML
  report sorted by difference with filters. Keep `ab_metrics_vN.csv` per round to compare.

## 6. Consolidation
`probe_litsimple_family` (existing approved MIs: reuse first) + `probe_mi_users` → `analyze_consolidation.py`.
For solid-colour MIs (no textures) the recommended rule is: same category, hue ≤ 20°, saturation ≤ 0.25, ≤ 1 EV. For
Atrium that took 24 MIs down to 18 (7 merges). The real cost is the repoint footprint (`probe_referencers`): 226 refs / 219 files across many
maps. Write `consolidation_map.json` {drop: keep}; the proposal and layout then preview merged slots with the keep copy.

## 7. Write-back
See SKILL.md step 7. `writeback_originals.py` params: `proposal_path` (a write-back list = proposal entries + extra
`keep_parent` child entries), `only` / `skip`, `dry_run`. It refuses sandbox paths, files opened by others and stale files.

### Atrium result (2026-11-18 14:45)
48 original MIs written in place and verified by read-back. This is 44 converted, plus the renamed `MI_Props_Sign_DentistSign01` (sagepark
changed its mask to `T_Props_KWC_storesigns_00_E`; reviewed values reused), plus 3 `*_Off` children (EmissiveSwitch 0, parent kept).
Pending CL 265918 holds 39 files (A) and CL 265919 holds 9 (B); neither is submitted. No new MIs. The first attempt crashed with the review map open; the second
run with L_Login open (checked clear) went through in batches of 10 without problems. The re-audit shows 32 Atrium-registry MIs now on
M_Emissive_Lit_Simple (16 more are only reached through BPs / runtime). The only ones left on M_EV_Scene_Emissive are 4 black-mask MIs (user rule:
not emissive) and MI_SampleScene_Prop_Signboard_Light02_01 (referenced but always overridden, so not rendered).

## Lit (non-emissive) recipes — RubbleA job, 2026-11-27
Workspace `C:/Users/hongczhu/WorkBuddy/2026-11-27-15-49-28/rubble/job/`. 4 MIs → `M_Variation_Simple` (opaque).
- **Check texture data before choosing masked vs opaque**: the old Cutout MI's D alpha was 255 everywhere, so its
  opacity mask never clipped anything. Opaque target = same look, cheaper on Nanite. MRO R = 0 means no metal.
- `M_EV_Scene_Basic_Cutout` → Variation_Simple: D/N/MRO → BaseColor/Normal/Surface map; BaseColor vec × BaseColorIntensity → `BaseColorTint`;
  `Roughness Control (0, Roughness, 1)`; there is no specular input (so 0.5) → `Specular Control (0.5,0.5,1)`. New masters read R as spec&metal.
- PW `M_Env_Building` with all layers, cell bombing and base world-aligned OFF = single layer on UV0 (MF_Env_MaterialLayer output MA_4).
  "Use World-Aligned Materials?" only switches a height output. Displacement is dead when the root has `enable_tessellation` false.
  Formula: BaseColor = (Desaturate(D, f) × Brightness × Base_BaseCol)^Contrast. Map it as `BaseColorTint` = Brightness × Base_BaseCol
  (MF_Color_Adjust **saturates the tint to ≤ 1**), `Base Color Map HSV` = (0, −f, 0, 0) (the TransformHSV custom node with h = 0 is
  v1·lerp(lum, c, 1+s)), `Roughness Control (0, RI, 1)`, `NormalIntensity` = Base_Normal Intensity, AO default (0,1,1) = MRO.B.
- Variation_Simple / Masked_Simple_POM defaults are neutral (Variation amounts 0.5 → 0, Spread 0, Pan 0, TintMaskControl.x 0).
- A/B for lit props: `ue/capture_pairs_lit.py` (4 × 40° obliques + top-down, an empty background plate per view for masking, main
  renderer for Nanite, exposure bias −11.5 with the standard env). The horizontal views of `capture_pairs.py` are useless for flat props.
  Result: all 4 within 0.033 EV and ΔE < 1.9.
- `writeback_originals.py` now uses each entry's `"parent"` (default stays the emissive master). `populate_review_map.py` takes
  `conv_target` + `conv_info[].text` for non-emissive labels.
- Named reroute usage→declaration links are protected in Python (`declaration` / `declaration_guid` unreadable). Resolve them by the
  declaration `name` and the graph context.
- **POM survey (2026-11-27)**: POM masters = M_Masked_Simple_POM(/_L, /_VT WIP) masked single layer; M_BlendVertexLayers_Middle_POM /
  Advance_POM (opaque, 803/970 PS); M_Brick_Middle (brick). **No opaque single-layer POM master.** POM Control = (height ratio in UV
  units, max steps, ref plane). There is no Pixel Depth Offset output. Static switch `UsePOM UV` (most POM templates leave it OFF,
  e.g. MT_PlasterWallDecal_01_MeshDecal_POM sets a height map but the switch is off). Scanned unique-UV Nanite props (RubbleA) gain nothing from POM:
  the geometry already carries the depth, and POM slides the colour off it and across UV islands. Use POM for tiling textures on flat surfaces only.
- `capture_pairs_lit.py` takes `zoom` (close-ups) and `prefix`. `MaterialEditingLibrary.set_material_instance_static_switch_parameter_value`
  works on this branch for MI static switches (test helper in rubble/make_pom_variants.py).
- **RubbleA write-back (2026-11-27 18:00)**: first try crashed (C6, review map + open MI editors). After an editor restart on L_Login:
  4/4 written, read-back clean, all in pending CL 270856 (NOT submitted). `writeback_originals.py` now refuses unless the world is L_Login
  and closes the asset editors on targets and copies first. This branch's Python has no `get_all_edited_assets`, but `close_all_editors_for_asset`
  works. `open_sandbox_map.py` may open L_HK_Map from L_Login (OPEN_TARGETS); it worked.
- Hong (2026-11-27): keep the old flow (sandbox copies → review → write-back from L_Login). Don't reparent in place in an open map.
