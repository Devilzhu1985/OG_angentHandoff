# PICKUP — continuing Mesh Importer on another machine

Read this first. It is the "where was I" file: what the tool is, how to get it
building on a fresh PC, the rules it must keep, and what is still open.
Design detail lives in `HANDOFF_MeshImporter.md`; user docs in `使用说明.md` /
`README_EN.md`.

State at packaging: **v1.0.6, 2026-11-18, 325 tests passing**, exe self-test OK.

---

## 1. Just use it

Copy `Mesh_Importer.exe` anywhere and run it. No Python needed. It finds the
Unreal project itself (or *Browse...* to the `.uproject`) and imports through the
editor you already have open.

On a new PC check once:
- the UE project has Python remote execution on — `DefaultEngine.ini`
  `bRemoteExecution=True` (OG's IMMO_Client already does; local machine only,
  multicast 239.0.0.1:6766). Without it the tool shows *editor: not found*.
- Blender (any 4.x/5.x, default install path) only if you want USD / ABC / STL /
  PLY / DAE / .blend. FBX / OBJ / glTF need nothing.
- Settings are per machine: `%APPDATA%\MeshImporter\prefs.json` (roots, parents,
  language). Copy it over if you want the same remembered lists.

## 2. Develop it

Everything is in `source/` — it is self-contained (all 318 tests pass from an
isolated copy, no files from the original workspace needed).

```bat
cd source
build.bat            :: makes .venv, installs requirements, runs all tests, builds dist\Mesh_Importer.exe
build.bat package    :: same, then the full release zip in outputs\Mesh_Importer_v<ver>.zip
```

Needs **Python 3.12 for Windows** (python.org, with tcl/tk). `build.bat` uses
`py -3.12`, else `python`, or whatever `set PY=...` points at. Pinned versions in
`requirements.txt` (Pillow 12.3.0, numpy 2.5.3, tkinterdnd2 0.6.3,
PyInstaller 6.22.3).

| path in `source/` | what |
|---|---|
| `mesh_importer_gui.py` | the window; `APP_VERSION` lives here and names the release |
| `mesh_import.py` | discovery, pairing, naming, 4K scaling, staging, manifest |
| `ue_import_mesh.py` | runs **inside Unreal** (shipped as a data file, loaded by path) |
| `mesh_formats.py`, `gltf_to_fbx.py`, `blender_export.py` | format routes; glTF converter; Blender-side script |
| `ue_bridge.py`, `project_config.py` | remote execution, project detection, P4 read/revert (shared with Texture Converter) |
| `texture_convert.py`, `mro_packer.py` | texture roles + packing maths (shared with Texture Converter) |
| `mesh_i18n.py`, `i18n_zh.py` | Chinese strings; every `t("...")` needs an entry or `_t_mesh_lang.py` fails |
| `_t_*.py` | tests — plain scripts, each prints `N passed, 0 failed` |
| `_dry_mesh_live.py` | dry run against the open editor, writes nothing |
| `_shot_mesh.py` | screenshots the window (`en` / `zh`) to `outputs/` for UI review |
| `_make_package_mesh.py` | release zip; rebuilds the exe from a clean copy of `source/` |
| `build/Mesh_Importer.spec` | PyInstaller spec (paths relative to `build/`) |
| `docs/` | handoff + both user guides (packaging reads them from here) |
| `skill/og-texture-pipeline/` | WorkBuddy skill with the texture naming/packing conventions |

**Releasing a new version:** bump `APP_VERSION` (and `TOOL_VERSION` /
`VERSION` in `mesh_import.py` / `ue_import_mesh.py` if those changed), update
`docs/使用说明.md`, `docs/README_EN.md` and the handoff, then `build.bat package`.

**Live tests in Unreal** without touching the depot: `ue_import_mesh` accepts
`/Temp/...` roots — those assets live in memory only.

## 3. Rules that must not break

- **Never `p4 submit`.** Checkout (`p4 edit`) of existing assets is fine.
- **No `p4 add` by default.** The editor auto-adds every new asset it saves
  (`bSCCAutoAddNewFiles`, also in headless runs). The tool turns that off for the
  run and `p4 revert -k`s anything still added. Keep it that way.
- Writes only under `/Game/OG2/IMMOArts/`, `/Game/Developers/` (and `/Temp/`).
- Never import textures above 4096 — scale down (linear-light colour,
  renormalised normals, packed channels separately). Source files untouched.
- Don't import headless while an editor has the project open.
- UI must fit a small screen (~1080x750 logical) in both languages.

## 4. Open items at hand-over

1. 12 assets from an early run landed in `.../Common/Mesh` by mistake — decide
   whether to revert + delete them.
2. Hong's own prefs have **p4 add ticked**; 22 Mesh Importer files sat in his
   default changelist marked for add. Decide whether to untick / revert.
3. Optional: make the triangle limit (327 675) a hard block instead of a warning.
4. Optional: publish the Chinese guide as a WeCom Smart Doc.
5. Known limits (handoff §8): no Draco/WebP/KTX in glTF; multi-slot assignment
   falls back to row order; `.exr/.psd/.dds` go through Texture Converter first.

## 5. Resuming with an AI agent (WorkBuddy)

1. Unzip, open the `source/` folder as the workspace.
2. Copy `source/skill/og-texture-pipeline/` to `%USERPROFILE%\.workbuddy\skills\`.
3. Start with:

> This is Mesh Importer v1.0.6, a Windows tool (Python 3.12 + tkinter, PyInstaller)
> that imports meshes + textures into our UE 5.8 project via editor remote
> execution and builds MIs. Read `PICKUP.md`, then `docs/HANDOFF_MeshImporter.md`.
> Run `build.bat` to confirm all tests pass before changing anything. Rules: never
> p4 submit, never p4 add unless I ask, no texture over 4K, keep the UI compact
> and bilingual (add every new string to `mesh_i18n.py`). Then: <your task>.
