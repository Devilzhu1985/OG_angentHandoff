# The three tools Hong uses (built in WorkBuddy)

Tool workspace (old PC; on this machine use the bundled `scripts/lib/` source):
`C:\Users\hot_seat_12\WorkBuddy\2026-09-14-19-58-59`
(source, tests, build specs, handoffs, `dist\` exes). Build python:
`C:/Users/hongczhu/.workbuddy/binaries/python/envs/toolbuild/Scripts/python.exe`.
Hong keeps exes open - build a versioned exe beside the running one, never
delete the old one (the sandbox delete guard blocks it; rename instead).

| tool | version | what | exe | docs |
|---|---|---|---|---|
| **MRO Packer** | 1.10.0 | pack spec/metal into R of an MRO; build MRO from loose maps; metal-albedo gate | `dist\MRO_Packer.exe` (GUI, Pack/Build), `dist\MRO_Packer_CLI.exe` | `MRO_Packer_README.md`, this skill's `cli-reference.md`, `packing-spec.md` |
| **Texture Converter** | 1.4.1 | foreign sets (MRA/ORM/RMA, height in alpha) → `_D/_H/_N/_SRO`, optional UE import + MI into `S_Textures/Generic` | `dist\Texture_Converter.exe`; CLI `texture_convert.py` | `HANDOFF_TextureConverter.md`, `foreign-set-conversion.md` |
| **Mesh Importer** | 1.0.6 (own skill: `og-mesh-importer`) | mesh + textures → UE: pairing, naming `SM_/T_/MI_Props_KWC_*`, MI on `GenericShaders/MT_Props_MS`, Nanite, 4K cap | `dist\Mesh_Importer_v1.0.6.exe`; release `outputs\Mesh_Importer_v1.0.6.zip` | `HANDOFF_MeshImporter.md`, `PICKUP.md` |

Shared modules (copies bundled in `scripts/lib/`): `mro_packer.py` (packing
maths + classifier), `texture_convert.py` (roles/profiles), `ue_bridge.py`
(remote execution), `project_config.py` (project/engine detection, P4
settings, `p4 revert -k`), `remote_execution_fallback.py`. The workspace copy
is the master; if it is newer, re-copy (compare `APP_VERSION` / `TOOL_VERSION`).

## Mesh Importer essentials

- Inputs: FBX, OBJ (+.mtl; per-row up axis Y/Z), glTF/GLB (own converter,
  green direction from tangents, metallicFactor honoured), USD/USDZ/ABC/STL/
  PLY/DAE/.blend via Blender 5.2 background → glTF. DCC sources refused.
- Default root `/Game/OG2/IMMOArts/Environments/Props/KWC`, folders
  `Mesh/Textures/MI`, names `SM_Props_KWC_<Name>_01`.
- Textures > 4096 scaled to 4K; MI `MetalnessThreshold = 0.2`; MI verified after
  save and re-wired if a parameter got lost.
- Auto-add off per run; new files not added; `/Temp/` roots allowed for
  in-memory live tests.
- Prefs `%APPDATA%\MeshImporter\prefs.json`; UI EN/中文 (auto from Windows).
- Rebuild: `source\build.bat` (venv + pinned reqs + 318 tests + exe),
  `build.bat package` → release zip. 325 tests at 1.0.6.

## Texture Converter essentials

- Destination `S_Textures/Generic`, outputs `_SRO` + `_H`; MIs in a separate
  folder Hong picks; `MetalnessThreshold = 0.2`; SRO → WorldSpecular.
- Normal handedness decided by correlation with the height map / tangents.
