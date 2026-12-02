# FlowSmear Studio

Artist-friendly desktop tool for turning high-FPS UE5 image sequences (**120fps / 90fps / 240fps / custom**) into smooth, bidirectional GPU optical-flow motion-blurred **MP4** videos.

## Launch
Double-click **`d:\OG2\FlowSmear_Studio.bat`** (or `_agent_handoff\tools\flowsmear_gui\FlowSmear_Studio.bat`).

## Features
- **1-click FPS presets**:
  - **120 fps → 30 fps**: `SUB = 4, K = 32` (128 samples/frame), `flow_clamp = 160`
  - **90 fps → 30 fps**: `SUB = 3, K = 42` (126 samples/frame), `flow_clamp = 200`
  - **240 fps → 30 fps**: `SUB = 8, K = 16` (128 samples/frame), `flow_clamp = 96`
  - **Custom**: adjust `SUB`, `K`, output FPS, flow clamp, scene-cut guard, and DIS flow preset.
- **Direct GPU-to-MP4 streaming**: pipes smeared frames directly into `ffmpeg` stdin — **zero intermediate PNG disk bloat** unless *Also save smeared PNGs* is checked.
- **Instant Side-by-Side Preview**: scrub to any frame and click **Preview Frame (GPU)** (~0.4s on RTX 4090) to compare Raw vs. Flow-Smeared before running the full render.
- **Quality Modes**: Master (`CRF 16`, native resolution), Master + 1080p Share (both), or 1080p Share (`CRF 21, 12 Mbps cap`), with automatic `ffmpeg` decode + `ffprobe` frame-count verification.
- **CLI Mode**: `smear_core.py` also works headless:
  ```powershell
  D:\OG2\_venvs\flowsmear\Scripts\python.exe smear_core.py --src D:\OG2\_renders\Garage_D_90_Full --out D:\OG2\_renders\Garage_90_30fps.mp4 --sub 3 --k 42 --flow-clamp 200
  ```
