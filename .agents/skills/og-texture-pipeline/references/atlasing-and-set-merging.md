# Combining further: multi-set merging and atlasing (NOT BUILT)

Status: **documented, not implemented.** Hong asked for channel→MRO combining
now (that is shipped, see Build/assemble) and multi-set merging recorded as the
next step.

## Two different meanings of "combine"

1. **Combine channel maps into one packed map** — Roughness + AO + Metallic +
   Specular → `T_*_MRO`. **Shipped.** This is the Build page and
   `--folder` on a folder with no packed map.
2. **Combine several texture sets into one texture** — an atlas, or one shared
   material across many props. **Not built.** The packer works per asset and has
   no concept of UV layout, so it cannot do this.

Nothing below should be attempted by concatenating maps by hand.

## Why the packer cannot do it today

- It never reads or writes UVs. Merging sets means remapping UVs, which is a
  mesh-side operation, not a texture-side one.
- `out_channel` is fixed at `R`, so even a channel-level merge into an
  ORM-ordered destination would clobber occlusion.
- It assumes one asset = one folder + one stripped name. An atlas has one
  texture and *many* asset names.

## What building it would require

**Decide first (Hong's call):**

- Which sets are candidates — do the props share a material, or only a palette?
- Target resolution and whether the result tiles or is uniquely-unwrapped.
  Tiling sets cannot simply be placed into an atlas; the UVs stop tiling.
- What happens to the normal maps. Atlas-ing normals is the sharp edge: the
  tangent basis and mip filtering change, and straight-resampled normals produce
  seams.
- Gutters/padding per island, and how that interacts with mips.
- Whether the destination is a real atlas (one texture, remapped UVs) or a
  texture array / material-function switch (no UV work, but needs per-slice
  sampler logic in UE).

**Then build:**

- UV packing stage — there is a prior UV packing tool handoff from an earlier
  session; that conversation holds the UV-side design.
- A remap stage that resamples every channel of every source set with the
  *same* transform. R, G and B must be warped identically or the packed signal
  desynchronises from roughness and AO.
- Re-application of the pipeline rules that still hold after a merge:
  studio bands, G/B byte-faithful, `_D`/`_N` as copies, backup + sidecar, and
  the metal-albedo gate re-run against the *merged* basecolor.
- A verification stage: decode the result with the sidecar constants and confirm
  the bands still separate at PS 160 after resampling. This is the step that
  catches bilinear bleeding across island edges.

## Risks worth stating before any of it is started

- Resampling a packed R channel is lossy in a way resampling roughness is not:
  the 26-level specular band can lose levels to interpolation, and values can
  land in the PS 141–179 guard band where decoding is undefined.
- Merging sets of different resolutions throws away the sharper set's detail,
  or forces the whole atlas up in size.
- An already-packed MRO cannot be its own metallic mask, so a merged set needs
  its original metal source kept alongside it for future re-checks.

## What to do in the meantime

Combine at the **channel** level, which is lossless in the channels that matter
(G and B are byte copies), and keep one texture set per material. If a merge is
genuinely needed, survey the candidate sets first and bring the proposals —
counts, resolutions, and which sets actually share a material — before writing
any merge code.
