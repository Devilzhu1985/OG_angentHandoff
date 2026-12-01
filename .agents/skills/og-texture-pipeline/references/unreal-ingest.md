# Ingesting into Unreal (IMMO_Client)

## Project

- uproject: `D:\OG2\MMO\UE5\IMMO_Client\IMMO_Client.uproject`
- engine: `D:\OG2\MMO\UE5` (headless binary `Engine\Binaries\Win64\UnrealEditor-Cmd.exe`)
- `/Game/` maps to `D:\OG2\MMO\UE5\IMMO_Client\Content`
- **Perforce**: there is a `p4ignore.txt` in Content. Prefer running import
  scripts inside the open editor over a headless commandlet, so checkout/add
  happens under your own source-control session.
- **No glTF/Interchange plugin is enabled.** Ship `.fbx`, never `.glb`/`.gltf`.

## Folder and asset naming

Content is grouped as
`OG2/IMMOArts/Environments/<Category>/<Group>/{Mesh,Texture,Material}`.
The three folders sit side by side and share one name stem:

| Folder | Asset | Example |
|---|---|---|
| `.../Prop/Common/Mesh` | `SM_Common_<Name>_01` | `SM_Common_AirConditioner_01` |
| `.../Prop/Common/Texture` | `T_Common_<Name>_01_D` / `_N` / `_MRO` | `T_Common_Antenna_01_MRO` |
| `.../Prop/Common/Material` | `MI_Common_<Name>_01` | `MI_Common_Antenna_01` |

Textures belong in a `Texture` folder, **not** beside the mesh — the validator
only enforces naming under paths matching `.*Texture.*`.

## The enforced texture rules

`Content\Python\AssetAuto\rules\env\env_texture_rules.py` is authoritative.

- Path: `^/Game/OG2/IMMOArts/Environments/(?!Creative_Temp/).*Texture.*$`
- Name: `^T_.*_(([DANMROHET]{1,3})|(Mask))$` — suffix is an underscore plus 1-3
  letters from D/A/N/M/R/O/H/E/T, or `_Mask`.
- Settings, all with `TMGS_FROM_TEXTURE_GROUP`, `never_stream=False`, LOD bias 0:

| Suffix | Compression | TextureGroup | sRGB |
|---|---|---|---|
| `_D` | `TC_DEFAULT` | `TEXTUREGROUP_WORLD` | **True** |
| `_N` | `TC_NORMALMAP` | `TEXTUREGROUP_WORLD_NORMAL_MAP` | False |
| `_MRO` (and M/R/O/H/E/T combos) | `TC_MASKS` | `TEXTUREGROUP_WORLD_SPECULAR` | False |

- Size: must be a multiple of 4. The rule text states a 2K maximum, but
  **Hong set 4K (4096) as the ceiling** (2026-10-30): never import anything
  larger - scale down (linear-light colour, renormalised normals, packed
  channels band-preserving). Mesh Importer enforces this.
- `DefaultDeviceProfiles.ini` sets `MaxLODSize=4096` for World, WorldNormalMap
  and WorldSpecular.
- `_SRO` is the same layout as `_MRO` (S = spec+metal in R) and gets the same
  settings (Masks / WorldSpecular / sRGB off). The validator name regex accepts
  `_MRO` but **not** `_SRO` (S is not in DANMROHET) - both exist in the depot.

## KWC props layout (current, 2026-10)

```
/Game/OG2/IMMOArts/Environments/Props/KWC/Mesh/SM_Props_KWC_<Name>_01
/Game/OG2/IMMOArts/Environments/Props/KWC/Textures/T_Props_KWC_<Name>_01_D|_N|_SRO|_H
/Game/OG2/IMMOArts/Environments/Props/KWC/MI/MI_Props_KWC_<Name>_01
```

Folder names are `Mesh` / `Textures` / `MI` here (older `Prop/Common` uses
`Mesh` / `Texture` / `Material`). Name token = category, or the root's last
folder (`KWC`) when there is no category.

**Parents in use** (check the MI before assuming):
- `GenericShaders/MT_Props_MS` - default for new imports (Mesh Importer 1.0.6);
  every new MI gets `MetalnessThreshold = 0.2`.
- `/Game/OG2/IMMOArts/Materials/02_MasterMaterials/M_VT_Simple` - virtual
  texture master. TA change 248892 (2026-10-16) reparented ~100 KWC props to it
  and switched their textures to VT streaming. Same three texture parameter
  names; `MetalnessThreshold` there is often 0.0 or hand-tuned per prop
  (e.g. 0.088) - keep whatever the artist set.

## FAB / Megascans pack layout

A FAB download is a **zip inside a zip**. Inside you get, for one asset id:

| Archive | Contents | Use |
|---|---|---|
| `*_exr_raw.zip` | 8K EXR | too big, skip |
| `*_ue_high.zip` | 4K **PNG** `B`/`H`/`N`/`ORM` + glTF | best texture source |
| `*_ue_raw.zip` | 8K PNG + glTF | 8K variant |
| `*_high.zip` | **FBX** + 4K JPG separate channels | best mesh + channels |
| `*_raw.zip` | FBX (1.5M tris) + 8K JPG | highest detail |
| `*.glb`, `*.usdz`, `*_zbrush.zip` | other DCCs | not for UE |

Map codes: `B` = BaseColor, `N` = Normal, `H` = Height,
`ORM` = packed **Occlusion(R) / Roughness(G) / Metalness(B)**.
Mesh tiers: `tier_0` ~1.5M tris, `tier_1` ~10k, `tier_2` ~5.7k, `tier_3` ~3k.

Verify the ORM channel order statistically before trusting it — AO should have a
high mean, metal should be ~0 for a dielectric like concrete.

## Recipe: source set → project set

1. Split `ORM` into `AO` (R), `Roughness` (G), `Metal` (B).
2. Stage as `T_<Name>_01_{AO,Roughness,Metal,BaseColor,Normal}.png` — keep the
   source names distinct from the `_D`/`_N` outputs, or the packer will try to
   copy a file onto itself.
3. Run the survey, then `MRO_Packer_CLI.exe --folder <stage>` (Build mode).
   Output: `_MRO`, `_D` (copy of basecolor), `_N` (copy of normal).
4. **Downscale the inputs, not the MRO.** Rebuild at the target size so no
   packed channel is ever resampled. Renormalise the normal map after resizing.
5. Import with the settings table above; name the mesh `SM_`, the instance `MI_`.

## Material

**Props parent (current):**
`/Game/OG2/IMMOArts/Materials/03_MaterialTemplates/GenericShaders/MT_Props_MS`

History: Hong chose `03_MaterialTemplates/Props/MT_Props_SimpleVariation`; the TA moved
it to `Base/GenericShaders/` (change 258450), then `GenericShaders/` (258461), then
deleted it (258748, Nov 2026) and re-pointed its 354 referencers to `MT_Props_MS`.
The notes below about the old template apply to `MT_Props_MS` as well.

It is a **template MaterialInstanceConstant**, not a master. Chain:
`MT_Props_SimpleVariation -> /Game/OG2/IMMOArts/Materials/02_MasterMaterials/M_Variation_Simple`.
276 packages already parent to it. Siblings in the same folder:
`MT_Props_Simple_01`, `MT_Props_Simple_Mask`, `MT_Props_SimpleVariation_Mask`,
`MT_Props_SimpleVariation_SS`, `MT_Props_SimpleEmissive_01`.

Exact texture parameter names — use these, do not keyword-match:

| Map | Parameter |
|---|---|
| `_D` | `BaseColor Map` |
| `_N` | `Normal Map` |
| `_MRO` | `Surface map(R: Spec & Metalness ;G: Roughness ; B: AO)` |

The Surface map label documents the same packing MRO Packer writes, so `_MRO`
plugs in directly.

Two traps:
- **Overrides are keyed by parameter name.** Reparenting from a master with
  `BaseColor`/`Normal`/`MRO` to this template does not carry the textures over;
  the old entries linger as dead overrides. Clear and re-wire.
- **Keyword matching is unsafe.** `"rma"` matches inside `"noRMAl"`, so a naive
  matcher wired `_MRO` onto `Normal Map`. Match exact names; fall back to
  keywords only with a check.
- Read parameter names off the **parent**, not the instance — a fresh MIC lists
  only the parameters it already overrides, i.e. none.

The older `Environments/Prop/Common` and `Props/Common` instances parent to
`MaterialLibrary/Environment/MaterialMasters/M_EV_Scene_Basic` (and `_Wet`).
Those use `BaseColor` / `Normal` / `MRO`.

Worked examples: `ue_import_concrete_stairs.py`, `ue_reparent_stairs_mi.py` in
the MRO Packer workspace.

## Always check afterwards

- **Nanite.** The project enables it on environment props — checked neighbours
  `SM_Props_Common_Bench_01`, `..._Chair_01`, `..._BarrierGate_01` and
  `SM_Antenna_01` all report `nanite=True`. Set `build_nanite` on the FBX import
  data, or enable it on the mesh afterwards. An import that ignores this ships a
  non-Nanite mesh into a Nanite folder.
- Mesh scale — Megascans FBX scale is not guaranteed; compare against a known
  prop. Fix with `import_uniform_scale` (100.0 or 0.01) and re-import.
- Lightmap UVs and collision on the static mesh.
- MRO decodes correctly: R in the spec band (115-140) or metal band (180-255),
  never in the 141-179 guard band.

**Check neighbour state before assuming a default.** Reading a few existing
assets first (Nanite on/off, LOD group, collision) is cheap and catches exactly
this class of mistake. `ue_nanite_stairs.py` in the MRO Packer workspace is the
pattern: report mode reads only, so it is safe on a submitted, read-only file.
