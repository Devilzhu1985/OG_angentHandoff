# UE editor crash log (IMMO_Client, OG2IMMO UE 5.8 branch)

**Rule (Hong, 2026-11-19): every editor crash caused by our scripts gets an entry here, with cause and
the guard that prevents it. Read this file before writing any new in-editor module.**

Procedure after a bridge call ends with `connection dropped` / `NO EDITOR ANSWERING` / editor gone:
1. `python ~/.workbuddy/skills/og-texture-pipeline/scripts/check_last_crash.py` — lists crash folders in
   `D:/OG2/MMO/UE5/IMMO_Client/Saved/Crashes` newer than the last logged one, with the ErrorMessage, the
   last LogPython lines and the open/loading assets.
2. Decide: ours (our module was running / our action triggered it) or not (Hong's tool, engine noise).
3. Ours → add an entry below (date, symptom, cause, guard), fix the script, copy the guard into the
   skill's pipeline notes. Tell Hong what crashed and why. Never just retry the same call.
4. Not ours → note it in one line under "Not ours" so it isn't re-investigated.

`Ensure condition failed: NavRelevantElements.Find(...)` (NavigationObjectRepository.cpp:50) appears
as `_0000` in almost every session: non-fatal ensure, engine noise — ignore.

## Crashes caused by our scripts

### C1 — 2026-11-18 14:15 — reparenting an MI that has live MIDs
- Symptom: `Assertion failed: UniformExpressionCache.CachedUniformExpressionShaderMap ==
  Material.GetRenderingThreadShaderMap()` (ShaderBaseClasses.cpp:350),
  `RenderProxy=MID_MI_Prop_StreetLamp_Light_0 Material=M_Emissive_Lit_Simple`.
- Cause: og-material-swap write-back `set_material_instance_parent` on `MI_Prop_StreetLamp_Light` while the
  open map had BP lamps holding MIDs of it.
- Guard: write-back only with an empty level open (L_Login / L_Showcase_Map) + `check_world_clear.py`;
  batches of ~10. (og-material-swap step 7.)

### C2 — 2026-11-18 18:24 — parent set to None on an MI that is open / rendered
- Symptom: same UniformExpressionCache assertion, `RenderProxy=MaterialInstanceConstant_0
  Material=WorldGridMaterial`; MI editors for `MI_TypeC_Test768_P00(_TwoSided)` were open, meshes using
  them were in the open review map.
- Cause: `tc_refresh_mi.py` did `set_material_instance_parent(mi, None)` then back, to "re-link" a child
  whose new static permutation was still compiling (it only needed time, not a re-link).
- Guard: never set a parent to None / temporarily swap a parent on anything loaded. A grey/noise MI right
  after creation = shaders compiling → wait. `tc_refresh_mi.py` now only calls `update_material_instance`
  and refuses MIs that are used in the current world.

### C3 — 2026-11-18 21:12 — exporting a render target as PNG
- Symptom: `Assertion failed: SupportsTexture(Texture)` (EditorFactories.cpp:4698) inside
  `Exporter.run_asset_export_task` from `tc_export.py`.
- Cause: the texture list (from parent MIs of AI props, car-paint `MI_CarPaint_Mix_*`) contained
  `RT_Damage`, a TextureRenderTarget2D; `TextureExporterPNG` asserts on it instead of failing.
- Guard: `tc_export.py` checks the registry class and exports only `Texture2D` (render targets, cubes,
  2D arrays, media textures skipped and reported).

### C4 — 2026-11-19 14:07 — C3 again, from a parallel WorkBuddy session's texture export batch
- Symptom: `Assertion failed: SupportsTexture(Texture)` (EditorFactories.cpp:4698) in
  `Exporter.RunAssetExportTask`, after a long run of "Exporting Texture as png" + `CONV_DONE` markers
  (LastPackageLoading `T_Gen_Wall_10_N`). The og-pcg-kit session had made no editor call since 13:48.
- Cause: a second WorkBuddy session (Type C / texture conversion job) exported a texture list without
  the registry-class filter added after C3.
- Guard: any script that PNG-exports textures must filter to `Texture2D` first (copy the check from
  `tc_export.py`). Two sessions driving one editor at once is itself a risk: coordinate, one job at a time.

### C4 — 2026-11-19 14:07 — PNG export of T_OrangePeel_N (Texture2D!) — same assert as C3
- Symptom: `Assertion failed: SupportsTexture(Texture)` again, although tc_export already skipped non-Texture2D.
- Cause: `/Game/OG2/IMMOArts/MaterialLibrary/Vehicle/PCTemp/.../CarPaint/Textures/T_OrangePeel_N` (4K BC5, a car-paint
  parent texture) - a plain Texture2D that TextureExporterPNG cannot export (source format). C3 stopped at the same
  texture (RT_Damage came just before it), so C3 was most likely this texture too.
  Root cause in our code: `tc.py prep` exported every texture of every parent MI + master, incl. car-paint parents that are
  never baked.
- Guard: prep now exports only the texture params the bake reads (TEXKEYS of the MI's root, resolved MI -> parents ->
  master); tc_export has a DENY set (`T_OrangePeel_N`) and skips `/MaterialLibrary/Vehicle/`. If another Texture2D
  asserts: add it to DENY.

### C5 — 2026-11-23 14:16 — D3D12 descriptor heap exhausted while creating 25 MIs in one call
- Symptom: `Fatal error: Hit D3D12 device limits on descriptors when attempting to allocate larger descriptor heap
  of size 1000000` (D3D12BindlessDescriptors.cpp:274). LastPackageLoading `T_Common_Decale_RoadPatch_02_N`.
- Cause: `ue/decal_mesh/gym_make_mis.py` (mesh-decal gym) created MIs + loaded 3-4 textures each (2K-4K decal sets),
  25 per bridge call, while Hong had the World Partition mission map `WP_VS_Mission_KWC` / `LI_KWC_ArtBlockOut`
  open (editor ~64 GB). Every loaded texture + MI render resource takes bindless descriptors; the heap hit the device
  limit. 18 MIs had been saved; the editor also P4-added 36 sandbox files although auto-add was off (reverted -k).
- Guard: texture-heavy asset creation (MIs with many textures, texture imports) in batches of <= 8 per call,
  `unreal.SystemLibrary.collect_garbage()` between batches, and only with a light level open (L_Login or a sandbox
  level) - never on top of a WP map. After every sandbox save run `p4 revert -k <sandbox>/...`.

### C6 — 2026-11-27 17:04 — in-place reparent of MI_RubbleA with the review map open (world check said safe)
- Symptom: `Assertion failed: UniformExpressionCache.CachedUniformExpressionShaderMap == Material.GetRenderingThreadShaderMap()`
  (ShaderBaseClasses.cpp:350), `RenderProxy=MaterialInstanceConstant_8 Material=M_Variation_Simple`. Died on the FIRST
  entry of `writeback_originals.py` (MI_RubbleA checked out, not saved).
- Cause: wrote back from the sandbox review map after destroying the ORIG actors (`clear_review_originals.py`) and a
  passing `check_world_clear.py` 5 s later. Not enough: Hong had MI asset editors open on the original
  MI_RubbleA_DarknWet and on sandbox copies (preview scene + MI editor proxy keep render resources alive), and the destroyed
  actors' proxies / Nanite fallback and content-browser thumbnails can still hold the MIC's uniform cache.
- Guard: write-back ONLY from a freshly opened empty level (L_Login) with **no asset editors open**
  (`AssetEditorSubsystem.get_all_edited_assets()` must not contain a target or a child/copy of it; close them first).
  `check_world_clear.py` is necessary but not sufficient. Never "clean" a review map and write back in the same session.

### C7 — 2026-11-27 18:40 — SceneCapture with capture_source SCS_BASE_COLOR in L_HK_Map
- Symptom: `Assertion failed: bFinishCalled` (DecalRenderingShared.h:53). Ran right after og-material-swap
  `ue/capture_inplace.py` with `source="basecolor"` (SCS_BASE_COLOR, render_in_main_renderer=True), show-only list,
  on an Atrium actor inside the open WP map. The first call returned an all-black image; the next one(s) crashed.
- Cause: GBuffer-visualisation capture sources and the decal pass don't work together on this branch, at least with the
  main-renderer path and in a big map full of decals.
- Guard: only use SCS_FINAL_COLOR_LDR for captures. `capture_inplace.py` now refuses other sources. To match albedo,
  measure the textures offline, or use final colour plus an iteration (the tonemapper is not linear: about 0.4 response).

### C8 — 2026-11-29 20:05 — EditorActorSubsystem.duplicate_actor() on a Sequencer spawnable OBJECT TEMPLATE
- Symptom: EXCEPTION_ACCESS_VIOLATION reading 0x28 in UObjectBase::GetExternalPackage <- FLevelUtils::IsLevelLocked <-
  FDuplicateJob::DuplicateActorsToLevel <- UEditorActorSubsystem::DuplicateActor (Python).
- Cause: my script passed the spawnable's template actor (outer = the LevelSequence's MovieScene, not a level) to
  duplicate_actor. The duplicate path asks for the source actor's level -> null.
