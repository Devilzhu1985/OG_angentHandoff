---
name: og2-unreal-asset-import
description: Import unknown OBJ asset packages into an Unreal Engine 5.8 OG2 project: inspect geometry and texture sheets, classify objects, preserve source files, apply OG2 asset names and folder mapping, pack metallic/roughness/AO textures into MRO, repair OBJ material links, import through Unreal Python, and verify the resulting assets.
description_zh: OG2 Unreal 资产导入
description_en: OG2 Unreal asset import
disable: false
agent_created: true
---

# og2-unreal-asset-import

## When to use
Use when the user gives an Unreal project and a folder of unknown OBJ/MTL/texture packages and asks to identify, rename, organize, texture-pack, and import them according to the OG2 asset specification.

## Steps
1. Read the OG2 naming/folder specification and inventory the source folder plus the target project. Never modify the source package during inventory.
2. Parse OBJ metadata and bounds; inspect texture sheets and create a neutral geometry preview when the object identity is not obvious. Make a best-effort classification, then ask the user to confirm the proposed class/name before copying.
3. Preserve source files. Stage renamed copies under the project's `Raw/OG2/IMMOArts/Environments/<category>/<asset>/Mesh` and `Textures` mirror (NOT inside `Content/`); `Content/OG2/...` should end up containing only `.uasset` files.
4. Use OG2 names such as `SM_Props_Vehicle_Car_01_A`, `SM_Fol_Tree_..._01_A`, `T_..._D`, `T_..._N`, and `T_..._MRO`. For MRO, pack R=metallic, G=roughness, B=white AO fallback unless a real AO map is provided.
5. Rewrite the copied OBJ's `mtllib`, object, and material references so the sidecar MTL points at the staged texture names.
6. Enable Unreal's PythonScriptPlugin if needed and run `UnrealEditor-Cmd.exe <project.uproject> -ExecutePythonScript=<script> -unattended -nop4 -nosplash -NullRHI -NoSound`.
7. Import textures first and meshes second with `unreal.AssetImportTask` (absolute Raw paths), then save the resulting asset directories and write a JSON import report.
8. Verify imported asset paths, imported object counts, errors, texture dimensions, and the existence of mesh/material/texture assets. Confirm reimport sources point at Raw via `asset_import_data.extract_filenames()`.
9. Inspect the report for OBJ importer side effects. In this workflow, importing an OBJ can create `TEX_T_...` duplicate texture assets in the destination folder when the same textures were pre-imported; delete them, then rebuild the imported material's graph to reference the canonical Textures assets.

## Pitfalls
- OBJ files can be very large; do not load the full text into model context. Stream-parse counts, bounds, material names, and a sparse face sample.
- Texture sheets do not prove the object class by themselves. Use geometry, UV/material clues, and visual evidence; state uncertainty. If the user corrects a classification, re-stage the whole package under the new category folder and delete the misclassified output rather than only renaming labels.
- Do not overwrite existing `.uasset` files or source files. Fail safely on collisions.
- Unreal's OBJ importer may place imported assets in the parent destination folder and may generate `TEX_`-prefixed duplicates when a texture with the same name already exists. Always inspect the report and Content tree after import.
- Verify that imported materials reference the intended packed textures, not stale duplicate assets.
- Windows paths in Python strings break naive `rsplit('/')` joining; normalize to forward slashes before deriving asset names from filesystem paths.
- Material rebuilding: `Material.get_editor_property("expressions")` is protected (verified on 5.4, re-confirm on 5.8); use `unreal.MaterialEditingLibrary` instead. `MaterialExpressionComponentMask` channel flags must be set through `set_editor_properties({"R": .., "G": .., "B": .., "A": ..})`; direct attribute assignment (`mask.r`) raises AttributeError.
- Scale correction is easiest at the OBJ level: rewrite vertex coordinates by a uniform factor during staging, then re-import; verify final size with `mesh.get_bounds()` (box_extent * 2).
- OBJ imports produce `InterchangeAssetImportData` (observed on 5.4, re-confirm on 5.8) whose Python API has no `update_filename_only`; `source_data` (AssetImportInfo) is not property-exposed, so reimport paths cannot be patched in place. If raw files are moved after import, re-run `AssetImportTask` with `replace_existing=True` from the new Raw location to fix the metadata, then repeat TEX_ cleanup and material rebuild.
- Keep raw source files (OBJ/MTL/PNG) out of `Content/` entirely (project-root `Raw/` mirror) so the Content tree contains only `.uasset` files and cook/packaging stays clean.

## Scale reference
- Trees: pick a plausible species height (for example 8.0 m) and scale uniformly from the longest vertical axis.
- Cars: normalize length to about 4.5 m (typical sedan); width and height then follow proportionally.

## Verification
- Confirm originals remain unchanged in the source folder.
- Confirm the OG2 output tree contains renamed mesh/MTL files, packed textures, and Unreal `.uasset` files.
- Confirm the Unreal report has the expected asset count and zero import errors.
- Confirm the final Unreal asset paths match the OG2 category folders and naming prefixes.
- Confirm mesh bounds match the intended real-world scale from `get_bounds()`.
- Present the geometry preview and import report to the user, and clearly call out any unresolved importer cleanup.
