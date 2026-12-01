# Mesh Importer — handoff

A standalone Windows tool (second tool, separate from **Texture Converter**).
Drop in a folder or zip holding **FBX meshes + their texture maps**; it pairs
them up, names them the way the project already does, imports them into the
open Unreal editor, builds material instances and hangs them on the mesh.

Version 1.0.6 · Python 3.12 + tkinter · PyInstaller one-file exe.

---

## 1. What it does, in order

1. **Reads the drop** — folders (walked recursively), zips, zips inside zips
   (depth ≤ 3; a nested zip over 512 MB is reported, not unpacked). Folders are
   read in place; zips are unpacked into `%LOCALAPPDATA%\MeshImporter\staging`.
2. **Finds meshes and texture sets** — every `*.fbx`, and every texture set
   through `texture_convert`'s role classifier
   (`_D`/`_C` colour, `_N` normal, `_H` height, `_SRO`/`_MRO`/`_ORM`/`_ARM`/
   `_MRA`/`_RMA` packed, plus loose `_R`/`_AO`/`_M`/`_S`).
3. **Pairs them** — a texture set goes to the mesh whose name it starts with,
   preferring a mesh in the same folder. Minimum 4 shared characters. If there
   is only one mesh in the whole drop, everything attaches to it. Every
   unmatched set is reported with the reason, never silently dropped.
   One mesh can carry several texture sets (multi-slot) — they become several
   MIs, assigned to slots in listing order.
4. **Names them** — `SM_<Type>_<Category>_<Name>_<nn>`, and from that
   `T_<same>` and `MI_<same>`. Type is guessed from the asset root
   (`…/Props/…` → `Props`, `…/Building…` → `Buildings`) and is editable; the
   number is only appended when the name does not already end in digits.
   **All three names are editable per row.**
5. **Converts foreign sets** — `ORM` / `ARM` / `MRA` / `RMA` / loose channels go
   through `texture_convert` + `mro_packer` into `_D` / `_N` / `_H` / packed.
   A set that already ships `_SRO` or `_MRO` is **copied unchanged and keeps
   its own suffix** — it is never renamed or re-packed.
6. **Imports into Unreal** — through `ue_bridge` remote execution into the
   editor that already has the project open. Headless `UnrealEditor-Cmd` is
   only used when no editor answers, and **never** when
   `project_config.editor_probably_open()` says one is running.

## 2. Where assets land

```
<asset root>/[<Category>/]Mesh/SM_Props_Kitchen_CounterKiosk_01
<asset root>/[<Category>/]Textures/T_Props_Kitchen_CounterKiosk_01_D|_N|_SRO|_H
<asset root>/[<Category>/]MI/MI_Props_Kitchen_CounterKiosk_01
```

* default asset root `/Game/OG2/IMMOArts/Environments/Props/KWC`; the root
  is **switchable** and every root you use is remembered
