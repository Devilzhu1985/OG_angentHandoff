# Driving the open Unreal editor (remote execution) + Perforce rules

## The rules (Hong, mandatory)

- **Never `p4 submit`.** Ever, on any changelist. Submitting is Hong's.
- **Checkout (`p4 edit`) is allowed** - do it inside the editor
  (`unreal.SourceControl.check_out_file`), so it happens in Hong's P4 session.
- **No `p4 add`** of new files, no deletes of depot files, no reverting other
  people's work, unless asked.
- **The editor auto-adds every new asset it saves** (`bSCCAutoAddNewFiles` on
  the CDO `/Script/UnrealEd.Default__EditorLoadingSavingSettings`; the
  Python-style name does not resolve). Turn it off for the run and restore it
  after - every module in `scripts/ue/` that writes does this. If something is
  still marked for add, undo with `p4 revert -k <disk path>` (keeps the file).
  P4 knows disk paths, not `/Game` paths.
- `delete_asset` on a tracked file runs `p4 delete`. Writable ≠ untracked.
- After any checkout, tell Hong exactly which files are now open.
- Never import headless while the editor has the project open.

Read-only P4 from the shell is fine (`fstat`, `filelog`, `opened`, `describe`,
`where`, and `print -o` into an untracked scratch folder). `p4.exe` is not on
PATH: `C:\Program Files\Perforce\p4.exe`. Server/user/workspace come from the
editor's `Saved\Config\WindowsEditor\SourceControlSettings.ini`
(`project_config.p4_settings`); Hong's: `og-p41.lightspeed.la:8666`,
`hongczhu`, `Hongczhu_hot_seat_12_IMMO` (old PC - the workspace name on this machine
may differ; always read it from `SourceControlSettings.ini`). Change descriptions with Chinese text
print `No Translation for parameter 'data'` on stderr - harmless.

## Project

- `D:\OG2\MMO\UE5\IMMO_Client\IMMO_Client.uproject` (UE 5.8.3), engine `D:\OG2\MMO\UE5`.
- Remote execution is on (`DefaultEngine.ini` `bRemoteExecution=True`,
  multicast 239.0.0.1:6766, local machine only).
- Hong's editor is usually open. A busy editor (shader compile, P4 dialog)
  simply doesn't answer for a while - wait and retry, don't fall back to
  headless.

## Running code in the editor

```
python scripts/ue_run.py <module> '<json params>'
```

`<module>` = a name from `scripts/ue/` or a path to any `.py` with
`run(result_file=None, **params)` that returns a dict and writes it as JSON to
`result_file`. Convention for the dict: `ok`, `lines` (log), `assets`,
`unexpected_add` (disk paths). From another script: `import ue_run;
ue_run.run("probe_mesh", {...})`.

| module | does | writes? |
|---|---|---|
| `probe_mesh` | mesh slots → MI → parent, scalars, vectors, textures (settings, source file, VT, LOD bias) + PNG export of every texture | no |
| `probe_assets` | list of assets and/or a folder: MI params or texture settings + PNG export | no |
| `fix_texture_pixels` | replace a texture's pixels in place from a file, keep all settings, verify; **dry run by default** | p4 edit + save |
| `export_mesh_fbx` | StaticMesh asset → FBX on disk (local space, no textures) | file only |
| `export_skeletal_mesh_fbx` | SkeletalMesh asset → FBX on disk (skeleton + base LOD + materials; no animations or textures) | file only |
| `delete_scratch` | delete `/Game/Developers/*/_wb_probe_tmp` only | untracked only |

Python: use `C:/Users/hongczhu/.workbuddy/binaries/python/envs/toolbuild/Scripts/python.exe`
(3.12 with numpy, Pillow, tkinter). The default WorkBuddy python has no tkinter,
and `mro_packer.py` imports tkinter at top level.

## Gotchas

- **Git Bash rewrites `/Game/...` arguments** to
  `C:/Program Files/Git/Game/...`, and `load_asset` then fails silently
  (looks like "mesh not loaded"). `export MSYS_NO_PATHCONV=1`. `ue_run.py`
  undoes it for positional args; JSON params are not affected.
- `unreal.load_asset` wants the package or object path; both
  `/Game/A/SM_x` and `/Game/A/SM_x.SM_x` work.
- Read MI parameter names off the **parent**: a fresh instance lists only what
  it overrides.
- Texture source pixels: `AssetExportTask` + `TextureExporterPNG` exports the
  stored source, i.e. exactly what was imported - use it to measure channels.
- Old depot revisions of a `.uasset`: `p4 print -q -o <Content>/Developers/<user>/_wb_probe_tmp/<name>_r<N>/<name>.uasset <depot>#N`,
  make it writable, `scan_paths_synchronous`, load, export, then
  `delete_scratch`. The scratch folder is never added; delete it in the editor
  (not from the shell) so the registry forgets it.
- A pasted actor (`Begin Map ... Begin Actor ... StaticMesh="..."`) - the mesh
  asset is the `StaticMesh=` value; `OverrideMaterials(n)` are per-actor and are
  not part of the mesh / FBX. Export lands in `D:\WorkFiles\OG\Exports` by habit.
