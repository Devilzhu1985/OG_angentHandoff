# Naming and classification

Source of truth: `mro_packer.py` (v1.10.0). Line numbers are from that file.

## Output naming — `T_<Name>`

`ue_base_name()` (1938) builds the project name from the raw underscore
segments, in four steps:

1. **Drop the type suffix.** A second segment also goes only when it names the
   same kind (`Base_Color`); `T_Door_Metal_MRO` keeps its `Metal`. The strip
   walks leftward and stops at a different kind.
2. **Drop download metadata**: resolution and tiling tags, matched by
   `_RES_RX = ^(\d+k|\d+x\d+|512|1024|2048|4096|8192|16384)$` (1916).
3. **Drop the vendor prefix** and force the project's `T_`:
   `_VENDOR_PREFIXES = {"tcom","tc","tex","tx","texture","textures","texturescom"}` (1912).
4. Join with `_`.

Worked examples (verified by running the function):

| Source | Output base |
|---|---|
| `TCom_Concrete_Base11_2x2_2K_albedo.tif` | `T_Concrete_Base11` |
| `Wall_Plaster_Base_Color.png` | `T_Wall_Plaster` |
| `T_Props_KWC_Kiosk_A_Roughness.tga` | `T_Props_KWC_Kiosk_A` |
| `Rock01_4K_AO.png` | `T_Rock01` |

## Output files

`assemble_outputs()` (1978) decides the three names:

- `T_<Base>_MRO.<ext>` — `ext` comes from the **roughness/AO** map, falling
  back to `.png` when that is not writable. Writable:
  `(".png",".tga",".tif",".tiff",".bmp")` (1917).
- `T_<Base>_D.<ext>` — only when a basecolor exists; **keeps its own extension**.
- `T_<Base>_N.<ext>` — only when a normal exists; **keeps its own extension**.
- Height maps are never copied anywhere.

`_D` and `_N` are byte copies (`shutil.copy2`), never re-encoded — a 16-bit
albedo stays 16-bit and the normal map is never touched by colour conversion.
TIFFs are written LZW compressed.

Pack mode writes **no new name**: it overwrites the existing packed map in place.
The output suffix is always `_MRO`, even when the source was named `ORM`/`SRO`.

## Classification — how a file becomes a slot

`classify_map()` (1386) → `_classify_span()` (1402).

**The rightmost type word wins**, not the first kind in a fixed order:

> The winner is the RIGHTMOST type word in the name, not the first kind in some
> fixed order. That matters as soon as an asset name contains a type word of its
> own: "T_MetalCrate_A_Normal" has both "metal" and "normal" in it, and only the
> trailing one is the map type. Ties at the same position go to the longer
> token, so "specular" is never reported as "spec".

Candidates are ranked by `(index, token length, kind rank)`; four passes run in
order: compound run (1416), rightmost strong token (1425), suffix match on
unseparated parts ≥4 chars (1441), trailing weak token (1460).

**Tokens are matched whole**, on `[_\-\s.]+` segments and camel boundaries —
never as bare substrings. `"platform"`, `"uniform"` and `"transform"` all end in
`orm`, so substring matching would file every platform texture as an MRO mask.
`_CAMEL_RX` (1261) splits `KioskBaseColor → [kiosk, base, color]`.

### `MAP_TOKENS` (1235)

```python
"mro":       ("mro", "sro", "orm", "mra", "rma", "arm", "mask", "packed",
              "metalroughao", "ormmap")
"spec":      ("spec", "specular", "speculargloss", "specgloss", "s", "refl",
              "reflectance", "f0")
"metal":     ("metal", "metallic", "metalness", "metalnessmap", "m")
"basecolor": ("basecolor", "base", "albedo", "diffuse", "color", "colour",
              "diff", "alb", "bc", "basemap", "d")
"normal":    ("normal", "norm", "nrm", "n")
"height":    ("height", "disp", "displacement", "bump", "heightmap")
"rough":     ("rough", "roughness", "gloss", "glossiness", "r")
"ao":        ("ao", "occlusion", "ambientocclusion", "cavity")
```

Weak tokens — trusted **only as the final token**, flagged `[weak name match]`:
`_WEAK_TOKENS = {"s","m","d","n","r","bc","alb","diff"}` (1258).

Modifier tokens — a word that names a map type only as the first half of a
phrase: `_MODIFIER_TOKENS = {"base": ("color","colour","map")}` (1303). So
`Base` is basecolor in `Base_Color`, but part of the name in `Concrete_Base11`.

`_KIND_ORDER = ("mro","basecolor","spec","metal","normal","height","rough","ao")`
(1297) — only a tie-breaker.

### Height is its own kind (1247)

> Its own kind, not "normal": a height map is greyscale displacement, and filing
> it under normal let it win the normal slot whenever it sorted first
> (`..._height` < `..._normal`), so the wrong map got copied as `_N`.

### Compound (ORM) names

`_ORM_FAMILY = ("ao","rough","metal")`, `_CHANNELS = ("R","G","B")` (1327). A
trailing run of two or more channel-order words is one packed map, kind `mro`
(`_compound_run`, 1331). `_channel_for` (1358) resolves the metallic channel:
**ORM → B, MRO → R, RMA → G**. So `OcclusionRoughnessMetallic` is read as B.

## Grouping

Two files are the same asset when they share **folder + stripped name**
(`scan_assets`, 1691). The type phrase is removed to form the key; leftward
extension stops at a different kind, so `T_Door_Metal_MRO` keeps `Metal`.
When several files compete for one slot, strongly-named beats weak, then
shortest wins (`_pick`, 1490), and the losers are counted in `Asset.extra`.

## Gotchas

1. **Compound ORM naming keeps the base word.** `light_ver01_light_basecolor_OcclusionRoughnessMetallic`
   classifies correctly as one packed map, but the base becomes
   `T_light_ver01_light_basecolor` — only the compound phrase is stripped, and
   the walk stops at `basecolor` because it is a different kind. Rename by hand.
2. **`out_channel` is fixed at `R`.** The tool reads the metallic channel from
   the name but always writes R, so a packed result written back into an
   ORM-ordered file would overwrite its occlusion channel. Open gap.
3. **Non-ASCII / mixed case** in vendor names survives into the output base
   except for the known vendor prefixes — check the survey output.
4. `.psd` is not in the readable extension list at all; it is invisible to the
   scan rather than reported as unsupported. Convert PSD → TGA/PNG first.
