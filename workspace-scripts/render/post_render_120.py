#!/usr/bin/env python3
"""Post-render pipeline (POST-ONLY, never launches Unreal) for Garage 120fps render.

1. Optionally runs flow_smear_gpu.py (SUB=4, K=32) on 120fps PNG sequence -> 30fps PNGs.
2. Encodes official cut (0..1856 => 1,857 frames @ 30fps = 61.90 s):
   - Master MP4: H.264 CRF 16, yuv420p, 2560x1440 @ 30fps (Garage_Full_flowsmear_30fps.mp4)
   - Share MP4:  H.264 CRF 21, maxrate 12M, 1920x1080 @ 30fps (Garage_Full_flowsmear_1080p30_share.mp4)
3. Generates poster JPEG (Garage_Full_flowsmear_poster.jpg) + full ffmpeg decode check.
4. Writes summary JSON (Garage_120_smear_summary.json).
"""

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path


def find_ffmpeg() -> str:
    w = shutil.which("ffmpeg")
    if w:
        return w
    raise FileNotFoundError("ffmpeg not found on PATH")


def run_cmd(cmd: list[str], desc: str) -> subprocess.CompletedProcess:
    print(f"\n>>> {desc}\n    {' '.join(cmd)}", flush=True)
    return subprocess.run(cmd, check=True, text=True, capture_output=True)


def verify_decode(ffmpeg: str, mp4_path: Path) -> tuple[bool, int]:
    proc = subprocess.run(
        [ffmpeg, "-v", "error", "-i", str(mp4_path), "-f", "null", "-"],
        text=True,
        capture_output=True,
    )
    ok = proc.returncode == 0 and proc.stderr.strip() == ""
    # Count frames with ffprobe if available
    ffprobe = shutil.which("ffprobe")
    frames = -1
    if ffprobe:
        p2 = subprocess.run(
            [
                ffprobe, "-v", "error", "-count_frames",
                "-select_streams", "v:0",
                "-show_entries", "stream=nb_read_frames",
                "-of", "default=nokey=1:noprint_wrappers=1",
                str(mp4_path),
            ],
            text=True,
            capture_output=True,
        )
        if p2.returncode == 0 and p2.stdout.strip().isdigit():
            frames = int(p2.stdout.strip())
    return ok, frames


def main() -> None:
    parser = argparse.ArgumentParser(description="Garage 120fps POST-ONLY flow-smear + MP4 delivery")
    parser.add_argument("--src", default=r"D:\WorkFiles\OG\Renders\Garage_D_120_Full")
    parser.add_argument("--out-root", default=r"D:\OG2\_renders")
    parser.add_argument("--smear-dir", default=r"D:\OG2\_renders\Garage_D_120_Full_flowsmear")
    parser.add_argument("--sub", type=int, default=4)
    parser.add_argument("--k", type=int, default=32)
    parser.add_argument("--flow-clamp", type=float, default=160.0)
    parser.add_argument("--cut-frames", type=int, default=1857, help="Official 30fps cut length (0..1856 => 1857 frames)")
    parser.add_argument("--no-resume", action="store_true", help="Recompute all frames even if output PNGs exist")
    parser.add_argument("--no-smear", action="store_true", help="Reuse existing smeared PNGs")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    out_root = Path(args.out_root)
    smear_dir = Path(args.smear_dir)
    smear_summary_path = out_root / "Garage_120_smear_summary.json"
    master_mp4 = out_root / "Garage_Full_flowsmear_30fps.mp4"
    share_mp4 = out_root / "Garage_Full_flowsmear_1080p30_share.mp4"
    poster_jpg = out_root / "Garage_Full_flowsmear_poster.jpg"

    smear_script = Path(__file__).resolve().parent / "flow_smear_gpu.py"

    if not args.no_smear:
        cmd = [
            sys.executable, str(smear_script),
            "--src", args.src,
            "--dst", str(smear_dir),
            "--sub", str(args.sub),
            "--k", str(args.k),
            "--flow-clamp", str(args.flow_clamp),
            "--summary-json", str(smear_summary_path),
        ]
        if not args.no_resume:
            cmd.append("--resume")
        if args.dry_run:
            cmd.append("--dry-run")
        subprocess.run(cmd, check=True)

    if args.dry_run:
        return

    ffmpeg = find_ffmpeg()
    input_pattern = str(smear_dir / "Garage_flowsmear.%04d.png")

    t_enc = time.perf_counter()
    # 1. Master 1440p30 H.264 CRF 16
    run_cmd(
        [
            ffmpeg, "-y",
            "-framerate", "30",
            "-start_number", "0",
            "-i", input_pattern,
            "-frames:v", str(args.cut_frames),
            "-c:v", "libx264",
            "-preset", "slow",
            "-crf", "16",
            "-pix_fmt", "yuv420p",
            "-movflags", "+faststart",
            str(master_mp4),
        ],
        f"Encode master 1440p30 ({args.cut_frames} frames, CRF 16)",
    )

    # 2. Share 1080p30 H.264 CRF 21 maxrate 12M
    run_cmd(
        [
            ffmpeg, "-y",
            "-framerate", "30",
            "-start_number", "0",
            "-i", input_pattern,
            "-frames:v", str(args.cut_frames),
            "-vf", "scale=1920:1080:flags=lanczos",
            "-c:v", "libx264",
            "-preset", "medium",
            "-crf", "21",
            "-maxrate", "12M",
            "-bufsize", "24M",
            "-pix_fmt", "yuv420p",
            "-movflags", "+faststart",
            str(share_mp4),
        ],
        f"Encode share 1080p30 ({args.cut_frames} frames, CRF 21 / 12M cap)",
    )

    # 3. Poster JPEG (peak-action frame ~975 in 30fps)
    poster_src = smear_dir / "Garage_flowsmear.0975.png"
    if not poster_src.is_file():
        poster_src = smear_dir / "Garage_flowsmear.0000.png"
    run_cmd(
        [ffmpeg, "-y", "-i", str(poster_src), "-q:v", "2", str(poster_jpg)],
        f"Export poster JPEG from {poster_src.name}",
    )

    # 4. Full decode verification
    master_ok, master_frames = verify_decode(ffmpeg, master_mp4)
    share_ok, share_frames = verify_decode(ffmpeg, share_mp4)

    enc_sec = round(time.perf_counter() - t_enc, 2)
    summary = {}
    if smear_summary_path.is_file():
        summary = json.loads(smear_summary_path.read_text(encoding="utf-8"))
    summary["delivery"] = {
        "cut_frames": args.cut_frames,
        "duration_sec": round(args.cut_frames / 30.0, 2),
        "encode_elapsed_sec": enc_sec,
        "master_mp4": {
            "path": str(master_mp4),
            "size_mb": round(master_mp4.stat().st_size / (1024 * 1024), 2),
            "decode_ok": master_ok,
            "frames": master_frames,
        },
        "share_mp4": {
            "path": str(share_mp4),
            "size_mb": round(share_mp4.stat().st_size / (1024 * 1024), 2),
            "decode_ok": share_ok,
            "frames": share_frames,
        },
        "poster_jpg": str(poster_jpg),
    }
    smear_summary_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print("\n=== DELIVERY SUMMARY ===")
    print(json.dumps(summary["delivery"], indent=2))
    if not (master_ok and share_ok and master_frames == args.cut_frames and share_frames == args.cut_frames):
        raise RuntimeError("MP4 decode or frame-count verification failed!")


if __name__ == "__main__":
    main()
