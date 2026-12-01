# Safety rules (OG / IMMO_Client)

- Project `D:\OG2\MMO\UE5\IMMO_Client` (UE 5.8.3 OG2IMMO branch). P4 `og2-usproxy.ces.qq.com:8666`, user `hongczhu`,
  client `hongczhu_HONGCZHU-PC2_OG2IMMO`, `C:\Program Files\Perforce\p4.exe`. CampDraft content is a separate depot
  (`//CampDraft/Develop/...`): use depot paths for it in `p4 reopen`.
- **Never `p4 submit`**, never revert other people's work. A checkout (`p4 edit`) is only for step 7, via the editor
  (`unreal.SourceControl.check_out_file`), always into a named pending CL.
- The editor marks new or saved sandbox assets for add even with `bSCCAutoAddNewFiles` off: after every sandbox
  write, run `p4 revert -k "D:/OG2/MMO/UE5/IMMO_Client/Content/Developers/hongczhu/<Job>/..."` (keeps the files).
- Hong usually has his own files open in default (e.g. BlackJiao external actors). Never touch them; filter them
  out when listing.
- Old revisions or head files to inspect: `p4 print -o Content/Developers/hongczhu/_wb_probe_tmp/...`, make writable,
  probe with `folder=`, then delete with og-texture-pipeline `delete_scratch`.
- Do not delete user files with shell bulk deletes (Hong denied one). Write new files with a suffix instead
  (`_v2`), e.g. when a CSV is locked by Excel.

## Editor / crash rules

- Never switch away from a World Partition map by script (`new_level` / `load_level` crashes). Create maps with
  `ue/create_review_map.py` (it doesn't open them); Hong opens them.
- Scripts that spawn into a map refuse unless the current world is the expected map.
- **In-place reparent of a MIC that has live MIDs in the open world crashes the editor** → step 7 runs with an
  empty level open, in batches.
- Keep each bridge call under the timeout (one batch per call). A dropped connection = assume crash; check
  `Saved/Crashes`.

## Verified API quirks on this branch

- `MaterialEditingLibrary.set_material_instance_*_parameter_value` returns False even when the value is applied:
  verify by reading back (`probe_mi_full.py`).
- `get_used_textures` only accepts a UMaterial, not an MI.
- `AssetData` has no `tags_and_values` in Python: use `AssetRegistryHelpers.get_tag_value`. The registry `Parent` tag
  works for MICs.
- The material graph is readable with `get_material_expressions` / `get_material_function_expressions` +
  `get_inputs_for_material_*expression` (`probe_graph.py`).
- Level-instance actors: `GameplayStatics.get_all_actors_of_class(world, Actor)`. Their levels are named
  `/Temp/<world>_LevelInstance_<hash>_0`. `EditorActorSubsystem.get_all_level_actors` returns the persistent level only.
- SceneCapture2D: `show_only_actor_components()` (setting `show_only_actors` fails). EyeAdaptation is reproduced, so the
  old exposure-relative master stays exposure-invariant in captures. `unreal.Rotator(roll, pitch, yaw)`.
- `r.Nanite` changes only apply after an editor tick (separate bridge call).
