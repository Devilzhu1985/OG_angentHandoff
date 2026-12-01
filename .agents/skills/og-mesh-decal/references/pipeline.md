# Mesh-decal pipeline - what each step does

All paths below are relative to the job work dir unless they start with `/Game/`.

## 1-2. Survey (`survey`)

`ue/probe_decal_folder.py` walks the source folder (asset registry):
- every MaterialInstanceConstant: parent chain, root material, domain / blend mode, texture + scalar + vector
  overrides -> `survey.json["mis"]`
- static meshes (slots, size, verts), Blueprints (dependencies), and every Deferred-Decal master under
  `/Game/OG2/IMMOArts/Materials` (candidate masters + their parameter names)
`ue/probe_users.py` -> `users.json`: referencers per asset, external actors grouped per map / level instance
(how often each decal is placed, unused MIs). `ue/probe_mi_static.py` -> `mi_static.json`: static switch values
(resolved through the parent chain) + size / compression of every referenced texture.

First job (PW decals): 109 MIs - 104 on `M_DBufferDecal_CNR` (PW master, outside the approved masters folder),
4 on `M_Decal_CNR` (already masked mesh cards), 1 on `M_EV_Scene_Decal`; 28 unreferenced; ~4,000 placed actors.

## 3-4. Classify (`export-classify`, `classify`)

`classify_edges.py`, per CNR MI:
- opacity source: `Use OpacityMap` on -> Opacity Map (channel: R if grayscale, else the most mask-like channel -
  the `OpacityMap Channel` static component mask is NOT readable from Python 5.8), else BaseColor alpha;
  `OpacityMap Invert`, `BaseColor-AlphaCutoff`, `Opacity` x `OpacityIntensity` applied
- `UV - Adjust` on -> the decal shows only the region `[offset, offset + tile]` of the texture (wraps); the
  metrics and previews use that crop (atlas cells like StoreDecal_01_*)
- metrics on a 512 px copy: `semi` = share of the visible footprint that is partly transparent (0.05..0.95),
  `edge` = semi-transparent px per px of 1-px silhouette
- verdict: hard (semi <= 0.12, edge <= 4, opacity >= 0.9), borderline (<= 0.25 / <= 8 / >= 0.75), soft; decals
  using SphereEdgeFade / AngleFade / PuddleRipple / SplineEdgeFade are soft (lost on a mesh); HeightBlending /
  OpacityNoise only -> borderline if the outline is hard; empty texture slots -> `no-mask` (broken placeholders);
  non-CNR roots -> `card` / `other`
`make_sheets.py`: tiles "today (soft blend over plaster) | mesh decal (alpha cut 0.5) | alpha" per verdict
(`sheets/1_hard_candidates.jpg`, `2_borderline.jpg`, `3_existing_wall_cards.jpg`, `4_soft_stay_deferred.jpg`) +
`decal_mesh_candidates.csv`. Tint is applied in linear space (a 0.22 tint looked black in sRGB).
Visual fixes go to `overrides.json` `{"MI_x": ["hard", "why"]}` (first job: StoreDecal_01_G -> hard, 6 -> borderline,
WellLid_03 (M_EV_Scene_Decal) -> hard). make_sheets also fills `mask_tex` for non-CNR roots from BaseColor alpha.

## 5. Fit (`fit`)