- Guard: never pass a sequence object template (binding.get_object_template()) to duplicate_actor / any level actor API.
  To make a level copy of a spawnable use Sequencer's own Convert to Possessable, or spawn_actor_from_class + copy
  properties. Earlier in the same session duplicate_actor on the *spawned instance* worked but the copy came out invisible
  (runtime appearance components of the LQTMass character were duplicated, not rebuilt).

### C9 — 2026-12-01 14:12 / 16:40 / 16:59 — `spatial_sample_count > 1` (Spatial 4) crashes on tick 0 after warm-up
- Symptom: `Assertion failed: State != D3D12_RESOURCE_STATE_COMMON` (`D3D12LegacyBarriers.cpp:339`,
  `FD3D12LegacyBarriersForContext::HandleResourceDiscardTransitions`) ~1.5 min after launching MRQ PIE
  (0 PNGs written; reproducible 3/3 times on `Spatial 4 + TSR`).
- Cause: Confirmed even on a brand-new Editor booted straight into `L_Login` with `-ExecCmds` verifying
  `d3d12.AllowDiscardResources = 0`, `BatchResourceBarriers = 0`, `DisableDiscardOfDepthResources = 1` from frame 0.
  All 128 warm-up frames succeed; crash fires on tick `[270]` during the 4 back-to-back deferred renders inside a
  single engine tick (`spatial_sample_count = 4`), whereas `spatial_sample_count = 1` (1 render/tick) completed
  7,482/7,482 frames with zero crashes.
