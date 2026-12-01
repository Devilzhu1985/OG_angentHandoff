---
name: og-mesh-importer
description: Hong's Mesh Importer (v1.0.6) for ProjectOG / IMMO / LONG KONG (KWC) props, bundled as source with a headless CLI. Takes a folder, zip (FAB downloads, nested zips) or single mesh (FBX, OBJ, glTF/GLB, USD/USDZ, ABC, STL, PLY, DAE, .blend) plus its textures, pairs them, names them SM_/T_/MI_Props_KWC_*, converts foreign ORM/MRA sets to _SRO, caps textures at 4K, and imports into the open UE 5.8 editor with MIs on MT_Props_MS, Nanite on, never p4-adding or submitting. This skill should be used whenever meshes or downloaded assets need to go into the Unreal project, when Hong asks to "import this mesh/asset/zip", to dry-run or check what an import would create, or to fix, extend, rebuild or release the Mesh Importer tool itself.
agent_created: true
---

# OG Mesh Importer

The tool Hong uses to get mesh + texture sets into
`D:\OG2\MMO\UE5\IMMO_Client` (UE 5.8.3). Two ways to drive it:

- **Hong himself** uses the GUI exe (`Mesh_Importer_v1.0.6.exe`, release zip
  `Mesh_Importer_v1.0.6.zip` in the library folder "OG 美术工具"). On this machine
  (hongczhu PC) no exe is built yet: run `scripts/tool/build.bat` to make one, or run
  `scripts/tool/mesh_importer_gui.py` with the toolbuild python.
- **An agent** uses `scripts/mesh_import_cli.py`. It runs the same code path as the GUI
  (`mesh_import` → `ue_import_mesh` in the open editor) with the same defaults.

Everything is bundled. `scripts/tool/` is the complete 1.0.6 source, including tests,
`build.bat`, the PyInstaller spec and `docs/`. Run Python with the toolbuild interpreter
`C:/Users/hongczhu/.workbuddy/binaries/python/envs/toolbuild/Scripts/python.exe`
(3.12, numpy/Pillow/tkinter). From Git Bash, run `export MSYS_NO_PATHCONV=1` first,
otherwise `/Game/...` arguments get rewritten.

## Hard rules

1. **Never `p4 submit`.** Checking out existing assets is fine and the importer does it.
   **Never p4-add** new files. The importer switches off the editor's auto-add for the run,
   and the CLI `p4 revert -k`s anything the editor added anyway. Use `--p4-add` only if
   Hong explicitly asks.
2. **Dry run first, always.** Show Hong the dry-run list (every would create / would
   replace) and import with `--apply` only after he confirms.
3. Only write under `/Game/OG2/IMMOArts/` or `/Game/Developers/`. Never import headless
   while the editor has the project open. The CLI never imports headless.
4. **No texture above 4096.** Larger ones are scaled down automatically. Source files are
   never touched.
5. After an import, list every asset written and what is now checked out. Mention
   anything still marked for add.

## Workflow

```
python scripts/mesh_import_cli.py scan   "<folder|zip|mesh>" [...]      # no Unreal needed
python scripts/mesh_import_cli.py import "<...>" [row options]          # dry run in the open editor
python scripts/mesh_import_cli.py import "<...>" [row options] --apply  # real import, after Hong says yes
```

1. **Scan.** Each numbered row is one mesh, its texture sets and one MI per set. Check:
   - the proposed names;
   - the state of each texture set:
     - `copy` = an existing `_SRO`/`_MRO` kept as-is;
     - `convert` = a foreign ORM/MRA set converted to `_SRO`;
     - `scale to 4K` = the map is downsized;
   - notes, such as glTF normal direction or metallicFactor;
   - rows with no textures paired;
   - skipped files and the reasons given.