`fit_mesh.py` per decal (own implementation; idea from DECAL SAGE, see decal_sage.md):
1. opacity -> mask `a > 0.5` (the masked material's clip) at 1024 px long side
2. drop islands < 40 px, dilate by `3 px + eps` so the simplified outline stays OUTSIDE every visible texel
3. contours (outer + holes >= 900 px), `approxPolyDP(eps)`, earcut; eps grows until tris <= budget
4. coverage check: rasterise the triangles, count visible texels outside -> must be 0 (it was 0 for all 52)
Budgets: 96 (default) and 400 (complex outlines, e.g. RubbishDebris_02 needs ~390). `mdcommon.pick_fit` uses the
96 fit unless it overshot by >10 %. Typical: 60-96 tris, well lids 12, posters 2; cards cover ~50 % of the quad
(StainCrackPlaster 5-7 %, so masked overdraw drops a lot).

## 6. Spec (`spec`) - CNR -> M_Masked_Simple_POM mapping

| CNR decal | POM master | note |
|---|---|---|
| BaseColor Map / BaseColor Tint | BaseColor Map / BaseColorTint | tint baked into the atlas |
| NormalMap / NormalIntensity | Normal Map / NormalIntensity | intensity baked |
| MRO Map (Metal R, Rough G, AO B) | Surface map (SRO) | R -> 0.5 spec, metal (R>0.5) -> 1.0; G/B kept |
| no MRO | - | Roughness Control (r, r, 1) -> baked into SRO.G |
| Opacity Map / BaseColor alpha | atlas D alpha | `OpacityMapChannel` (0,0,0,1) |
| UV (UV - Adjust) | crop of the region | baked, no UV_Transform at runtime |
Card size: long side `card_long_cm` (100), aspect from the region. Surface (gym only): floor if the name contains
WellLid/Manhole/Pothole/RoadPatch/ConcretePatch/Puddle/RubbishDebris/Gutter/Drain, else wall.
Names: `mesh_prefix + short_name(MI)` (`MI_Common_Decal_WellLid_04` -> `WellLid_04`, `MI_SampleScene_Decal__Decal_LeakD`
-> `LeakD`, `MI_Common_Decal_03` -> `Common_03`); collisions abort -> `rename` in job.json. Identical texture
regions + bake settings share one atlas rect (Puddle_01/02, ConcretePatchA5/A6).

## 7-8. Atlas (`export-atlas`, `atlas`)

`atlas_build.py`, per card: crop the region the card shows (fit bbox + gutter), bake, bleed colours/normals into
empty texels (nearest kept texel), pack (MaxRects, no rotation) at ONE uniform density = the largest that fits
1 x 4096^2 without upscaling any source (binary search). Gutter 24 px (POM samples past the edge at grazing angles).
- tint: exactly the master's colour path `lerp(base, base * saturate(tint), BaseColor.B)` in linear space
  (MF_Color_Adjust + TintMaskChannel default B)
- normals: UE `flip_green_channel` is ON for 18 PW decal normals - bake the flip (`flipgreen.json`)
- height (`heightgen.py`): authored `<set>_H` next to the `_D` if it exists (shape kept, std matched to the
  normal-integrated relief), else Frankot-Chellappa FFT integration of the tangent normal: slopes
  p = -nx/nz, q = -ny/nz (green sign +1 AFTER the UE flip), mirror-padded (no wrap seams), high-pass
  (sigma 0.05 x size) against integration drift, normals outside the grown mask set flat (no fake ramps).
  Per piece: median = surface, normalised to +-1 by its 99th percentile, |relief| < 0.03 cm -> flat; written as
  0.5 + z/2; faded to 0.5 over 6 px outside the mask. Calibrate the sign/high-pass against authored maps with
  `heightgen.py calib` (needs `calib/<name>_H.png` + `_N.png` pairs).
- POM intensity in atlas UV units = depth_cm x px_per_cm / 4096 (Hong's test: (0.04, 56, 0.5) on a 100 cm texture
  = 4 cm -> 0.00623 at 638 px/m).
Result first job: 51 cards -> 49 pieces, 638 px/m, 85 % fill; 135 textures (~533 MB) -> 4 x 4K (~64 MB).

## 9-11. Cards, import, MI (`fbx`, `import`, `mi`)

`blender/build_cards_fbx.py`: flat card in XY, normal +Z, pivot centred, UV = (u, 1 - v) into the page.
`import` = og-mesh-importer CLI (`--no-mi --no-nanite`, explicit `--name` per file, dry run first).
`mi` = `ue/atlas_ue.py` mode import (textures: D BC7 sRGB, N normalmap, SRO masks, H grayscale; VT off; MI with
`UsePOM UV` on, `POM Height Map`, `POM Height Channel` (1,0,0,0), `POM Control` (intensity, 56, 0.5)) then mode
assign (slot 0 of every card). Cards: cast shadow off in the gym; set it off on placed actors too.

## 12. Gym (`gym`, `capture`)

`ue/gym_populate.py`: per card the ORIGINAL decal actor (original MI) left, the card right, label. Verified
orientation: floor card rotation 0; wall card `Rotator(roll=90, pitch=0, yaw=0)`; floor decal pitch -90;
wall decal yaw -90 + roll 90; `decal_size` = HALF extents `(20, h/2, w/2)`. Standard review env
(og-material-swap `setup_review_env`, sun yaw -120 so the wall is lit). `ue/gym_capture.py`: orthographic,
manual exposure bias -1.7 floor / -1.0 wall. `ue/gym_capture_pom.py`: perspective grazing shots, POM off vs on.

## 13. Promote / move / clean-up

- Build straight into production: set `root` to the production folder and run 6, 9, 10, 11 (the atlas does not
  change, only names). Then repoint the gym (`ue/gym_repoint.py` remap {short: mesh}) and delete the sandbox copies
  with `ue/delete_sandbox_assets.py` (dry run first; refuses anything referenced from outside the delete set).
- Move / rename an existing set (2026-11-23: Decal/MeshDecal -> Props/Common/MeshDecal): files only marked for
  add -> `p4 revert -k` them first (p4 move does not apply), `ue/move_assets.py` (textures -> MI -> meshes,
  refuses existing targets), repoint the gym, `ue/delete_old_redirectors.py` (only unreferenced
  ObjectRedirectors, then the empty folder), `p4 add` into the CL.
- Hong's unsaved edits: `ue/probe_mi_live.py` reads in-memory MI values; mention what a clean-up would discard.

## Verification checklist (before reporting)

- fit: 0 lost visible texels for every card
- atlas: pieces = cards minus shared; preview the page with alpha (magenta) - no overlaps, no empty rects
- MI read-back (`probe_mi_live.py`): parent, 5 texture slots, POM Control, UsePOM UV
- gym captures: every pair matches (orientation, size, colour); oblique POM shots: depth reads right, no bleed
- P4: CL holds exactly the files under root, adds only; default CL unchanged; sandbox has 0 opened files
- `status`: no new crash