- Guard: Do not use `spatial_sample_count > 1` on this UE 5.8.3 build without testing `r.RDG.TransientAllocator 0` first;
  use `spatial_sample_count = 1` + TSR (optionally higher `r.ScreenPercentage` for supersampling).

### C10 — 2026-12-03 16:12 — `build_from_static_mesh_descriptions(fast_build=True)` after `set_nanite_settings(..., True)` deletes unreleased `FRenderResource`
- Symptom: `Fatal error: A FRenderResource was deleted without being released first! [Resource=None, Owner=.../SM_KWC_TattooShop_StandLight_GooseneckSeg [LOD0]]` (`RenderResource.cpp:254`) inside `/Script/Engine.StaticMesh.BuildFromStaticMeshDescriptions`.
- Cause: `build_tatoo_assets.py` duplicated a Nanite StaticMesh, called `StaticMeshEditorSubsystem.set_nanite_settings(sm, ns, True)` (rebuilding live LOD0 render resources in the interactive Editor), and immediately called `sm.build_from_static_mesh_descriptions([desc], fast_build=True)` on the same mesh. `fast_build=True` replaces LOD0 without flushing/releasing the just-created `FRenderResource`.
- Guard: Never call `build_from_static_mesh_descriptions(..., fast_build=True)` after `set_nanite_settings(..., True)` in the interactive Editor. Either pass `fast_build=False` and apply `set_nanite_settings` *after* geometry build (or run pure StaticMesh creation in headless `UnrealEditor-Cmd.exe -SCCProvider=None -nullrhi`), or use `GeometryScript_AssetUtils.copy_mesh_to_static_mesh` which properly releases render resources.

