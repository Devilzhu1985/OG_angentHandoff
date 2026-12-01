# Mesh Importer v1.0.6 — User Guide

Imports **meshes + textures** into Unreal in one go: pairs them, names them to the
project convention, builds Material Instances (MI) and assigns them to the mesh.
Separate program from the Texture Converter.

- Unzip and double-click `Mesh_Importer.exe` — no Python needed.
- **Language** (top right): Auto (follows Windows) / English / 中文. Switches live and is remembered.

---

## 1. Before you start

| Item | Notes |
|---|---|
| Unreal editor | **Open the project first.** The tool imports through your running editor. |
| Project | Found automatically; otherwise **Browse...** to the `.uproject`. Editor status is in the top bar — **Refresh** if it looks wrong. |
| Perforce | Existing assets are checked out automatically. New files are **not** p4-added by default, and nothing is **ever** submitted. |
| Blender (optional) | Only for USD / USDZ / ABC / STL / PLY / DAE / .blend. Found automatically. |

---

## 2. Workflow

Layout, top to bottom: top bar → **1. What to import** | **2. Where it goes** → **3. Material** → **4. Sets** → log → buttons.

### 1. What to import
- **Folder...** or **Zip/Mesh...**, or just **drag** a folder / zip / mesh onto the window.
- Sub-folders and zips inside zips (3 levels) are fine.

| Format | Handling |
|---|---|
| **FBX** | Imported directly |
| **OBJ** | Imported directly; textures found via the .mtl if present |
| **glTF / GLB** (incl. FAB gltf zips) | Converted automatically; textures from the glTF materials |
| **USD / USDZ, Alembic, STL, PLY, DAE, .blend** | Converted through Blender automatically |
| .max / .ma / .mb / .c4d / .ztl | Not supported — export FBX |

When one asset ships in several formats, the best one is picked (FBX first) — no duplicates.

### 2. Where it goes
| Field | Notes |
|---|---|
| Root | Default `/Game/OG2/IMMOArts/Environments/Props/KWC`. Switchable, remembered. |
| Category | Empty by default (= directly under Root). Pick one or **New...**. Mesh/Textures/MI are never treated as categories. |
| per-set folder | One sub-folder per set (off by default, matches the project). |
| Folders | mesh / tex / MI sub-folder names: `Mesh` / `Textures` / `MI`. |
| Naming | type (Props), no. (01), packed suffix (`_SRO`/`_MRO`), colour suffix (`D`/`C`). |

The final path is shown next to the heading, e.g. `→ …/KWC/{Mesh, Textures, MI}`.

### 3. Material
- Parent defaults to `GenericShaders/MT_Props_MS` (the TA deleted `Props/MT_Props_SimpleVariation` in Nov 2026 and moved its users there; saved old paths are migrated automatically). Paste another `/Game/...` path and click **Remember** to keep it in the list.
- Every MI gets `MetalnessThreshold = 0.2`.
- Options: make MIs (on), assign to slots (on), **Nanite (on)**, combine (on), collision / lightmap UVs (off), p4 add (off, not recommended), scale 1.0.

### 4. Sets — pick, check, rename
- One row = one mesh + one texture set + one MI.
- **The ☑/☐ column decides what gets imported.** Click to toggle; **All** / **None** or the column heading for bulk. Unticked rows are neither converted nor imported.
- **Hover a row** for the full detail (source files, each texture, target paths, warnings).
- `= mesh` means "same as the mesh name", shortened.
- state: `copy` = used as-is; `convert` = foreign packing (ORM/MRA…) converted; `scale to 4K` = will be downsized.
- Select a row to edit its `SM_` / `T_` / `MI_` names → **Apply**; **Reset names** restores auto-naming.
- **OBJ "up"**: OBJ doesn't store its up axis. Default Y; if the mesh lands on its side (common for scans), set the row to Z and import again.

### 5. Import
1. **Dry run** — lists every would create / would replace in the log, **writes nothing**.
2. **Import into Unreal** — asks for confirmation once more.
3. The log lists every asset written plus the P4 status.

---

## 3. Naming (automatic)

Root KWC, no category, `CounterKiosk.fbx`:

| Type | Name | Folder |
|---|---|---|
| Mesh | `SM_Props_KWC_CounterKiosk_01` | `…/KWC/Mesh` |
| Textures | `T_Props_KWC_CounterKiosk_01_D / _N / _SRO` | `…/KWC/Textures` |
| MI | `MI_Props_KWC_CounterKiosk_01` | `…/KWC/MI` |

- The middle token is the category, or the root's last folder when no category is set.
- A mesh name that already ends in a number (`Chopsticks_02`) keeps it.
- Several texture sets on one mesh get `_A` / `_B`… and are assigned by slot name or row order.

## 4. Textures

| Suffix | Use | Compression | Group | sRGB |
|---|---|---|---|---|
| `_D` / `_C` | colour | Default | World | on |
| `_N` | normal | NormalMap | WorldNormalMap | off |
| `_H` | height | Grayscale | World | off |
| `_SRO` / `_MRO` | packed (R spec+metal / G rough / B AO) | Masks | WorldSpecular | off |

- Existing `_SRO`/`_MRO` are copied untouched. Foreign `_ORM/_ARM/_MRA/_RMA` or loose R/AO/M maps are converted to `_SRO` (same maths as the Texture Converter).
- `.exr` / `.psd` / `.dds` → run them through the Texture Converter first.
- Project naming check only accepts `_` + DANMROHET letters: `_SRO` warns, `_MRO` doesn't. Switch packed to `_MRO` to silence it.

## 5. 4K limit (enforced)
Nothing is imported above 4096 px. Larger textures are scaled down to 4K (aspect kept; colour in linear light, normals renormalised, packed channels separately). Source files are never touched.

## 6. Checks (warn only)
`SM_` prefix · ≤ 327k triangles (ignore for Nanite) · ≤ 12 material slots.

## 7. Perforce
Existing assets → `p4 edit`. New assets → not added (editor's auto-add is switched off during the run and restored; anything it adds anyway is undone with `p4 revert -k`, files stay on disk). **Never submits.**

## 8. Troubleshooting

| Symptom | Fix |
|---|---|
| `editor: not found` | Editor busy (shaders / P4). Wait, then **Refresh**. |
| Textures not paired | Texture names must start with the mesh name (≥ 4 chars in common). The log says why. |
| OBJ lying on its side | Set the row's "up" to Z and re-import (overwrites). |
| "needs Blender" | Install Blender, or export FBX from your DCC. |
| `not wired: …` | Parent material lacks that parameter — change parent or wire by hand. |

Settings: `%APPDATA%\MeshImporter\prefs.json` · temp: `%LOCALAPPDATA%\MeshImporter\staging` · developer notes: `HANDOFF_MeshImporter.md`.
