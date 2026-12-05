# Headless Offscreen CineCamera Cubemap Pipeline (UE 5.8 `IMMO_Client`)

Captures a full-Lumen 360° cubemap from any `(X, Y, Z)` spot (or pasted UE actor T3D) in a separate offscreen `UnrealEditor.exe` process — avoiding the flat un-occluded SkyLight look of `SceneCaptureCube` and avoiding C11 viewport-resize D3D12 crashes.

## How It Works
1. Refuses to run in parallel with an open `UnrealEditor.exe` on `L_HK_Map` (prevents RAM/VRAM OOM; override with `--allow-parallel` only if needed).
2. Enables `MovieRenderPipeline` just-in-time via `.agents/scripts/enable_mrq.py` and **always** restores `IMMO_Client.uproject` (`--restore`) in `finally`.
3. Launches `UnrealEditor.exe` on `L_Login` with `-RenderOffScreen -Unattended -NoSplash -NoSound -NoPythonRemoteExecution -SCCProvider=None` and the 3 proven D3D12 barrier `-ExecCmds` flags.
4. Builds a 6-frame spawnable `CineCameraActor` sequence (`24×24 mm` @ `12 mm` = exact `90°×90°`, DOF/vignette/bloom/CA/MB off, Spatial=1, Temporal=1, TSR, DLSS off) and renders all 6 faces (`+X, +Y, -X, -Y, +Z, -Z`) to **16-bit EXR HDR** (or PNG) via MRQ PIE.
5. Stitches the 6 faces in Python 3.12 (`stitch_cubemap_equirect.py`) using the verified UE5 `TextureCubeExporterHDR` longitude convention (`-90°`, `+1`) into a `2:1` equirectangular `.hdr` + ACES preview PNG.
6. Optionally imports the `.hdr` into UE5 as a static `TextureCube` (`TC_HDR`) via headless `UnrealEditor-Cmd.exe -SCCProvider=None -nullrhi`.

## Usage (with `toolbuild` Python 3.12)
```powershell
# Dry-run preview
python workspace-scripts\cubemap\capture_cubemap_headless.py `
  --loc 17753.567546,-196299.633015,2574.277348 `
  --name TC_KWC_TattooShop_CineCube_01 `
  --dry-run

# Full offscreen EXR HDR capture + stitch + UE5 TextureCube import
python workspace-scripts\cubemap\capture_cubemap_headless.py `
  --loc 17753.567546,-196299.633015,2574.277348 `
  --name TC_KWC_TattooShop_CineCube_01 `
  --format exr --res 1024 `
  --import-ue /Game/Developers/hongczhu/Cubemaps
```
