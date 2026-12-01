---
name: og-texture-pipeline
description: Hong's texture + Unreal asset pipeline for ProjectOG / IMMO / LONG KONG (KWC) props, with the MRO Packer, Texture Converter and Mesh Importer code bundled. Covers UE-style T_*_D / _N / _MRO / _SRO naming, packing metallic+specular into the red channel (studio bands), assembling an MRO from loose Roughness/AO/Metallic/Specular maps, the metal-albedo gate, converting foreign ORM/MRA sets, importing meshes+textures into the open UE 5.8 editor via remote execution, probing a mesh's MIs and textures, repairing SRO/MRO maps whose specular turned metal (the R+128 damage), exporting meshes to FBX, and the mandatory Perforce rules (checkout ok, never submit, never add). This skill should be used for any texture or prop-asset work in that project, e.g. "specular/metal is wrong", "pack/convert these textures", "import this mesh", "check this MI", "export this geo", or texture naming and channel questions.
agent_created: true
---

# OG / KWC texture pipeline

Conventions and procedure for getting a texture set into the project format:
correct name, correct channel layout, correct band values, original backed up.

Everything here is the behaviour of **MRO Packer** (v1.10.0), the tool already
built for this pipeline, plus its two siblings **Texture Converter** and **Mesh
Importer** (`references/tools.md`). Prefer the tools over hand-rolled pixel
work — they own the backup, the sidecar and the decode constants.

The skill is self-contained: the shared modules are bundled in `scripts/lib/`,
the in-editor modules in `scripts/ue/`. Run every script with the toolbuild
python (3.12 + numpy/Pillow/tkinter):
`C:/Users/hongczhu/.workbuddy/binaries/python/envs/toolbuild/Scripts/python.exe`.
From Git Bash, `export MSYS_NO_PATHCONV=1` before passing `/Game/...` paths.

## Perforce — mandatory, before anything touches UE

Checkout (`p4 edit`) is allowed; **never submit**; never `p4 add`, delete depot
files or revert others' work unless asked; the editor auto-adds new assets, so
writers switch `bSCCAutoAddNewFiles` off for the run. After any checkout, tell
Hong exactly which files are open. Details: `references/ue-remote-ops.md`.

## When to use

- Importing a downloaded/vendor texture set into `D:\WorkFiles\OG\Textures\...`
- "Convert these to the right format", "pack these into MRO", "make these UE-ready"
- A folder of loose `Roughness` / `AO` / `Metallic` / `Specular` maps with no packed map
- Naming questions: what should this file be called, why did it classify wrong
- Any texture work for ProjectOG, IMMO, KWC props, or LONG KONG
- "This asset's specular is wrong" / a prop renders metallic → `references/sro-repair.md`
- Inspecting what a mesh's MIs and textures actually are, in the open editor
- Importing mesh + textures into UE, or exporting a mesh (e.g. from a pasted actor) to FBX

## The two jobs

| | **Pack** | **Build (assemble)** |
|---|---|---|
| Input | an existing packed map (MRO/SRO/ORM) + a specular or metallic source | loose channel maps, no packed map |
| Output | overwrite that packed map **in place** | new `T_*_MRO` + `_D` + `_N` |
| Trigger | a packed map is present | no packed map, but roughness or AO is |

The tool decides this per asset (`Asset.assemble`), not per folder, so one
folder can hold both kinds.

## Hard rules

1. **Naming** — output is `T_<Name>`, with the type suffix, download tags
   (`2K`, `2x2`, `2048`) and vendor prefix (`TCom_`) stripped:
   `TCom_Concrete_Base11_2x2_2K_albedo.tif → T_Concrete_Base11`.
   Suffixes: `_MRO` (packed), `_D` (basecolor), `_N` (normal).
   Full rules, token lists and edge cases: `references/naming-and-classification.md`.
2. **Channel layout** — R = packed metal+spec, G = roughness, B = AO.
   G and B pass through byte-identical; they are never re-encoded.
3. **Bands (studio convention, the default)** — metal PS 180–255 (76 levels),
   specular PS 115–140 (26 levels), guard PS 141–179, decode threshold PS 160.
   Never invent band edges; use `--convention studio`.
4. **Missing channels** — metal 0.0, spec 0.5, rough 0.5, AO 1.0, and every
   default used is reported in the log and the sidecar.
5. **Resolution** — Pack: the destination MRO wins, other maps resample to it.
   Build: the largest input wins. Resampling is bilinear and is always reported.
6. **Gate** — a metal area whose basecolor luminance is below **0.185733**
   (Chromium_Black, the darkest real metal) fails the metal-albedo check.
   `NO METAL` and `NOT CHECKED` are **not** failures. Only `FAIL` blocks, and
   `--albedo-warn-only` overrides it deliberately.
