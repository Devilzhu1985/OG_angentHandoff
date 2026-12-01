# Converting foreign texture sets (texture_convert)

**GUI: `dist\Texture_Converter.exe`** (source `texture_converter_gui.py`) —
drop zips/folders, edit names and subfolders per set, preview the four outputs,
convert to staging, then import into the **open** Unreal editor. Tests:
`_t_converter_gui.py` (59 checks, drives the real window headless).

### Talking to the open editor (`ue_bridge.py`)
- The project enables Python remote execution (`bRemoteExecution=True`,
  239.0.0.1:6766, bound 127.0.0.1). `ue_bridge` loads the engine's own
  `remote_execution.py` from the install — not vendored — and patches two
  stock bugs: replies split across TCP segments were rejected (it stopped at
  the first recv < 8 KB), and the command socket had no timeout.
- Results come back in a JSON file the editor writes, not over the socket.
- Frozen exe: `remote_execution.py` is loaded at run time, so its imports
  (`uuid`, `socket`, `logging`, `threading`) must be hiddenimports. The first
  build's `--selftest` caught `No module named 'uuid'`.
- Importing in the open editor is the fix for "headless save fails while the
  editor holds the file".

### Perforce: the editor p4-adds every new asset you save
`bSCCAutoAddNewFiles=True` in this project. **Every save of a new asset — in
the editor or a headless commandlet — runs `p4 add`.** The Concrete Stairs
imports (2026-10-23/26) were p4-added this way, and `delete_asset` on a
tracked file ran `p4 delete`; both landed in Hong's CL 253038 / 253085.
- The setting lives on `/Script/UnrealEd.Default__EditorLoadingSavingSettings`,
  native property name **`bSCCAutoAddNewFiles`**. The class isn't exposed to
  Python, and the snake_case name does not resolve.
- `ue_import_converted.run()` turns it off for the run (verifying it took),
  restores it afterwards, refuses to import if it can't, and reads back each
  saved asset's p4 state (`added` / `checked out` / `not tracked`).
- **Writable ≠ untracked**: files opened for add are writable too. Check
  `p4 opened` / `p4 fstat`; `C:\Program Files\Perforce\p4.exe` exists.

### Multiple people, project on any drive (v1.1.0)
Nothing is hardcoded to D:. `project_config.py` finds the project per user:
1. a running editor (remote execution reports `project_root` / `engine_root`),
2. UnrealGameSync's list — `%LOCALAPPDATA%\UnrealGameSync\UnrealGameSyncV2.ini`,
   `OpenProjects` / `LastProject` / `+RecentProjects` `LocalPath=`,
3. engines registered in `HKCU\Software\Epic Games\Unreal Engine\Builds`,
   with any `*.uproject` one level below.
Engine from a `.uproject`: `EngineAssociation ""` (this project) = source
build, so walk up until `<dir>\Engine\Binaries\Win64\UnrealEditor-Cmd.exe`
exists; a GUID/version is looked up in the registry. Choice is saved in
`%APPDATA%\TextureConverter\prefs.json`; staging defaults to
`%LOCALAPPDATA%\TextureConverter\staging`. Editors are matched on
**project folder**, not name — everyone's is `IMMO_Client`, and one person
can have `D:\OG2` and `D:\OG_5.8` open together.
- Discovery before any engine is known uses `remote_execution_fallback.py`
  (bundled copy of the engine's file); the engine's own copy wins once known.
- Only one remote-execution session at a time (`ue_bridge._SESSION` lock):
  two concurrent sessions fight over the ports and the loser silently sees no
  editors — that showed as "no editor open" with the editor running.

### Categories
Read from disk: first-level folders under the destination (default
`/Game/OG2/IMMOArts/Textures/S_Textures/Generic`) that contain assets — works
with the editor closed. Combobox (pick or type), "New..." button, per-set
Category column, "Category for checked sets". New ones are marked "(new)" and
created by the import. Typed names match existing casing (`brick` → `Brick`).
A category layout with no category refuses to convert — v1.0 silently fell
back to `Uncategorised`, and Hong's first real import landed there.

### The editor still p4-adds with `bSCCAutoAddNewFiles` off
Verified 2026-10-27: the setting read back False during the run and every
saved asset was still opened for add. Engine `.cpp` isn't in the install, so
the trigger isn't identified (candidates: `UEditorEngine::IsPackageValidForAutoAdding`
+ `DeferredFilesToAddToSourceControl`, or the ContentGatekeeper provider
wrapper). Workaround in the GUI: after import, files Perforce reports as
**opened for add** among the ones just created are reverted with
`p4 revert -k` (files kept). Never touches edits or existing depot files.
Needs `p4.exe` (P4V install). Port/user/workspace come from the project's
`Saved\Config\WindowsEditor\SourceControlSettings.ini`.