2. **Adjust the rows.**
   - `--only 1,3` / `--skip 2` choose which rows are imported.
   - `--name 1=SM_Props_KWC_Lamp_01` renames a mesh; its T_ and MI_ names follow.
   - `--up 2=Z` is for OBJ scans that land on their side (OBJ defaults to Y-up).
   - `--category X` / `--root /Game/...` change where assets land. The default root is
     `.../Environments/Props/KWC`, giving `Mesh/`, `Textures/` and `MI/` there.
3. **Dry run** and show Hong the lines.
4. **`--apply`**, then report the assets and the P4 state.

Other options: `--packed _MRO` (the project validator rejects `_SRO` names, `_MRO`
passes), `--color C`, `--per-set`, `--parent /Game/...`, `--no-mi`, `--no-assign`,
`--no-nanite`, `--no-combine`, `--collision`, `--lightmap-uvs`, `--scale`. The full list
is in the docstring at the top of `mesh_import_cli.py`.

The CLI stages into `%LOCALAPPDATA%\MeshImporter\staging_cli` (the GUI uses `staging`).
The last editor result is saved to `staging_cli\last_result.json`.

## Defaults (and why)

- **MI parent:** `/Game/OG2/IMMOArts/Materials/03_MaterialTemplates/GenericShaders/MT_Props_MS`,
  with every MI getting `MetalnessThreshold = 0.2`.
  - Until Nov 2026 the parent was `Props/MT_Props_SimpleVariation`. The TA moved it twice
    and then deleted it (changes 258450 → 258461 → 258748).
  - It re-pointed all 354 referencers to `MT_Props_MS`, which has the same chain
    (`→ M_Variation_Simple`), the same three texture parameters and is not virtual-textured.
  - Old saved paths are migrated automatically (prefs v3, `MOVED_PARENTS`), and the
    editor side swaps a missing old default for the new one.
  - `M_VT_Simple` is deliberately not offered: the TA switched every texture under it to
    VT streaming, and this tool does not enable VT.
  - If the dry run says `parent missing`, the templates have moved again. Find the new
    home (`p4 files .../MT_Props_*`, then check what the old MIs now use) before
    changing anything.
- **Texture parameters:** `BaseColor Map` ← `_D`, `Normal Map` ← `_N`,
  `Surface map(R: Spec & Metalness ;G: Roughness ; B: AO)` ← `_SRO`.
- **Texture settings:** `_D` Default/World/sRGB · `_N` NormalMap/WorldNormalMap ·
  `_H` Grayscale · `_SRO`/`_MRO` Masks/WorldSpecular.
- **Mesh import:** Nanite on, combine on, collision and lightmap UVs off, scale 1.0.
- **Rule checks** (warnings only): `SM_` prefix, ≤ 327,675 triangles, ≤ 12 material slots.

## Known issues (2026-11-19, calligraphy brush from S7)
- **FBX with `UCX_` hulls needs `--collision`.** UE 5.8 routes `FbxImportUI` through Interchange, and
  `auto_generate_collision=False` becomes "do not import collision": the UCX hulls land as **render
  geometry** (extra triangles + a `colMat` slot). With `--collision` the UCX hulls are used.
- **UCX must match the render mesh node name.** Maya exports from S7 have a root group with the
  *same* name as the mesh (`Root/GEO/LOD_0/<name>` + `Root/COLL/UCX_<name>_00`) and empty `LOD_1/2`
  groups; UE matches UCX to the wrong node. Fix on a staged copy in Blender: clear parents (keep
  transform), delete empties, apply transforms, name the mesh `SM_<x>` and hulls `UCX_SM_<x>_NN`, export
  FBX (-Z fwd, Y up, FBX_SCALE_UNITS, smooth OFF). Check bounds before/after (orientation unchanged).
- **Re-importing over an existing mesh keeps its old collision**, so a wrong first import leaves extra
  hulls. Clear them (`StaticMeshEditorSubsystem.remove_collisions`) before re-importing.