* category is read from the root's subfolders, or new, or empty (`(root - no
  category)` — the Concrete Stairs layout, where Mesh/Textures/MI sit directly
  under the root)
* the three subfolder names (`Mesh` / `Textures` / `MI`) are editable
* optional "one subfolder per texture set" (default off —
  `Props/Common/Kitchen/Textures` is flat in the project)

Only `/Game/OG2/IMMOArts/` and `/Game/Developers/` are accepted.

## 3. Texture settings — straight out of `AssetAuto/rules/env/env_texture_rules.py`

| suffix | compression | LOD group | sRGB |
|---|---|---|---|
| `_D` / `_C` | Default | World | on |
| `_N` | NormalMap | WorldNormalMap | off |
| `_H` | Grayscale | World | off |
| `_SRO` / `_MRO` | Masks | WorldSpecular | off |

All: `mip_gen_settings = FromTextureGroup`, `never_stream = False`.

**Naming caveat:** the project's own name rule for textures under
`Environments/*Texture*` is `_` + 1–3 letters from **DANMROHET** or `_Mask`.
`_MRO` passes; `_SRO` does **not** (S is not in the set). Reality on disk is
mixed — 1 726 `_MRO` vs 334 `_SRO`. Default is `_SRO` to stay consistent with
Texture Converter and the existing `Props/Common/*/Textures` assets; switch to
`_MRO` in the options if you want the validator to stay quiet.

## 4. Material instances

* default parent
  `/Game/OG2/IMMOArts/Materials/03_MaterialTemplates/GenericShaders/MT_Props_MS`
  (1.0.6). Until Nov 2026 it was `Props/MT_Props_SimpleVariation`; the TA
  deleted that (changes 258450 -> 258461 -> 258748, moved twice then removed)
  and re-pointed its 354 referencers to `MT_Props_MS` - same chain
  (`-> M_Variation_Simple`), same parameters, not virtual-textured.
  `MOVED_PARENTS` + prefs v3 migrate saved paths; `ue_import_mesh` also
  swaps a missing old default for the new one and logs it.
  Not a preset on purpose: `M_VT_Simple` - the TA switched every texture
  under it to VT streaming and the importer does not enable VT (unverified
  whether non-VT textures error there; check before offering it)
* its texture parameters:
  * `BaseColor Map` ← `_D`
  * `Normal Map` ← `_N`
  * `Surface map(R: Spec & Metalness ;G: Roughness ; B: AO)` ← packed
* parameter names are read off the **parent** (a fresh instance reports none),
  with keyword fallback and then a try-list; anything the parent does not
  expose is reported as `not wired: …` instead of failing silently
* scalar `MetalnessThreshold = 0.2` on every instance (same as Texture
  Converter; `MI_SCALARS` in `mesh_importer_gui.py`), read back after setting
* verified live 2026-11-18: `MT_Props_MS` exposes the same three texture
  parameters and `MetalnessThreshold`; earlier (2026-10-30) `MT_Props_SimpleVariation` exposed
  exactly `BaseColor Map`, `Normal Map`,
  `Surface map(R: Spec & Metalness ;G: Roughness ; B: AO)` and
  `MetalnessThreshold`; the FBX option names `combine_meshes`,
  `import_uniform_scale`, `generate_lightmap_u_vs`, `auto_generate_collision`,
  `build_nanite` all exist (`generate_lightmap_uvs` does not)
* **the parent list is extensible**: type or paste a `/Game/...` path and press
  *Remember* — it is added to the dropdown and saved in
  `%APPDATA%\MeshImporter\prefs.json`
* an existing MI is checked out and updated, never deleted and recreated

## 5. Mesh import

`FbxImportUI`: static mesh, `import_materials=False`, `import_textures=False`,
combine meshes (on), Nanite (**on** by default), auto collision and lightmap
UVs off by default, uniform scale 1.0. Nanite is verified after import and
rebuilt through `StaticMeshEditorSubsystem` if the flag did not take.

Rules checked and reported (`env_mesh_rules.py` / `env_texture_rules.py`):
`SM_` prefix, ≤ 327 675 triangles, ≤ 12 material slots. Textures: see section 11.

## 6. Perforce — the rules

* `p4 edit` on an existing read-only asset: **allowed**
* `p4 submit`: **never, anywhere**
* `p4 add`: off. The editor's *Add New Files when Modified* is switched off for
  the run (`EditorLoadingSavingSettings.bSCCAutoAddNewFiles`, set on the CDO —
  the Python-style property name does not resolve) and restored afterwards
* the editor still p4-adds some new assets; those are listed in
  `unexpected_add` and undone with `p4 revert -k` (file kept on disk) — only
  files Perforce reports as *opened for add*, never a checked-out one
* the log ends with what actually changed

## 7. Files

| file | role |
|---|---|
| `mesh_importer_gui.py` | the UI only |
| `mesh_import.py` | discovery, pairing, naming, staging, manifest |
| `ue_import_mesh.py` | runs **inside** the editor; loaded by path, self-contained |
| `ue_bridge.py`, `project_config.py` | shared with Texture Converter — remote execution, project detection, P4 read/revert |
| `texture_convert.py`, `mro_packer.py` | map roles and the packing maths |
| `gltf_to_fbx.py` | glTF / GLB to ASCII FBX, reads textures from the material |
| `mesh_formats.py` | which route each format takes; finds Blender; reads OBJ `.mtl` |
| `blender_export.py` | runs **inside Blender** (by path, a data file in the exe): any format to glTF |
| `mesh_i18n.py` | Chinese text; `tr_line` translates messages built outside the window |
| `_t_mesh.py`, `_t_mesh_gui.py`, `_t_mesh_ue.py`, `_t_gltf.py`, `_t_mesh_lang.py`, `_t_mesh_size.py`, `_t_mesh_formats.py` | 325 tests (all pass at 1.0.6); `_t_mesh_ue.py` runs `ue_import_mesh` against a stub `unreal` |
| `_dry_mesh_live.py` | dry run against the open editor - writes nothing; passed on 5.8.3 |

## 8. Known limits

* Formats: see section 12. No Draco, WebP or KTX inside glTF; one mesh per file
* slot assignment is by listing order — for a multi-material mesh, reorder the
  rows before importing if the order is wrong
* texture-set → mesh pairing is name based; a set that matches nothing is
  reported, not guessed at
* `.exr` / `.psd` / `.dds` / `.tx` inputs are reported, not converted — run
  them through Texture Converter first
* the dry run does not open a transaction: it reports, it does not reserve

## 9. glTF / GLB input (1.0.1)

The engine has the Interchange glTF translator but it is off
(`Interchange.FeatureFlags.Import.GLTF` = false), and that is a project-wide
setting, so `gltf_to_fbx.py` rewrites the file as FBX instead. Rules:

* textures come from the material, not from file names
* `metallicFactor` is applied: FAB ORMs have blue = 255 and rely on factor 0
* green direction comes from the TANGENT sign; FAB's glTF is DirectX despite
  the glTF spec saying OpenGL (checked against the height map)
* V is written as 1 - v, so never mix a glTF mesh with FAB's FBX-variant
  images: those are vertically flipped relative to the glTF ones
* same folder + same name: FBX wins over .gltf, .gltf over .glb
* slots are matched to instances by material name

Checked on FAB 13438: the converted FBX matches
`SM_Props_Common_ConcreteStairs_01` on bounds and 10,311 source triangles, and
a full import from glTF ran. How the textures look on it is still unverified.

## 10. Selection, language, defaults (1.0.2)

* The tick column decides what imports. An unticked set is not converted,
  staged or imported; unticking every set of a mesh skips the mesh. Multi-slot
  sets keep their table position, so unticking one can't slide another onto
  its slot. A rescan keeps ticks and hand-typed names.
* Language: Auto reads the Windows UI language; the choice is saved and applies
  live by rebuilding the window. Text is English-keyed through `mp.t`, so a
  missing entry shows English. `_t_mesh_lang.py` fails on an untranslated `t()`
  string. Asset names and paths are never translated; the editor log stays
  English on purpose.
* Default root KWC. `load_prefs` migrates old prefs once (`prefs_version`) from
  the old default only; a root picked by hand is kept.
* `STRUCTURAL` folders (Mesh, Textures, MI, BP, Prefabs...) are never categories,
  and no category is ever auto-picked: 1.0.1 picked the first folder and produced
  `Common/Mesh/Mesh`. With no category the name token is the root's own name,
  giving `SM_Props_KWC_*`.
* Triangle counts come from `get_static_mesh_description`. `get_num_triangles`
  on a Nanite mesh returns the fallback (8,574 for a 1,557,225-triangle mesh).
* Instances are verified after saving against `texture_parameter_values`. The
  getter falls back to the parent's default and the setter returns False even
  on success, so neither can be trusted. An 8K import lost its normal override
  on 2026-10-30, cause unknown; the same call worked afterwards. The fix re-wires
  and warns, but the first failure itself has not been reproduced.
* `unexpected_add` now holds disk paths: Perforce matched nothing for /Game paths.

## 11. The 4K limit (1.0.3)

Hong's rule: nothing over 4096 on the longest side is imported. It is scaled
down in `mesh_import.prepare`, and `prepare` then checks the staged files and
refuses the import if one is still over. Both sides stay multiples of 4.
The project rule's tip text says 2K, but its check only tests multiple-of-4,
so 4K passes it, and the tool no longer warns about 2K.

How each map is scaled (`scale_map`), all with an area filter, like a mip:

* colour: per band, in linear light, as UE builds mips. Alpha separately, since
  Pillow's RGBA resize premultiplies and would wipe colour under height-in-alpha
* normal: averaged as vectors, then renormalised
* height: stays 16-bit
* ORM / MRA / RMA / loose: shrunk BEFORE packing, so packed R is never resampled
* existing `_SRO` / `_MRO`: R can't be blended, because metal (180-255) and spec
  (115-140) would land in the gap. `_packed_red` gives each new pixel the band
  covering most of its area and averages only that band. G and B are plain.

## 12. Formats (1.0.4)

| format | route | notes |
|---|---|---|
| FBX | Unreal directly | textures paired by name |
| OBJ | Unreal directly | textures from the `.mtl` if it names any, else by name; up axis per row |
| glTF / GLB | `gltf_to_fbx` | no Blender needed |
| USD / USDA / USDC / USDZ, Alembic, STL, PLY, DAE, .blend | Blender, then the glTF route | needs Blender installed |
| .max .ma .mb .c4d .3ds .skp .ztl .zpr | refused, with the reason | export FBX from the DCC |

Why: UE's own glTF and USD importers are switched off in this project
(`Interchange.FeatureFlags.Import.GLTF/USD` false) - a project setting, left alone.
FBX and OBJ are on. Blender is looked for in Program Files, LocalAppData, Steam
and PATH, newest wins; prefs key `blender` overrides. It is never bundled. Its
`--factory-startup` cube is deleted before the import.

Measured, UE 5.8.3 + Blender 5.2.1:

* OBJ: 1 file unit = 1 cm, and OBJ Y lands on -Y, so a Y-up OBJ lies on its back.
  Import roll +90 stands it up. TCom's ruin scan is Z-up though (its preview and
  face normals agree), and rolling it laid it on its side. OBJ can't say which,
  so each OBJ row has an **up** box (Y default / Z).
* Interchange's OBJ import makes materials even when told not to; the importer
  deletes in-memory ones (never anything on disk) - `_drop_extras`.
* FAB usdz via Blender: same 10,311 triangles and bounds as the FBX. Its normal is
  the green-flipped twin of the glTF one, and Blender's tangents say OpenGL, so
  the flip gives the same DirectX result. Its ORM blue is already 0 (not metal).
* Big OBJs: `scan_obj` reads only the first and last 8 MB for `mtllib`/`usemtl`.
  Blender refuses files over 2 GB up front.
* `ue_import_mesh` accepts `/Temp/` roots, so live tests write in memory only.

## 13. Building

Fresh machine (Python 3.12 only): see `PICKUP.md`. In short, from `source/`:

```bat
build.bat            :: .venv + pinned requirements + all tests + dist\Mesh_Importer.exe
build.bat package    :: ... + release zip in outputs\
```

Verified 2026-10-30 from an unzipped package in an empty folder: new venv,
318/318 tests, exe self-test OK, release zip rebuilt.

`_make_package_mesh.py` works from the original workspace or from `source/`
(spec in `build/`, guides in `docs/`). It deletes nothing - overwrites in place
and builds in a fresh `%TEMP%\mesh_importer_pkg_*` folder left behind.
The package builds the exe from a scratch copy of `source/`, so a missing
file fails the build rather than the user's first run.