### C11 — 2026-12-04 12:43 — Repeated `AutomationLibrary.take_high_res_screenshot` viewport resizes trigger D3D12 barrier assert under `LumenReflections`
- Symptom: `Assertion failed: State != D3D12_RESOURCE_STATE_COMMON` (`D3D12LegacyBarriers.cpp:339`, `FD3D12LegacyBarriersForContext::HandleResourceDiscardTransitions`, breadcrumb `LumenReflections / DiffuseIndirectAndAO`) right after saving the 4th 1024x1024 face (`face_ny.png`) in a 6-face CineCamera loop on `L_HK_Map`.
- Cause: Each `take_high_res_screenshot(1024, 1024, ...)` call resized the live viewport (`2185x1147` <-> `1024x1024`), repeatedly recreating NGX DLSS + Lumen render targets while `d3d12.AllowDiscardResources` was at default `1` (normal Editor launch without the MRQ `-ExecCmds` D3D12 barrier flags).
- Guard: Never run back-to-back `AutomationLibrary.take_high_res_screenshot` resizes on `L_HK_Map` in an Editor launched without `-ExecCmds="d3d12.AllowDiscardResources 0,d3d12.BatchResourceBarriers 0,d3d12.DisableDiscardOfDepthResources 1"`. For multi-face CineCamera cubemap captures, either launch with those D3D12 cvars (or use MRQ 6-frame Sequence / MRQ Panoramic pass with `enable_mrq.py` + `--restore` and `spatial_sample_count = 1`), and avoid calling `editor_set_viewport_realtime` (which throws a handled `RemoveRealtimeOverride` ensure).

### C12 — 2026-12-04 15:10 — `SaveLoadedAsset` loop hit Windows 10,000 User Object limit (Error 1158) in long-running Editor
- Symptom: `Assertion failed: 0 [WindowsWindow.cpp:393] Window Creation Failed (Error Code 1158). Current Process (Handles: 132008, GDI Objects: 36, User Objects: 10000), [UserObjectTrace] unaccounted=9980` inside `UEditorAssetLibrary::SaveLoadedAsset` -> `FFeedbackContextEditor::StartSlowTask` -> `FSlowTask::MakeDialog` -> `FSlateApplication::AddModalWindow` while saving `MI_Puddle_KWC_River_Source_01`.
- Cause: The long-running interactive Editor process had already accumulated ~9,980 unaccounted Win32 User Objects; calling `EditorAssetLibrary.save_loaded_asset()` per asset in a loop spawned a Slate modal progress window per save and pushed the process over Windows' hard 10,000 User Object cap.
- Guard: For pure texture/MI creation or asset promotion, run headless `UnrealEditor-Cmd.exe -SCCProvider=None -nullrhi` (creates zero Win32/Slate User Objects and cannot crash the interactive Editor). When saving inside the interactive Editor, batch with `EditorAssetLibrary.save_loaded_assets(assets)` (single call) instead of calling `save_loaded_asset()` inside a per-asset loop.

## General guards (from the above + earlier sessions)
- Don't modify (reparent, clear params, change static switches, delete) materials or textures that are
  loaded in the current world or open in an asset editor. Open an empty level first.
- Exporters/factories assert instead of returning False on unsupported classes AND some Texture2D source formats:/n  filter by registry class, export only what you need, keep a deny list.
- Script-triggered FBX import was crashy on this branch (earlier atlas-tool session): edit meshes with
  GeometryScript in the open editor instead; if FBX import is unavoidable, headless + sandbox only.
- Long single bridge calls (> ~10 min) die if the editor hitches: batch work (≤ 120 meshes / call).

## Near misses (no crash, rule broken)
- 2026-11-19 ~14:40: `open_sandbox_map.py` switched the editor from **L_HK_Map** (WP, Hong had it open) to a review map:
  its WP detection (`world.get_world_partition()` / external-actor listing) returned false. Guard: allow-list - switch only
  from L_Login or `/Game/Developers/hongczhu/` levels; everything else is refused and Hong switches.

## Not ours
- 2026-11-18 (all sessions): NavRelevantElements ensure — engine noise.