7. **Never write without a backup.** The tool backs up before overwriting and
   stamps `_mro_packer_backups.json` with the decode constants. Disabling the
   backup (`--no-backup`) is not acceptable for an import pass.
8. **Formats** — readable: png, tga, tif/tiff, jpg, bmp, exr, webp.
   Writable: png, tga, tif/tiff, bmp. **PSD is not readable** — convert first.
   16-bit PNG is downsampled to 8-bit on read (Pillow limit); TIFF keeps 16-bit.

## Tool locations

- Old-PC workspace (not on this machine): `C:\Users\hot_seat_12\WorkBuddy\2026-09-14-19-58-59`
- On this machine (hongczhu PC) no exes are built; run from source with the
  toolbuild python: `scripts/lib/mro_packer.py` (CLI via `build_parser()`/`run_cli()`),
  `scripts/lib/texture_convert.py`. Release zips live in the library folder "OG 美术工具".
- Frozen CLI (old PC): `C:\Users\hot_seat_12\WorkBuddy\2026-09-14-19-58-59\dist\MRO_Packer_CLI.exe`
- Frozen GUI: `...\dist\MRO_Packer.exe` (two pages: **Pack** and **Build**)
- Source: `...\mro_packer.py` (master copy; `scripts/lib/mro_packer.py` is a bundled snapshot)
- Python for anything run from source — the WorkBuddy default python has **no
  tkinter**; use the toolbuild python above.

## Workflow — import a texture folder

### 1. Survey (read-only, always first)

```
python scripts/survey_textures.py "<folder>" [--recursive]
```

Uses the tool's own classifier, so what it reports is exactly what the tool
will do. It prints, per set: which map landed in which slot, whether the job is
Pack or Build, the output names, resolution mismatches, unsupported files, and
the ready-to-run command. Exit code is 0 even when problems are found — read
the report.

### 2. Confirm before writing

Show the user the survey output and the proposed command. Naming is the part
that goes wrong silently (see gotcha 1), so get the names agreed before running.
Do not batch-convert a folder the user has not seen a survey of.

### 3. Convert

Dry run first, then for real:

```
MRO_Packer_CLI.exe --folder "<folder>" --dry-run
MRO_Packer_CLI.exe --folder "<folder>" --recursive
```

Add `--from-basecolor` when a set has a basecolor but no specular map.
All flags: `references/cli-reference.md`.

### 4. Verify

Exit code 0 = success, 1 = a job failed **including a blocked albedo check**,
2 = bad arguments. Then confirm on disk: `_MRO`, `_D`, `_N` exist, the backup
exists, and the sidecar records the bands, the resamples and any defaults used.

## Ingesting into Unreal

Textures are only half the job — the project expects `SM_` / `MI_` / `T_` assets
in three sibling folders, with texture compression set per suffix. The project
paths, the enforced rules (`env_texture_rules.py`), the FAB pack layout and the
end-to-end recipe: `references/unreal-ingest.md`.

Short version:

- `/Game/` = `D:\OG2\MMO\UE5\IMMO_Client\Content`; project is Perforce-managed.
- KWC props: `Props/KWC/{Mesh,Textures,MI}` with `SM_/T_/MI_Props_KWC_<Name>_01`
  (older `Prop/Common` uses `Mesh/Texture/Material`, `SM_Common_*`).
- `_D` Default/World/sRGB on · `_N` NormalMap/WorldNormalMap/sRGB off ·
  `_MRO`/`_SRO` Masks/WorldSpecular/sRGB off. Texture ceiling **4K** (Hong) —
  scale down anything larger, never import it.
- New MIs: parent `GenericShaders/MT_Props_MS` (the old `Props/MT_Props_SimpleVariation`
  was deleted by the TA in Nov 2026), `MetalnessThreshold = 0.2`. Many
  KWC props now sit on `M_VT_Simple` (TA, VT textures) — keep their tuning.
- UE has no glTF/Interchange import enabled: import FBX. For a whole
  mesh + textures job (FBX/OBJ/glTF/USD...), use the **`og-mesh-importer`** skill
  (CLI + GUI), which converts the rest to FBX itself.
- A FAB download is a zip inside a zip; take `*_ue_high` for lossless PNG
  textures and `*_high` for the FBX. Megascans `ORM` is Occlusion(R) /
  Roughness(G) / Metalness(B).
- Downscale the **inputs** and rebuild, never resample a packed channel.

## Working in the open editor

