# "Specular is wrong" - the R + 128 damage and how to repair it

## What happened

P4 change **248892** (masterwwu, 2026-10-16, "--story=133505808 【World FT】【材质】【TA】
LookDev环境搭建和调整", 507 files) reparented props to
`M_VT_Simple`, re-sourced their textures from `Saved/KwcVarVT2/*.tga`, turned on
VT streaming and **added +128 to the red channel of every SRO/MRO, clamped at
255**. G and B were left byte-identical.

- Right for maps whose R was still ~0 (never packed): 0 → 128 = spec band.
  Bucket_01, Electricmeter_*, Foambox_* are fine.
- Wrong for maps already packed with MRO Packer (spec 115-140 / metal 180-255,
  done by hoonbae 2026-09-18) or carrying a raw specular (~90): spec is pushed
  to 243-255 → **the whole prop renders as metal**.

Symptom Hong reports: "specular is wrong" / prop looks metallic or chrome.

## Status (2026-11-18)

| texture | verdict | state |
|---|---|---|
| T_Props_KWC_UVLight_01_SRO | DAMAGED (from #5) | fixed 11-17, submitted by Hong as #7 (change 265296) |
| T_Props_KWC_Boba_Cup_01_SRO | DAMAGED (from #3) | fixed 11-17, submitted by Hong as #5 (change 265296) |
| T_Props_KWC_Straw_01_SRO | DAMAGED (from #5) | fixed PNG ready, not applied |
| T_Props_KWC_SauceBottle_01_SRO | DAMAGED (from #5, which is not studio-banded: spec ~90) | fixed PNG ready, not applied |
| T_Props_KWC_Bucket_01_SRO | OK | - |
| remaining 13 KWC + ~88 other `_SRO`/`_MRO` in 248892 | not checked | - |

Fixed PNGs: `D:\WorkFiles\OG\Textures\KWC_Fixes\<texture>.png`.

## Repair - use the script

```
export MSYS_NO_PATHCONV=1
python scripts/sro_repair.py /Game/.../T_x_SRO [more]           # diagnose
python scripts/sro_repair.py --change 248892 --filter Props/KWC  # diagnose a whole change
python scripts/sro_repair.py /Game/.../T_x_SRO --apply           # fix (p4 edit, no submit)
```

It fetches up to 4 older revisions into the untracked scratch folder, exports
everything through the editor, and per texture prints:

- **DAMAGED** - an older rev P satisfies `cur.R == clamp(P.R + k)` with G/B
  identical, and the shift made >1% of pixels newly metal. Writes the fix PNG
  (current G/B + P's R). With `--apply`: in-place reimport keeping every setting
  (VT on, LOD bias, Masks, WorldSpecular...), then pixel-verifies the saved asset.
- **OK** - the shift created no metal (it was the first packing).
- **RESTORED** - current pixels already equal an older rev and no shift is found.
- **UNKNOWN** - no exact signature; inspect with `analyze_packed.py --ref`.

It refuses to apply when another user has the file open, deletes the scratch
folder at the end, and never touches the MI.

## Before applying, always

1. Show Hong the diagnosis; apply only what he asked for (one prop at a time
   unless he says "all").
2. Check the MI separately (`ue_run.py probe_mesh`). Leave `MetalnessThreshold`
   as the artist tuned it (hoonbae's change 240515 set several to 0.0 on purpose).
3. Several meshes may share one MI/SRO (Boba_Cup A/B/C) - say so.
4. After applying: list what is now checked out; no submit.

## Manual recipe (what the script automates)

1. `p4 filelog` the `.uasset`; find the rev before 248892.
2. `p4 print -o` it into `/Game/Developers/<user>/_wb_probe_tmp/<name>_r<N>/`.
3. `ue_run.py probe_assets` on the live texture + scratch folder → PNGs.
4. `analyze_packed.py current.png --ref old.png` → expect `R_shift_k 128,
   R_shift_exact True, G/B identical`.
5. Compose current G/B + old R, `fix_texture_pixels` dry run, then
   `dry_run: false`; compare the re-export to the composed PNG.
6. `delete_scratch`.

To make the TA's script stop doing this, its rule must be "add 128 only where
R < 115" (or skip maps that already decode into the bands) - worth telling
masterwwu.
