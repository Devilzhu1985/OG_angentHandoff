# Active Session Handoff (OG2 / IMMO)

- **Last Updated**: 2026-12-01 (end-of-day park on HONGCZHU-PC2)
- **Full Reference Archive**: `handoff/archive/OG2_IMMO_完整交接_2026-11-30.md`
- **Machine-Local State**: `.agents/state/machine.local.json` (gitignored; regenerate on any new box with `.\_agent_handoff\setup_box.ps1`)

## Completed Today (2026-12-01)
1. **Portable Safety Guards, 11 Skills & 118+ Scripts**:
   - Hard-enforced `PreToolUse` hook (blocks `p4 submit` and uncl'd P4 mutations; `force_ask` on `p4 revert` / force-deletes) + `PostToolUse` edit ledger.
   - Integrated all 9 OG skills (`og-material-swap`, `og-texture-pipeline`, `og-mesh-importer`, `og-mesh-decal`, `og2-unreal-asset-import`, `hunyuan3d-props-pipeline`, `h-art-asset-planner`, `static-html-bundle`, `grill-me`) + `park` & `resume`.
   - Added idempotent post-sync `enable_mrq.py` (+ `Enable_MRQ.bat` and `Launch_Editor_SafeMRQ.bat`) because Perforce restricts checkout/shelving on `IMMO_Client.uproject`.
2. **Garage 120fps Re-Render + RTX 4090 Bidirectional GPU Flow Smear (Updated Lighting + 125% Supersampling)**:
   - Confirmed **C9** in `ue-crash-log.md`: `spatial_sample_count > 1` (`Spatial 4`) triggers `D3D12LegacyBarriers.cpp:339` (`HandleResourceDiscardTransitions`) on Frame 0 after warm-up even on fresh `L_Login` with boot `-ExecCmds`.
   - **Proven 0-crash config**: `Spatial 1 + TSR + r.ScreenPercentage 125`, `temporal = 1`, all 7 engine MB cvars = `0`, 3 D3D12 cvars active.
   - Rendered **7,482 / 7,482** fresh PNGs (`Demo_garage_seq_raw.Layer1.0000..7481.png`, 2560x1440, 41.10 GB) in **25.2 min** with 0 crashes -> `D:\OG2\_renders\Garage_D_120_Full_v2\`.
   - Ran RTX 4090 bidirectional GPU optical-flow smear (`SUB=4, K=32` = 128 samples/frame, `flow_clamp=160`, `0.384 s/frame`) -> `D:\OG2\_renders\Garage_D_120_Full_v2_flowsmear\`.
   - Encoded & decode-verified official **1,857-frame (61.90s @ 30fps)** deliverables:
     - Master 1440p30 CRF 16: `D:\OG2\_renders\Garage_Full_flowsmear_v2_30fps.mp4` (146.45 MB, `decode_ok: true`)
     - Share 1080p30 CRF 21 / 12M: `D:\OG2\_renders\Garage_Full_flowsmear_v2_1080p30_share.mp4` (52.10 MB, `decode_ok: true`)
     - Poster JPEG: `D:\OG2\_renders\Garage_Full_flowsmear_v2_poster.jpg`
3. **Prepared 90fps Alternate Pass (For Splicing Out Random Mid-Video Chaos Cloth Pop)**:
   - Wrote `workspace-scripts/render/launch_90_render.py` (`90 fps`, `warm_up = 96`, `Spatial 1 + TSR + r.ScreenPercentage 125`, `temporal = 1`, engine MB off, output `D:\OG2\_renders\Garage_D_90_Full`).
   - Ready to launch once Editor is on `L_Login` (paused because Editor was on `L_ChrLookDev_AXin`).

## Exact Next Step on Resume
1. **Garage 90fps Cloth-Pop Patch Render**:
   - Open Editor on `L_Login` (via `Launch_Editor_SafeMRQ.bat` or normal launch after `Enable_MRQ.bat`).
   - Run `launch_90_render.py` (~19 min for ~5,612 PNGs -> `D:\OG2\_renders\Garage_D_90_Full`).
   - Run `flow_smear_gpu.py --sub 3 --k 42 --flow-clamp 200` (126 samples/frame) -> encode exact 1,857-frame `Garage_Full_flowsmear_90fps_30fps.mp4` aligned to `Garage_Full_flowsmear_v2_30fps.mp4` for splicing.
2. **Other Pending Workstreams (from 2026-11-30 Archive)**:
   - WaterWellBaseSkirt A-D Nanite keep variants (50/25/15/5) in `L_PebbleMesh_Review` (preserve CL 252398 collision edits).
   - Ground2 Asphalt 3 MIs write-back (`M_Variation_Simple`) from `L_Login` once Hong approves.
   - Decide fate of `MI_GroundPebble_A_ConcreteBC_POM` / `_v2`.