```
python scripts/ue_run.py probe_mesh '{"mesh": "/Game/.../SM_x"}'          # slots, MIs, params, textures (+PNG export)
python scripts/ue_run.py probe_assets '{"assets": ["/Game/.../T_x"]}'      # textures/MIs, PNG export
python scripts/ue_run.py export_mesh_fbx '{"mesh": "/Game/.../SM_x", "out_dir": "D:/WorkFiles/OG/Exports"}'
python scripts/ue_run.py export_skeletal_mesh_fbx '{"mesh": "/Game/.../SKM_x", "out_dir": "D:/WorkFiles/OG/Exports"}'
python scripts/ue_run.py fix_texture_pixels '{"texture": "...", "source": "x.png"}'   # dry run unless "dry_run": false
python scripts/analyze_packed.py T_x_SRO.png [--ref old.png]               # band report, R+k signature
```

Always probe before changing anything: read the MI's actual parent and scalars,
the texture's settings (VT, LOD bias) and its source file. Several meshes often
share one MI. Module contract and gotchas: `references/ue-remote-ops.md`.

## "Specular is wrong" (prop renders metallic)

First suspect the R+128 damage from TA change 248892. Diagnose, show Hong,
then apply only what he asked:

```
python scripts/sro_repair.py /Game/.../T_x_SRO              # DAMAGED / OK / RESTORED / UNKNOWN
python scripts/sro_repair.py /Game/.../T_x_SRO --apply      # restore R from the right old rev, keep all settings
```

Status table, verdict logic and the manual recipe: `references/sro-repair.md`.

## Combining further — atlas / multi-set merging (NOT BUILT)

Merging several texture sets into one shared texture or atlas is a separate
job the tool does not do. Recorded requirements and the design notes for it:
`references/atlasing-and-set-merging.md`. Do not attempt it by hand-combining
maps; it needs UV remapping, which is out of scope for the packer.

## Gotchas

1. **Compound ORM naming keeps the base word.** `..._basecolor_OcclusionRoughnessMetallic`
   classifies as one packed map (correct), but the output base becomes
   `T_light_ver01_light_basecolor` — `basecolor` survives because only the
   compound phrase is stripped. Rename such sets by hand before or after.
2. **`out_channel` is fixed at R.** Writing a packed result back into an
   `ORM`-ordered source would overwrite its occlusion channel. Open tool gap.
3. **Height maps are their own kind** and are never copied to `_N`. A `_Height`
   map is not a normal map.
4. **Single letters are weak.** `_S`, `_M`, `_D`, `_N`, `_R` are trusted only
   as the final token, and are flagged `[weak name match]`.
5. **Rebuilding a PyInstaller exe here fails** if the old exe is still in
   `dist/` — PyInstaller deletes it first and the sandbox delete guard blocks
   that. Move the old exe aside (rename, do not delete) before rebuilding.

## References

- `references/naming-and-classification.md` — token lists, rightmost-wins, worked examples
- `references/packing-spec.md` — bands, channels, defaults, resolution, the metal chart
- `references/cli-reference.md` — every flag, exit codes, example commands
- `references/unreal-ingest.md` — UE project paths, SM_/MI_/T_ naming, enforced texture settings, FAB pack layout, end-to-end recipe
- `references/foreign-set-conversion.md` — `texture_convert.py`: other projects' MRA/ORM/RMA + height-in-alpha → our `_D/_H/_N/_SRO`, layouts, normal handedness, S_Textures conventions
- `references/atlasing-and-set-merging.md` — the unbuilt multi-set/atlas job
- `references/ue-remote-ops.md` — P4 rules, remote execution, `ue_run.py` + `scripts/ue/` modules, Git Bash/old-revision gotchas
- `references/sro-repair.md` — the R+128 incident, status per texture, repair procedure
- `references/tools.md` — MRO Packer / Texture Converter / Mesh Importer: versions, exes, docs, rebuild
- `scripts/survey_textures.py` — read-only folder survey (uses bundled `lib/mro_packer.py`)
- `scripts/ue_run.py` — run a `scripts/ue/*.py` module in the open editor
- `scripts/sro_repair.py` — diagnose/repair R+k damaged packed maps
- `scripts/analyze_packed.py` — band report and old-vs-new comparison of a packed PNG
- `scripts/ue/` — `probe_mesh`, `probe_assets`, `fix_texture_pixels`, `export_mesh_fbx` (StaticMesh), `export_skeletal_mesh_fbx` (SkeletalMesh), `delete_scratch`

## Editor crashes
Before writing any in-editor module read `~/.workbuddy/skills/og-texture-pipeline/references/ue-crash-log.md`. After any bridge call that ends with the editor gone, run `og-texture-pipeline/scripts/check_last_crash.py`, and if our script caused it, add an entry (cause + guard) to that log before continuing. Never retry the same call blindly.
- `scripts/lib/` — bundled `mro_packer`, `texture_convert`, `ue_bridge`, `project_config`, `remote_execution_fallback`
