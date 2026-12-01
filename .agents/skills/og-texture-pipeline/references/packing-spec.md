# Packing specification

## Band layout — studio convention (the default)

Values are Photoshop levels. `PackSettings` (291-298):

```python
metal_lo: float = 180.0 / 255.0      # PS 180
metal_hi: float = 255.0 / 255.0      # PS 255
spec_lo:  float = 115.0 / 255.0      # PS 115
spec_hi:  float = 140.0 / 255.0      # PS 140
metal_threshold: float = 0.50
```

| Range | Meaning |
|---|---|
| PS 0–114 | unused |
| PS 115–140 | specular — **26 levels** |
| PS 141–179 | guard band, deliberately dead so decoding is unambiguous |
| PS 180–255 | metal — **76 levels** |

Decode threshold = `(spec_hi + metal_lo) / 2` = **0.627451 → PS 160** (347-350).

`CONVENTIONS["studio"]` = `bands_ps (180, 255, 115, 140)`, note: *"Specular gets
26 levels, so source range remapping is effectively mandatory here."* An `even`
convention also exists; **studio is the project standard** — do not switch
without being asked.

Because specular only gets 26 levels, the source specular range is remapped
into the band (auto-range, on by default). Turning that off
(`--no-spec-auto-range`) throws away most of the signal.

## Channel layout

**Pack mode** — R = packed metal+spec (`out_channel` default `"R"`), G =
roughness, B = AO. G and B are copied through **byte-identical**; the tool
never re-encodes them.

**Build (assemble) mode** — same layout, built from scratch: R = packed
metal+spec, G = roughness map, B = AO map.

## Assemble defaults (1904)

```python
ASSEMBLE_DEFAULTS = {
    "metal": 0.0,    # no metallic map: a dielectric (concrete, wood, plaster)
    "spec":  0.5,    # UE's default Specular - 4% F0, right for dielectrics
    "rough": 0.5,    # UE's default Roughness
    "ao":    1.0,    # no occlusion
}
```

Every default that gets used is reported in the log and recorded in the
sidecar. A build with no metallic map is the normal case for concrete, wood and
plaster — it is not a problem to flag.

## Resolution

- **Pack**: the destination MRO's resolution wins; every other map is resampled
  to it.
- **Build**: no destination exists, so the **largest input wins**:
  *"downsampling the sharper map to match a blurrier one throws detail away for
  nothing."*
- Resampling is **bilinear** (1053) — Lanczos was tried and produced out-of-range
  values (−0.0086 / 1.0086), so results are clipped to 0..1 after.
- Every resample is reported as `SIZE ... resampled WxH -> WxH` and recorded in
  the sidecar under `resized`.

## Bit depth and formats

- Readable: `.png .tga .tif .tiff .jpg .jpeg .bmp .exr .webp`
- Writable: `.png .tga .tif .tiff .bmp` (no JPEG or EXR output)
- The pipeline is **8-bit**. 16-bit source PNGs are downsampled on read (a
  Pillow limitation); the tool detects this and labels the file
  `16-bit src (read as 8-bit)`. For true 16-bit, export sources as 8-bit or as TIFF.
- No sRGB↔linear conversion is applied to packed values. The metal-albedo check
  is the only place colour space conversion happens.

## The metal-albedo gate

`albedo_gate()` (591) refuses to write when metal areas are impossibly dark —
the usual cause is a basecolor authored as if it were a dielectric, with baked
shadow or a viewport-driven tweak.

- Mask = `metal >= threshold` (default 0.5).
- Fails when the fraction of failing pixels exceeds the tolerance.
- Raises `AlbedoError` and blocks the write; `--albedo-warn-only` downgrades to
  a pass that still writes, and stamps `albedo_override` in the sidecar.

**Verdict strings — exactly four** (`albedo_verdict`, 672):
`PASS`, `FAIL`, `NOT CHECKED`, `NO METAL`.

- `NOT CHECKED` = the inputs did not permit a verdict (no metallic map, no
  basecolor, check disabled). **This is not a failure** and must not be
  reported as if the texture were bad.
- `NO METAL` = zero metal pixels. Also not a failure.
- An already-packed MRO cannot be its own mask: reason
  `"MRO already packed - pass a separate metallic map to re-check"`.

### The floor

**0.185733 linear (PS 119), from `Chromium_Black`.** The chart holds 31 metals
(`METAL_ALBEDO`, 231-263, linear space); the floor is the minimum Rec.709
luminance over the whole chart (`MIN_METAL_ALBEDO`, 273). Rationale (220-225):

> Real metals are bright: the darkest entry in the whole chart is black chromium
> at 0.1836, and everything else sits well above it. A metal area painted darker
> than this cannot be any of these materials.

Luminance = `0.2126 R + 0.7152 G + 0.0722 B` (Rec.709).

Reference values (linear RGB → luminance → PS):

Full chart, 31 entries, darkest first (linear luminance → sRGB PS):

| Metal | Lum | PS | | Metal | Lum | PS |
|---|---|---|---|---|---|---|
| **Chromium_Black** (×3 finishes) | **0.185733** | **119** ← floor | | Copper | 0.670261 | 214 |
| Titanium_Dark | 0.332841 | 156 | | Brass | 0.742022 | 224 |
| Titanium | 0.529986 | 192 | | Gold | 0.775063 | 228 |
| Cast_Iron / Steel | 0.589119 | 202 | | Brass_Matte | 0.782327 | 229 |
| Steel_Matte | 0.615777 | 206 | | Copper_Matte | 0.801411 | 231 |
| Chromium (×4 finishes) | 0.650165 | 211 | | Gold_Matte | 0.826333 | 234 |
| | | | | Zinc_Spangle | 0.840125 | 236 |
| | | | | Aluminum (×4) | 0.912859 | 245 |
| | | | | Silver (×4) | 0.913070 | 245 |

Nothing in the chart sits below 0.185733. Anything darker than PS 119 in a
metal-masked area is not one of these materials.

The full chart is printable with `MRO_Packer_CLI.exe --list-metals`.

## Backup and sidecar

Every write backs the original up first and stamps
`_mro_packer_backups.json` with the decode constants: bands, threshold,
resolution changes, and any defaults used. The sidecar is what lets a packed map
be decoded later and is the reason never to bypass the tool.
