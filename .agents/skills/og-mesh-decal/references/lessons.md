# Lessons from the first run (2026-11-20 .. 11-23)

## Editor stability
- **C5 crash** (ours): creating 25 MIs with 2K-4K texture sets in one call while Hong had the WP map
  `WP_VS_Mission_KWC` open (~64 GB) -> `Hit D3D12 device limits on descriptors` (D3D12BindlessDescriptors.cpp).
  Guard: batches of <= 8, `collect_garbage()` between items, only on L_Login / a sandbox level. After the 51-mesh
  import the editor was unresponsive ~2 min and grew to 58 GB - do not stack the texture import right after it.
- After a restart the editor answers remote execution only after ~1-2 min; poll (`ue_bridge.find_editors`) instead
  of failing.
- A call whose output is lost (bridge timeout / broken pipe) may still have run: the first `move_assets` run did
  move everything; the retry was refused by the "target exists" guard. Always verify on disk / registry.
- `open_sandbox_map.py` refuses with unsaved packages (Hong's in-memory edits) - do not save them for him; work in
  the open sandbox level or ask him to switch.

## Perforce
- The editor marks every newly saved asset for add in the DEFAULT changelist even with `bSCCAutoAddNewFiles` off
  (52 meshes, 72 sandbox files, the gym level on every save). Sandbox: `p4 revert -k <sandbox>/...` after each
  write step. Production: create the CL, `p4 reopen -c <CL> <root>/...`, then diff the default CL before/after - Hong
  had 21 unrelated files there (`LI_KWC_ArtBlockOut.umap`, external actors).
- Moving files that are only "add": `revert -k`, move in the editor, `p4 add -c <CL> -t binary+l` at the new path.
- Hong submits; he did it as 268096 the same day.

## Math / orientation (verified with captures)
- `unreal.Rotator(roll, pitch, yaw)` positional order.
- Floor decal: pitch -90 projects down; wall decal (wall facing +Y): yaw -90, roll 90.
- `DecalComponent.decal_size` is HALF extents and its Y axis runs along the card HEIGHT for both orientations
  -> `(depth/2, h/2, w/2)`. Using full sizes made every decal 2x, swapping Y/Z rotated floor decals 90 deg.
- Wall card: roll +90 (normal +Z -> +Y). -90 faced into the wall.
- FBX from Blender: UV v must be flipped `(u, 1 - v)` for UE (v down).

## Materials / textures
- `M_Masked_Simple_POM` colour path: `saturate(tint)` and `lerp(base, base * tint, BaseColor.B)` (TintMaskChannel
  default B) - a plain multiply mismatched dark tints (0.22) by ~0.02 luminance.
- 18 PW decal normals have `flip_green_channel` on; integrate / bake AFTER applying it or heights come out inverted
  and the atlas normals flip.
- `OpacityMap Channel` (StaticComponentMaskParameter) is not exposed to Python in 5.8: grayscale masks -> R; colour
  masks are guessed (most bimodal channel) - flag those in the notes.
- MRO of PW decals: 48/51 have metal R = 0 -> constant spec 0.5 is exact; WellLid_02 has real metal (kept as 1.0).
- Exported texture sizes reported as 32x32 = still compiling; the PNG export reads the source pixels anyway.
  `T_Common_Decale_RoadPatch_02/03_H` are flat (blank) authored height maps - skip flat (std ~ 0) ones.
- Authored decal height maps in the project are few (RoadPatch_01-03, ManholeCover_*, DrainageAssembly, Concrete
  Crack); generated heights correlated 0.6-0.95 with authored ones on clean sets, weaker on noisy concrete -> fine
  for POM relief, not for silhouettes.
- Atlas pieces need >= 24 px gutter for POM (2-4 cm depth at grazing angles samples outside the piece).

## Process
- Hong's preferences that shaped the result: soft decals stay deferred; atlas everything (per-card texture sets
  are "too wasteful"); production assets live in `Props/Common/<Set>` named `SM_/T_/MI_Props_Common_<Set>_*`;
  pilots and the gym stay untracked in `/Game/Developers/hongczhu/`.
- Capturing decals: they need their receiving surface -> SceneCapture with the full scene (not show-only),
  orthographic, fixed manual exposure.
- Bulk deletes of local work files may be declined - ask before cleaning the work dir.