Tests: `_t_converter_gui.py` 90 checks, including a fake project on another
path with its own engine and categories.

### Material instances (v1.2.0)
- Parent `/Game/OG2/IMMOArts/Materials/02_MasterMaterials/M_Variation_Simple`,
  textures wired to `BaseColor Map` / `Normal Map` / `Surface map(...)`.
- **`MetalnessThreshold` = 0.2** on every new MI (Hong). Master default is 0.0;
  it feeds the SmoothStep in `MF_Metalness_Threshlod`. Set with
  `MaterialEditingLibrary.set_material_instance_scalar_parameter_value` and read
  back; `MI_SCALARS` in both the GUI and `ue_import_converted.py` (a test checks
  they agree).
- **MIs never go in the texture folder.** They go under a separate "Materials
  to" root the user picks, mirroring the texture subfolder:
  textures `.../S_Textures/Generic/Brick/Brick_RunningBond_01/`
  → MI `<mi_root>/Brick/Brick_RunningBond_01/MI_Brick_RunningBond_01`.
  The root isn't decided team-wide yet; each person picks it, it's saved to
  their prefs immediately and is the default next launch. Must be under
  `/Game/OG2/IMMOArts/` or `/Game/Developers/` and must not overlap the texture
  destination. Import refuses (and opens the picker) if it's unset.

### Busy editor ≠ no editor
Remote execution only answers while the editor's game thread is free; during a
Perforce burst it missed every ping for ~1 min. Rules now: search retries with a
longer wait (2.5 s then 8 s); a later empty search never overwrites an editor
already found; and before a headless import, if `UnrealEditor.exe` runs and
this project's `Saved/Logs/<name>.log` changed in the last 10 min, it refuses
instead of fighting the open editor for files.

### Fixed folder structure (v1.3.0)
Every set goes to `<Category>/<SetName>/` — textures under the destination,
the MI under the materials folder:
`.../S_Textures/Generic/Brick/Brick_RunningBond_Broken_01/T_..._D|_H|_N|_SRO`
`<mi_root>/Brick/Brick_RunningBond_Broken_01/MI_Brick_RunningBond_Broken_01`.
No layout choice, no "keep subfolders" toggle, no hand-edited folder — change
the category or the output name instead. Saved `layout`/`mirror` prefs are
ignored. Reason: v1.2 had saved `layout: flat` and dropped a set straight into
`S_Textures/Generic` and its MI into the bare MI root. The importer also
refuses (`require_category=True`) any set whose `rel_dir` isn't two levels.

## The CLI

For sets that come from **other projects** and use a different packing. The
tool reads them, splits/reorders/renames, and writes our set. Built for the two
brick sets from WeCom (2026-10-27), generalised with profiles.

Tool: bundled `scripts/lib/texture_convert.py` (old-PC master: `C:\Users\hot_seat_12\WorkBuddy\2026-09-14-19-58-59\texture_convert.py`)
Tests: `_t_convert.py` (50 checks, synthetic sets + one project ground truth)
UE step: `ue_import_converted.py` (reads the manifest; you pick the destination)

Run with the toolbuild python (has numpy + Pillow):
`C:/Users/hongczhu/.workbuddy/binaries/python/envs/toolbuild/Scripts/python.exe`

## What it writes

| Out | From | Notes |
|---|---|---|
| `T_<Name>_D` | colour RGB | alpha dropped. `--color-suffix C` if a folder uses `_C` |
| `T_<Name>_H` | colour alpha, or a separate height map | 8-bit L; 16-bit height stays 16-bit |
| `T_<Name>_N` | normal | byte copy when already plain RGB PNG; alpha dropped; green flipped only if OpenGL |
| `T_<Name>_SRO` | packed map / loose channels | R = spec+metal via `mro_packer.pack_channel` (studio bands), **G and B copied exactly** |