- The importer reports `32x32` for freshly created textures while they are still compiling — not a bug;
  probe afterwards (`og-texture-pipeline/scripts/ue_run.py probe_mesh`).
- Kit sheets from other projects can fail the metal-albedo gate on parts the mesh never uses. Measure the
  dark-metal texels inside the mesh's UV coverage; if ~0, run once with `check_albedo=False` (wrapper
  monkeypatching `mesh_import._pack_settings`) and tell Hong. A `_C`/`_D` alpha that is not opacity gets
  exported as an unused `_H` — strip it from the staged copy.
- **Putting an import into its own CL for Hong to submit** (only when he asks): `p4 change -o` for a NEW
  change lists every file of the *default* CL under `Files:` — cut the spec at `Description:` (as
  `og-type-c-atlas/scripts/tc.py` does) or `change -i` sweeps Hong's unrelated default-CL work into it
  (happened 2026-11-19, CL 266650, fixed with `reopen -c default`). Then `p4 add -c <cl>` the files and
  check `p4 opened -c <cl>` lists only them. Never submit.

## Formats

| input | route |
|---|---|
| FBX | direct |
| OBJ | direct, textures from `.mtl`; per-row up axis |
| glTF / GLB | own converter to ASCII FBX; green channel from the tangents, metallicFactor honoured |
| USD/USDZ, ABC, STL, PLY, DAE, .blend | Blender 5.2 in the background → glTF → FBX |
| .max .ma .mb .c4d .ztl | refused, with a message asking for an FBX export |

When one asset ships in several formats, the best one is picked (FBX first). Zips can be
nested up to 3 deep and are protected against zip-slip.

## Changing the tool

1. On the old PC the **master** copy lived in `C:\Users\hot_seat_12\WorkBuddy\2026-09-14-19-58-59`.
   On this machine (hongczhu PC) there is no separate master: `scripts/tool/` here is
   the working copy - edit it directly, or copy it to a workspace first and copy back. Version constants: `APP_VERSION` (gui), `TOOL_VERSION` (mesh_import),
   `VERSION` (ue_import_mesh).
2. Run all 7 test files (`_t_mesh*.py`, `_t_gltf.py`; 325 checks at 1.0.6). Every new UI
   string needs a Chinese entry in `mesh_i18n.py`, or `_t_mesh_lang.py` fails.
3. Add the user guides `outputs/smartpage/模型导入工具使用说明（v<ver>）.md` and
   `Mesh_Importer_Guide_v<ver>_EN.md`, then update `HANDOFF_MeshImporter.md` and `PICKUP.md`.
4. Run `python _make_package_mesh.py`. It builds the exe from a clean copy of the source
   and writes `outputs/Mesh_Importer_v<ver>.zip`. Copy the exe to
   `dist/Mesh_Importer_v<ver>.exe` beside the old ones: Hong keeps the old exe open, and
   nothing may be deleted.
5. Run `Mesh_Importer_v<ver>.exe --selftest <file>`.
6. Re-copy `outputs/Mesh_Importer_v<ver>/source/*` into this skill's `scripts/tool/`
   (skip its `skill/` folder) and update the version numbers in this file.

On another machine: `scripts/tool/build.bat` sets up the environment, runs the tests and
builds the exe. See `scripts/tool/PICKUP.md`.

## References

- `scripts/tool/docs/HANDOFF_MeshImporter.md`: full design, covering pairing, naming,
  the 4K maths, formats, P4 handling and known limits
- `scripts/tool/PICKUP.md`: carrying on on a new machine, plus open items
- `scripts/tool/docs/使用说明.md`, `scripts/tool/docs/README_EN.md`: user guides,
  matching the GUI
- Texture conventions, SRO repair and editor probes are in the sibling skill
  `og-texture-pipeline`. To inspect what an import produced, use
  `og-texture-pipeline/scripts/ue_run.py probe_mesh`.
