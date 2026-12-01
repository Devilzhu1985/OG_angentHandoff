---
name: og-mesh-decal
description: Hong's pipeline for ProjectOG / IMMO (UE 5.8 IMMO_Client) that turns hard-edged deferred decals into atlased MESH DECALS - shape-fitted card meshes that all share ONE 4K atlas (D plus opacity, N, SRO / generated height for POM) and ONE MI on M_Masked_Simple_POM. Covers surveying a decal folder, classifying hard vs soft edges with preview sheets, fitting low-poly outlines, baking the atlas (tint, MRO to SRO, green-flip, height from normals), building and importing the cards, a side-by-side review gym in the sandbox, promotion to production and a Perforce CL. This skill should be used for any "make mesh decals from these decals", "convert decals to mesh decals", "hard-edge decal", "decal atlas", "generate height map from normal for POM", or "mesh decal gym" request in that project, and when evaluating mesh-decal tools such as DECAL SAGE.
agent_created: true
---

# OG mesh decals (deferred decal -> atlased mesh decal)

Converts the hard-edged decals of a folder into mesh decals: one low-poly card per decal, cut to the visible
outline, all cards sharing one 4K texture set and one material instance. Soft / feathered decals stay deferred
decals (Hong's call). Built and shipped on 2026-11-23 for `/Game/PW/Art/Env/Decal` -> 51 cards in
`/Game/OG2/IMMOArts/Environments/Props/Common/MeshDecal` (CL 268096). Re-running the skill on that job reproduces the
shipped atlas bit-for-bit.

## Before anything

- Load the house rules: `og-texture-pipeline` (bridge, P4 rules, crash log) - read
  `~/.workbuddy/skills/og-texture-pipeline/references/ue-crash-log.md`, especially **C5**.
- SESSION START per user profile: read `OG_STATUS.md`, check the editor is up (`netstat` :9877).
- Depends on: og-texture-pipeline (`ue_run.py`, `probe_assets`, `check_last_crash.py`), og-material-swap
  (`probe_world`, `create_review_map`, `open_sandbox_map`, `setup_review_env`), og-mesh-importer (FBX import CLI),
  Blender 5.2, the toolbuild python. First time on a machine: `md.py <work> setup` (cv2 + earcut into `_libs`).

## Driver

```
PY=C:/Users/hongczhu/.workbuddy/binaries/python/envs/toolbuild/Scripts/python.exe
MD=C:/Users/hongczhu/.workbuddy/skills/og-mesh-decal/scripts/md.py
$PY $MD <work_dir> <step> [--apply]
```
`<work_dir>` holds every intermediate (one folder per job, e.g. `<workspace>/ue/mesh_decal_<name>`) plus
`job.json` (copied from `job_template.json` by `init`; every setting lives there). Writing steps are dry runs unless
`--apply`. `status` at any time shows editor, world, last crash and P4 state.
Portability: python = env `MD_PYTHON` > WorkBuddy toolbuild env > the interpreter running md.py (3.12 + numpy,
scipy, Pillow); `job.json` `uproject`, `content_dir`, `blender`, `p4` and `sandbox` (`/Game/Developers/<user>/...`,
which also bounds every sandbox write and scripted map switch) are per machine / person. Installing for someone
else: the bundle README (`dist/og-mesh-decal-bundle`) ships this skill plus its three dependency skills.

## Workflow (stop at every [CHECK] and show Hong)

| # | Step | Does | Writes |
|---|---|---|---|
| 1 | `init`, edit `job.json` | source folder, target root, names, drop list | work dir |
| 2 | `survey` | MIs, roots, textures, switches, placed users per map | no (read-only) |
| 3 | `export-classify` | BaseColor / Opacity PNGs (batches of 8) | no |
| 4 | `classify` | hard / borderline / soft / no-mask / card + sheets | no |
|   | **[CHECK 1]** | show `sheets/1_hard`, `2_borderline`, `4_soft` + the CSV; Hong picks. Verdict fixes -> `overrides.json`, rerun classify; picks -> `include` / `drop` / `add` | |
| 5 | `fit` | outlines at 96 and 400 tris, coverage check (0 lost texels) | no |
| 6 | `spec` | final card list `gym/gym_spec.json`, names, sizes | no |
| 7 | `export-atlas` | normals, MRO, authored `_H`, `flip_green_channel` per normal | no |
| 8 | `atlas` | 1 x 4K D/N/SRO/H + per-card page UVs | no |
| 9 | `fbx` | one card FBX per spec entry (Blender) | no |
| 10 | `import --apply` | cards into `root/Mesh` (pilot: sandbox root) | UE |
| 11 | `mi --apply` | 4 textures + 1 MI (POM on) into `root`, assigned to every card | UE |
| 12 | `gym --apply`, `capture` | review level: original decal left, card right; sheets + oblique POM A/B | sandbox |
|   | **[CHECK 2]** | show `gym/sheet_floor.jpg`, `sheet_wall.jpg`, `pom/`; Hong reviews in the gym too | |
| 13 | promote | if the pilot was in the sandbox: set `root` to the production folder and rerun 6, 9-11 (or move, see references/pipeline.md "Promote / move") | UE |
| 14 | `cl --apply` | new pending CL with every file under `root`, adds only, NEVER submit | P4 |

Hong submits himself (2026-11-23 he submitted 268073 as 268096 within the hour).

## Hard rules

- **No 4K texture work on top of a World Partition map** (crash C5: D3D12 descriptor heap). `import`/`mi`/`gym`
  refuse unless the world is `L_Login` or a `/Game/Developers/hongczhu/` level. Scripts never switch away from a WP
  map: tell Hong which map to open (the gym, or `L_Login`) and wait.
- UE calls in small batches (8 texture exports / MIs per call) and `gc.py` before big imports.
- The editor P4-adds anything it saves, into the DEFAULT changelist, next to Hong's own work. Sandbox files: always
  `revert -k` (the driver does it). Production files: move them into their own CL with `reopen`, verify the default
  CL still holds exactly Hong's files. Never submit, never revert Hong's files.
- A bridge call that returns nothing may still have run (seen on the move): check the result on disk / registry
  before re-running anything; the move script refuses existing targets for this reason.
- Never delete Hong's unsaved edits silently: list them (`probe_mi_live.py`) and say so before clean-up.
- Soft decals stay deferred decals. Do not force feathered stains into masks.

## References

- `references/pipeline.md` - what each step computes, the CNR->POM mapping, atlas bake, height generation, naming,
  promote / move / clean-up recipes, verification checklist
- `references/lessons.md` - every gotcha from the first run: crashes, orientation math, UE5 decal half extents,
  green flip, unreadable component masks, tint formula, editor busy windows, P4 default-CL mixing
- `references/decal_sage.md` - evaluation of the DECAL SAGE tool (Sage Park) and why its method was reimplemented
- `scripts/md.py` driver; `scripts/offline/` (classify_edges, make_sheets, fit_mesh, gym_spec, heightgen,
  atlas_build, mdcommon); `scripts/blender/build_cards_fbx.py`; `scripts/ue/` (in-editor modules, see pipeline.md)
- `job_template.json` - every setting with comments