Plus `_mro_packer_backups.json` beside the SRO (same decode record as MRO Packer)
and, with `--manifest`, a JSON the UE importer reads.

## Profiles — the packed map's channel order

| Profile | R | G | B | Height |
|---|---|---|---|---|
| `mra` | metal | rough | AO | colour alpha |
| `orm` | AO | rough | metal | separate |
| `rma` | rough | metal | AO | separate |
| `sro` | spec | rough | AO | separate |

`--profile auto` (default) reads the packed map's suffix. **Verify the order
statistically before trusting a new source**: AO has a high mean, metal is ~0
for dielectrics, roughness sits mid-high.

## Layout and naming — user's choice

- `--layout per-set` (default) → `<out>/<Set>/`
- `--layout category/per-set --category Brick` → `<out>/Brick/<Set>/`
- `--layout flat` → everything in `<out>/`
- `--rename T_Old=T_New` (repeatable) — explicit name wins
- Two sources mapping to one output name is refused (exit 2)

In UE, `ue_import_converted.py` mirrors the staged subfolders under `DEST_ROOT`,
so choosing the layout here chooses the Content Browser structure. Set
`MIRROR_SUBFOLDERS = False` to flatten. `DEST_ROOT` must be under
`/Game/OG2/IMMOArts/Textures/`, `/Environments/` or `/Developers/`.

## Facts established on the brick sets

- **S_Textures/Generic** is the `_SRO` + `_H` tree (118 SRO, 86 H). The
  Environments/Texture tree is `_MRO`. The validator (`env_texture_rules.py`)
  covers `.../Environments/.*Texture.*` only — S isn't in its allowed letters,
  so **`_SRO` would fail there**; it's fine in S_Textures.
- Existing S_Textures SROs feed `M_Variation_Simple` with params
  `BaseColor Map` / `Normal Map` / `Surface map(R: Spec & Metalness ;G: Roughness ; B: AO)`
  — same as `MT_Props_SimpleVariation`.
- Dielectric R = **128** matches house data: `T_Concrete_Base_01_SRO` R is
  constant 127. Other reference SROs (`T_Brick_Wall_Red_01`, Ceramic) have R in
  the 141–179 guard band — they predate or ignore the studio bands; don't copy them.
- `M_Variation_Simple` scalar `MetalnessThreshold` default 0.0, feeding a
  SmoothStep in `MF_Metalness_Threshlod` (sic). Ramp edges not readable via Python.

## Normal handedness — the sign, settled

UE wants **DirectX (Y−)**. The detector correlates green with the height
gradient: rows grow downward, so on a bump's image-top face dh/drow > 0 and that
face points image-up. OpenGL stores it bright → **corr(G, +dh/drow) > 0 = OpenGL**;
negative = DirectX. Correlations under |0.2| are reported "not measurable" and
left alone — never guess on stylised normals.

Ground truth: of 187 S_Textures normals, **184 have Flip Green off** (stored
DirectX) and 3 on. `T_Brick_Wall_Red_01_N` is one of the 3 — its pixels are
OpenGL, and the detector correctly says `gl` for it. House rule: **bake DirectX,
import with flip_green off.** The brick sets came in DirectX (corr y −0.72).

I first had the fixture's sign backwards and the tests went red; checking
against a real project asset settled which side was wrong. Do that again for
any new convention question.

## UE import settings (`ue_import_converted.py`)

| Map | sRGB | Compression | Group |
|---|---|---|---|
| `_D` | on | TC_Default | World |
| `_H` | off | **TC_Grayscale** | World |
| `_N` | off | TC_Normalmap | WorldNormalMap, flip_green **off** |
| `_SRO` | off | TC_Masks | **WorldSpecular** (Hong, 10-27) |

`_H`: the reference brick uses TC_Alpha, which stores the value in A only, so a
material reading .R gets 0. Concrete's `_H` uses TC_Default + sRGB. No single
house setting exists; Grayscale is correct for a height read from R.

## Safety

- Zips are read in place — nothing extracted beside them.
- Every overwrite is backed up (mro_packer `make_backup`); dry run writes nothing.
- The metal-albedo gate runs before any write; `--albedo-warn-only` to override.
- UE step: dry run by default; checks out read-only assets, **never submits**.
- **Headless UE writes fail while the editor holds the file** — run inside the
  open editor, or close it first.
