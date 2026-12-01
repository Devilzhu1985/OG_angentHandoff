# DECAL SAGE (Sage Park) - evaluation, 2026-11-23

Source: SageSuite launcher (`SageSuite.zip`, PySide6 app) -> public manifest
`https://pub-53007a009ad0405cb57be8cb7c369574.r2.dev/manifest.json` -> `decal-sage-2.5.0.zip` (sha256 verified).
Tools in the suite: DECAL SAGE (mesh decal atlas), TRACE SAGE (image -> mesh), COLLISION SAGE, RETOPO SAGE.
Read without running: PyInstaller archive -> `mdag_core` bytecode (constants, function names, disassembly).

## What it does (mdag_core)
- Input: loose BaseColor / Normal / MRO (+ opacity) texture sets dropped on the window.
- Mask: opacity > 0.08, islands < 50 px dropped, 2 px elliptical dilate (`island_mask`).
- Outline: `cv2.findContours(RETR_CCOMP)` -> `approxPolyDP(eps)` -> earcut with holes; eps x1.45 until under the
  triangle budget (default 5000); sliver removal; optional rectangle mode, optional height displacement.
- Splits a decal into pieces (islands grouped by distance), packs pieces into a NEW 4K atlas (MaxRects, rotation
  allowed, rotations baked into normals), re-bakes BaseColor / Normal (DirectX) / MRO / Opacity with edge dilation.
- Exports OBJ -> FBX through Blender (background), re-imports to verify scale and UVs.

## Why it was not used directly
- It creates new texture sets; the decals already exist in the project (re-baking duplicated every texture).
- It does not know the MI context: UV sub-regions (UV - Adjust atlas cells), tints, MRO conventions, green flip.
- Opacity 0.08 suits translucent mesh decals; our master is masked at 0.5 (outline must follow the 0.5 contour).
- GUI only, no batch / CLI, closed source ("all rights reserved") - only the idea was reused.

## What was taken
- contour -> simplify -> earcut with holes, eps relaxation to a budget (fit_mesh.py), plus our own additions:
  dilation by pad + eps (outline can never cut visible texels) and a rasterised coverage check.
- Blender export + re-import verification idea.
Still useful for Hong as a hand tool for authoring brand-new decal atlas sets from loose textures.
