"""Host CLI: Headless / Offscreen CineCamera 360 Cubemap Capture for UE 5.8 IMMO_Client.

Runs a separate GPU offscreen UnrealEditor.exe (-RenderOffScreen -Unattended) with:
  - Just-in-time MRQ plugin toggle (enable_mrq.py -> guaranteed --restore in finally)
  - Proven D3D12 barrier -ExecCmds flags (prevents C9/C11)
  - 6-frame CineCamera MRQ PIE render (exact 90x90 deg square, Spatial=1, full Lumen GI/Reflections)
  - Automatic UE5-aligned 2:1 equirectangular .hdr stitching + ACES preview PNG
  - Optional headless (-nullrhi) UE5 TextureCube asset import

Example:
    python capture_cubemap_headless.py --loc 17753.5675,-196299.6330,2574.2773 --name TC_KWC_TattooShop_CineCube_01 --dry-run
    python capture_cubemap_headless.py --t3d pasted_actor.txt --name TC_KWC_Spot_01 --format exr --res 1024 --import-ue /Game/Developers/hongczhu/Cubemaps
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
WORKSPACE_ROOT = os.path.abspath(os.path.join(REPO_ROOT, ".."))
MACHINE_JSON = os.path.join(WORKSPACE_ROOT, ".agents", "state", "machine.local.json")
ENABLE_MRQ = os.path.join(REPO_ROOT, ".agents", "scripts", "enable_mrq.py")
UE_MRQ_SCRIPT = os.path.join(HERE, "ue_mrq_cubemap_6face.py")
UE_IMPORT_SCRIPT = os.path.join(HERE, "ue_import_texture_cube.py")
STITCH_SCRIPT = os.path.join(HERE, "stitch_cubemap_equirect.py")

LOGIN_MAP = "/Game/OG2/IMMOArts/Maps/Login/L_Login"
DEFAULT_MAP = "/Game/OG2/IMMOArts/Maps/World_Map/L_HK_Map"
D3D12_EXEC = (
    "d3d12.AllowDiscardResources 0,"
    "d3d12.BatchResourceBarriers 0,"
    "d3d12.DisableDiscardOfDepthResources 1"
)


def _load_machine() -> dict:
    if not os.path.isfile(MACHINE_JSON):
        raise SystemExit(
            f"Missing {MACHINE_JSON}. Run: python .agents/scripts/detect_machine.py"
        )
    with open(MACHINE_JSON, "r", encoding="utf-8") as f:
        return json.load(f)


def _parse_t3d_location(t3d_path: str) -> tuple[float, float, float]:
    with open(t3d_path, "r", encoding="utf-8", errors="ignore") as f:
        txt = f.read()
    m = re.search(
        r"RelativeLocation=\(X=([+-]?\d+(?:\.\d+)?),Y=([+-]?\d+(?:\.\d+)?),Z=([+-]?\d+(?:\.\d+)?)\)",
        txt,
    )
    if not m:
        raise SystemExit(f"No RelativeLocation=(X=...,Y=...,Z=...) found in {t3d_path}")
    return (float(m.group(1)), float(m.group(2)), float(m.group(3)))


def _editor_is_running() -> bool:
    cp = subprocess.run(
        ["tasklist", "/FI", "IMAGENAME eq UnrealEditor.exe", "/NH"],
        capture_output=True,
        text=True,
        check=False,
    )
    return "UnrealEditor.exe" in cp.stdout


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Headless offscreen CineCamera cubemap capture for IMMO_Client.")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--loc", help="World coordinates X,Y,Z (e.g. 17753.57,-196299.63,2574.28)")
    g.add_argument("--t3d", help="Path to a text file containing a pasted UE actor T3D snippet")
    ap.add_argument("--name", required=True, help="Output cubemap base name (e.g. TC_KWC_TattooShop_CineCube_01)")
    ap.add_argument("--map", default=DEFAULT_MAP, help=f"UE map path (default: {DEFAULT_MAP})")
    ap.add_argument("--res", type=int, default=1024, help="Per-face square resolution (default: 1024)")
    ap.add_argument("--format", choices=("exr", "png"), default="exr", help="MRQ face format (default: exr HDR)")
    ap.add_argument("--warmup", type=int, default=32, help="MRQ Lumen render warm-up frames (default: 32)")
    ap.add_argument("--hold-frames", type=int, default=4, help="Frames held per cubemap face for Lumen/TSR settle (default: 4)")
    ap.add_argument("--ev-lock", type=float, default=None, help="Optional fixed EV100 lock (min=max)")
    ap.add_argument("--ev-bias", type=float, default=None, help="Optional Exposure Bias override")
    ap.add_argument("--out-dir", default=r"D:\WorkFiles\OG\Exports", help="Output folder for stitched .hdr")
    ap.add_argument("--import-ue", default="", help="Optional UE destination folder for TextureCube import (e.g. /Game/Developers/hongczhu/Cubemaps)")
    ap.add_argument("--allow-parallel", action="store_true", help="Allow launching while another UnrealEditor.exe is running (not recommended on L_HK_Map)")
    ap.add_argument("--dry-run", action="store_true", help="Print plan & command without executing")
    args = ap.parse_args(argv)

    if args.loc:
        parts = [float(x.strip()) for x in args.loc.split(",")]
        if len(parts) != 3:
            raise SystemExit("--loc must be X,Y,Z")
        loc = parts
    else:
        loc = list(_parse_t3d_location(args.t3d))

    m = _load_machine()
    uproject = m["uproject"]
    editor_cmd = m["unrealEditorCmd"]
    editor_exe = editor_cmd.replace("UnrealEditor-Cmd.exe", "UnrealEditor.exe")
    py312 = m["python"]["toolbuild"]

    if not os.path.isfile(editor_exe):
        raise SystemExit(f"UnrealEditor.exe not found at {editor_exe}")

    work_dir = os.path.join(tempfile.gettempdir(), f"og_cubemap_{args.name}")
    faces_dir = os.path.join(work_dir, "faces")
    job_json = os.path.join(work_dir, "job.json")
    status_file = os.path.join(work_dir, "render_status.json")
    out_hdr = os.path.join(args.out_dir, f"{args.name}.hdr")
    out_preview = os.path.join(args.out_dir, f"{args.name}_preview.png")

    job_cfg = {
        "map": args.map,
        "location": loc,
        "res": args.res,
        "format": args.format,
        "warmup": args.warmup,
        "hold_frames": args.hold_frames,
        "ev_lock": args.ev_lock,
        "ev_bias": args.ev_bias,
        "faces_dir": faces_dir,
        "status_file": status_file,
    }

    ue_script_fwd = UE_MRQ_SCRIPT.replace("\\", "/")
    ue_cmd = [
        editor_exe,
        uproject,
        LOGIN_MAP,
        "-RenderOffScreen",
        "-Unattended",
        "-NoSplash",
        "-NoSound",
        "-NoPythonRemoteExecution",
        "-SCCProvider=None",
        # IMPORTANT: Use `py <script>` inside -ExecCmds instead of -ExecutePythonScript,
        # because -ExecutePythonScript auto-queues `QUIT_EDITOR` right when main() returns,
        # which kills async MRQ PIE before frame 0! Our on_executor_finished calls quit_editor().
        f"-ExecCmds={D3D12_EXEC},py {ue_script_fwd}",
    ]

    plan = {
        "name": args.name,
        "location": loc,
        "map": args.map,
        "res": args.res,
        "format": args.format,
        "out_hdr": out_hdr,
        "out_preview": out_preview,
        "import_ue": args.import_ue or None,
        "editor_already_running": _editor_is_running(),
        "ue_command": ue_cmd,
    }

    if args.dry_run:
        print(json.dumps(plan, indent=2))
        return 0

    if plan["editor_already_running"] and not args.allow_parallel:
        raise SystemExit(
            "REFUSED: UnrealEditor.exe is already running. Close it first (L_HK_Map uses ~70 GB RAM + most VRAM) "
            "or pass --allow-parallel if you know you have headroom."
        )

    os.makedirs(faces_dir, exist_ok=True)
    with open(job_json, "w", encoding="utf-8") as f:
        json.dump(job_cfg, f, indent=2)

    # 1. Just-in-time enable MRQ plugin (always restored in finally!)
    print("[1/4] Enabling MovieRenderPipeline just-in-time...")
    subprocess.run([py312, ENABLE_MRQ], check=True)
    try:
        # 2. Launch offscreen GPU UnrealEditor.exe to render 6 MRQ CineCamera faces
        print(f"[2/4] Launching offscreen UnrealEditor.exe for 6x {args.res}x{args.res} {args.format.upper()} faces...")
        env = os.environ.copy()
        env["OG_CUBEMAP_JOB_JSON"] = job_json
        cp = subprocess.run(ue_cmd, env=env, check=False)
        if not os.path.isfile(status_file):
            raise SystemExit(f"Offscreen render exited ({cp.returncode}) without writing {status_file}")
        with open(status_file, "r", encoding="utf-8") as f:
            rstat = json.load(f)
        if not rstat.get("ok"):
            raise SystemExit(f"MRQ render failed: {json.dumps(rstat, indent=2)}")
    finally:
        print("[cleanup] Restoring original IMMO_Client.uproject (MRQ disabled)...")
        subprocess.run([py312, ENABLE_MRQ, "--restore"], check=False)

    # 3. Stitch 6 faces into UE-aligned 2:1 equirectangular .hdr + preview PNG
    print(f"[3/4] Stitching 6 faces -> {out_hdr}...")
    subprocess.run(
        [
            py312,
            STITCH_SCRIPT,
            "--in-dir", faces_dir,
            "--out-hdr", out_hdr,
            "--width", str(args.res * 2),
            "--preview", out_preview,
        ],
        check=True,
    )

    # 4. Optional headless -nullrhi TextureCube import into UE5
    if args.import_ue:
        print(f"[4/4] Importing TextureCube into {args.import_ue}/{args.name} (-nullrhi)...")
        imp_json = os.path.join(work_dir, "import.json")
        imp_status = os.path.join(work_dir, "import_status.json")
        with open(imp_json, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "hdr_path": out_hdr,
                    "dest_dir": args.import_ue,
                    "asset_name": args.name,
                    "status_file": imp_status,
                },
                f,
                indent=2,
            )
        env = os.environ.copy()
        env["OG_CUBEMAP_IMPORT_JSON"] = imp_json
        subprocess.run(
            [
                editor_cmd,
                uproject,
                "-SCCProvider=None",
                "-nullrhi",
                "-Unattended",
                "-NoSplash",
                f"-ExecutePythonScript={UE_IMPORT_SCRIPT}",
            ],
            env=env,
            check=True,
        )
        with open(imp_status, "r", encoding="utf-8") as f:
            print(f.read())

    print(f"DONE: {out_hdr}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
