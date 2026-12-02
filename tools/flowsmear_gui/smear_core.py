#!/usr/bin/env python3
"""Core GPU-accelerated bidirectional optical-flow smear & MP4 encoding engine.

Supports 120fps / 90fps / 240fps (or custom) image sequences -> 30fps (or custom) MP4:
- Auto-discovers numbered image sequences (.png, .jpg, .jpeg, .tga, .bmp, .tif, .tiff)
- Half-resolution CPU DIS dense optical flow (bidirectional forward + backward)
- Hard scene-cut guard (prevents smearing across camera cuts)
- Flow magnitude clamping (preserves fast whip-pans without banding)
- CUDA PyTorch F.grid_sample bidirectional blending (with automatic CPU cv2.remap fallback)
- Streams smeared frames directly to ffmpeg stdin pipe (zero temp PNG disk bloat) OR
  optionally writes smeared PNGs on disk
- Single-frame preview API for instant Before/After inspection in the GUI
- Full ffmpeg decode + ffprobe frame-count verification
"""

from __future__ import annotations

import concurrent.futures
import dataclasses
import os
import queue
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Callable

import cv2
import numpy as np

try:
    import torch
    import torch.nn.functional as F
except ImportError:  # pragma: no cover
    torch = None
    F = None


SUPPORTED_EXTS = {".png", ".jpg", ".jpeg", ".tga", ".bmp", ".tif", ".tiff"}

FPS_PRESETS = {
    "120 fps -> 30 fps": {"in_fps": 120, "out_fps": 30, "sub": 4, "k": 32, "flow_clamp": 160.0},
    "90 fps -> 30 fps": {"in_fps": 90, "out_fps": 30, "sub": 3, "k": 42, "flow_clamp": 200.0},
    "240 fps -> 30 fps": {"in_fps": 240, "out_fps": 30, "sub": 8, "k": 16, "flow_clamp": 96.0},
}


@dataclasses.dataclass
class SequenceInfo:
    folder: Path
    prefix: str
    ext: str
    frames: list[tuple[int, Path]]
    width: int
    height: int
    missing_count: int
    first_index: int
    last_index: int

    @property
    def count(self) -> int:
        return len(self.frames)


@dataclasses.dataclass
class SmearJobConfig:
    src_dir: Path
    output_mp4: Path
    prefix: str | None = None
    out_fps: int = 30
    sub: int = 4
    k_steps: int = 32
    flow_clamp: float = 160.0
    cut_threshold: float = 35.0
    dis_preset: str = "medium"
    quality_mode: str = "master"  # "master" | "both" | "share"
    start_out: int = 0
    end_out: int = -1  # -1 = all complete output frames
    keep_pngs: bool = False
    png_dir: Path | None = None
    verify_decode: bool = True
    workers: int = 8
    batch_k: int = 8
    use_gpu: bool = True


def get_device_info() -> tuple[bool, str]:
    if torch is not None and torch.cuda.is_available():
        try:
            return True, f"CUDA: {torch.cuda.get_device_name(0)}"
        except Exception:
            return True, "CUDA GPU"
    return False, "CPU Fallback (CUDA unavailable)"


def find_ffmpeg() -> str:
    w = shutil.which("ffmpeg")
    if w:
        return w
    for cand in (
        Path.home() / "AppData/Local/Microsoft/WinGet/Links/ffmpeg.exe",
        Path(r"C:\Program Files\ShareX\ffmpeg.exe"),
    ):
        if cand.is_file():
            return str(cand)
    raise FileNotFoundError("ffmpeg.exe not found on PATH. Please install ffmpeg.")


def find_ffprobe() -> str | None:
    w = shutil.which("ffprobe")
    if w:
        return w
    ffmpeg = find_ffmpeg()
    sib = Path(ffmpeg).with_name("ffprobe.exe")
    return str(sib) if sib.is_file() else None


def scan_sequences(src_dir: Path) -> list[SequenceInfo]:
    """Discover all numbered image sequences in `src_dir`, largest first."""
    if not src_dir.is_dir():
        raise FileNotFoundError(f"Input folder does not exist: {src_dir}")

    groups: dict[tuple[str, str], list[tuple[int, Path]]] = {}
    pattern = re.compile(r"^(.+?)[._-]?(\d+)$")

    for entry in os.scandir(src_dir):
        if not entry.is_file():
            continue
        p = Path(entry.path)
        ext = p.suffix.lower()
        if ext not in SUPPORTED_EXTS:
            continue
        m = pattern.match(p.stem)
        if not m:
            continue
        pfx, num_str = m.group(1).rstrip("._-"), m.group(2)
        groups.setdefault((pfx, ext), []).append((int(num_str), p))

    results: list[SequenceInfo] = []
    for (pfx, ext), items in groups.items():
        items.sort(key=lambda kv: kv[0])
        sample = cv2.imread(str(items[0][1]), cv2.IMREAD_COLOR)
        if sample is None:
            continue
        h, w = sample.shape[:2]
        first_i, last_i = items[0][0], items[-1][0]
        expected_span = (last_i - first_i) + 1
        missing = max(0, expected_span - len(items))
        results.append(
            SequenceInfo(
                folder=src_dir,
                prefix=pfx,
                ext=ext,
                frames=items,
                width=w,
                height=h,
                missing_count=missing,
                first_index=first_i,
                last_index=last_i,
            )
        )

    results.sort(key=lambda s: s.count, reverse=True)
    return results


def make_dis(preset: str = "medium") -> cv2.DISOpticalFlow:
    presets = {
        "ultrafast": cv2.DISOPTICAL_FLOW_PRESET_ULTRAFAST,
        "fast": cv2.DISOPTICAL_FLOW_PRESET_FAST,
        "medium": cv2.DISOPTICAL_FLOW_PRESET_MEDIUM,
    }
    return cv2.DISOpticalFlow_create(presets.get(preset, cv2.DISOPTICAL_FLOW_PRESET_MEDIUM))


def compute_bidir_flow_half(
    img_a: np.ndarray,
    img_b: np.ndarray,
    dis: cv2.DISOpticalFlow,
    cut_threshold: float,
) -> tuple[np.ndarray, np.ndarray, bool]:
    h, w = img_a.shape[:2]
    hh, hw = max(1, h // 2), max(1, w // 2)
    ga = cv2.cvtColor(cv2.resize(img_a, (hw, hh), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    gb = cv2.cvtColor(cv2.resize(img_b, (hw, hh), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)

    mae = float(np.mean(np.abs(ga.astype(np.float32) - gb.astype(np.float32))))
    if mae >= cut_threshold:
        zeros = np.zeros((hh, hw, 2), dtype=np.float32)
        return zeros, zeros, True

    fl_fwd = dis.calc(ga, gb, None).astype(np.float32) * 2.0
    fl_bwd = dis.calc(gb, ga, None).astype(np.float32) * 2.0
    return fl_fwd, fl_bwd, False


def prepare_job_cpu(
    out_idx: int,
    sub_paths: list[Path],
    next_path: Path | None,
    preset: str,
    cut_threshold: float,
) -> tuple[int, list[np.ndarray], list[tuple[np.ndarray, np.ndarray, bool]], int]:
    dis = make_dis(preset)
    imgs = []
    for p in sub_paths:
        im = cv2.imread(str(p), cv2.IMREAD_COLOR)
        if im is None:
            raise RuntimeError(f"Failed to read image: {p}")
        imgs.append(im)

    nxt = cv2.imread(str(next_path), cv2.IMREAD_COLOR) if next_path is not None else None
    if nxt is None:
        nxt = imgs[-1]
    imgs.append(nxt)

    pairs = []
    cuts = 0
    for j in range(len(sub_paths)):
        fl_fwd, fl_bwd, is_cut = compute_bidir_flow_half(imgs[j], imgs[j + 1], dis, cut_threshold)
        if is_cut:
            cuts += 1
        pairs.append((fl_fwd, fl_bwd, is_cut))

    return out_idx, imgs, pairs, cuts


class BidirSmearEngine:
    """Bidirectional K-step optical-flow warper (CUDA GPU with CPU cv2.remap fallback)."""

    def __init__(self, height: int, width: int, k_steps: int, flow_clamp: float, use_gpu: bool = True):
        self.height = height
        self.width = width
        self.k_steps = k_steps
        self.flow_clamp = flow_clamp
        self.use_gpu = bool(use_gpu and torch is not None and torch.cuda.is_available())
        self.alphas = [(k + 0.5) / k_steps for k in range(k_steps)]

        if self.use_gpu:
            self.device = torch.device("cuda")
            ys = torch.linspace(-1.0, 1.0, height, device=self.device, dtype=torch.float32)
            xs = torch.linspace(-1.0, 1.0, width, device=self.device, dtype=torch.float32)
            grid_y, grid_x = torch.meshgrid(ys, xs, indexing="ij")
            self.base_grid = torch.stack((grid_x, grid_y), dim=-1).unsqueeze(0).contiguous()
            self.scale_x = 2.0 / max(width - 1, 1)
            self.scale_y = 2.0 / max(height - 1, 1)
        else:
            self.device = None
            self.grid_y_np, self.grid_x_np = np.mgrid[0:height, 0:width].astype(np.float32)

    def _upload_flow_norm(self, fl_half: np.ndarray):
        fl_t = torch.from_numpy(fl_half).to(self.device, non_blocking=True).permute(2, 0, 1).unsqueeze(0)
        fl_full = F.interpolate(fl_t, size=(self.height, self.width), mode="bilinear", align_corners=True)
        if self.flow_clamp > 0.0:
            mag = torch.linalg.norm(fl_full, dim=1, keepdim=True).clamp(min=1e-6)
            fl_full = fl_full * torch.clamp(self.flow_clamp / mag, max=1.0)
        return torch.stack((fl_full[:, 0] * self.scale_x, fl_full[:, 1] * self.scale_y), dim=-1)

    def smear_frame(
        self,
        imgs: list[np.ndarray],
        pairs: list[tuple[np.ndarray, np.ndarray, bool]],
        batch_k: int = 8,
    ) -> np.ndarray:
        if self.use_gpu:
            return self._smear_gpu(imgs, pairs, batch_k=batch_k)
        return self._smear_cpu(imgs, pairs)

    def _smear_gpu(
        self,
        imgs: list[np.ndarray],
        pairs: list[tuple[np.ndarray, np.ndarray, bool]],
        batch_k: int = 8,
    ) -> np.ndarray:
        with torch.inference_mode():
            sub = len(pairs)
            accum = torch.zeros((1, 3, self.height, self.width), device=self.device, dtype=torch.float32)
            total_samples = sub * self.k_steps

            gpu_imgs = [
                torch.from_numpy(im).to(self.device, non_blocking=True).permute(2, 0, 1).unsqueeze(0).to(torch.float32)
                for im in imgs
            ]

            for j in range(sub):
                fl_fwd_np, fl_bwd_np, is_cut = pairs[j]
                im0, im1 = gpu_imgs[j], gpu_imgs[j + 1]
                if is_cut:
                    accum += im0 * float(self.k_steps)
                    continue

                fl_fwd = self._upload_flow_norm(fl_fwd_np)
                fl_bwd = self._upload_flow_norm(fl_bwd_np)

                for start in range(0, self.k_steps, batch_k):
                    chunk_t = self.alphas[start : start + batch_k]
                    b = len(chunk_t)
                    t_grid = torch.tensor(chunk_t, device=self.device, dtype=torch.float32).view(b, 1, 1, 1)
                    w0 = F.grid_sample(
                        im0.expand(b, -1, -1, -1),
                        self.base_grid + t_grid * fl_bwd,
                        mode="bilinear",
                        padding_mode="border",
                        align_corners=True,
                    )
                    w1 = F.grid_sample(
                        im1.expand(b, -1, -1, -1),
                        self.base_grid + (1.0 - t_grid) * fl_fwd,
                        mode="bilinear",
                        padding_mode="border",
                        align_corners=True,
                    )
                    accum += ((1.0 - t_grid) * w0 + t_grid * w1).sum(dim=0, keepdim=True)

            out = (accum / float(total_samples)).squeeze(0).permute(1, 2, 0)
            return out.round().clamp(0.0, 255.0).to(torch.uint8).cpu().numpy()

    def _smear_cpu(
        self,
        imgs: list[np.ndarray],
        pairs: list[tuple[np.ndarray, np.ndarray, bool]],
    ) -> np.ndarray:
        sub = len(pairs)
        accum = np.zeros((self.height, self.width, 3), dtype=np.float32)
        total_samples = sub * self.k_steps
        for j in range(sub):
            fl_fwd_h, fl_bwd_h, is_cut = pairs[j]
            im0, im1 = imgs[j], imgs[j + 1]
            if is_cut:
                accum += im0.astype(np.float32) * float(self.k_steps)
                continue
            fl_fwd = cv2.resize(fl_fwd_h, (self.width, self.height), interpolation=cv2.INTER_LINEAR)
            fl_bwd = cv2.resize(fl_bwd_h, (self.width, self.height), interpolation=cv2.INTER_LINEAR)
            if self.flow_clamp > 0.0:
                for fl in (fl_fwd, fl_bwd):
                    mag = np.linalg.norm(fl, axis=-1, keepdims=True)
                    scale = np.minimum(1.0, self.flow_clamp / np.maximum(mag, 1e-6))
                    fl *= scale
            for t in self.alphas:
                w0 = cv2.remap(
                    im0,
                    self.grid_x_np + t * fl_bwd[..., 0],
                    self.grid_y_np + t * fl_bwd[..., 1],
                    cv2.INTER_LINEAR,
                    borderMode=cv2.BORDER_REPLICATE,
                )
                w1 = cv2.remap(
                    im1,
                    self.grid_x_np + (1.0 - t) * fl_fwd[..., 0],
                    self.grid_y_np + (1.0 - t) * fl_fwd[..., 1],
                    cv2.INTER_LINEAR,
                    borderMode=cv2.BORDER_REPLICATE,
                )
                accum += (1.0 - t) * w0.astype(np.float32) + t * w1.astype(np.float32)
        return np.clip(np.rint(accum / float(total_samples)), 0, 255).astype(np.uint8)


def preview_single_frame(
    seq: SequenceInfo,
    out_frame_idx: int,
    sub: int,
    k_steps: int,
    flow_clamp: float,
    cut_threshold: float = 35.0,
    dis_preset: str = "medium",
    use_gpu: bool = True,
) -> tuple[np.ndarray, np.ndarray, float]:
    """Return (raw_bgr, smeared_bgr, elapsed_sec) for a single output frame index."""
    t0 = time.perf_counter()
    max_out = seq.count // sub
    if max_out <= 0:
        raise ValueError(f"Sequence has {seq.count} frames, fewer than SUB={sub}.")
    idx = max(0, min(out_frame_idx, max_out - 1))
    base_i = idx * sub
    sub_paths = [seq.frames[base_i + j][1] for j in range(sub)]
    next_path = seq.frames[base_i + sub][1] if (base_i + sub) < seq.count else None

    _, imgs, pairs, _ = prepare_job_cpu(idx, sub_paths, next_path, dis_preset, cut_threshold)
    engine = BidirSmearEngine(seq.height, seq.width, k_steps, flow_clamp, use_gpu=use_gpu)
    smeared = engine.smear_frame(imgs, pairs)
    return imgs[0], smeared, time.perf_counter() - t0


def verify_mp4_decode(ffmpeg: str, mp4_path: Path) -> tuple[bool, int]:
    proc = subprocess.run(
        [ffmpeg, "-v", "error", "-i", str(mp4_path), "-f", "null", "-"],
        text=True,
        capture_output=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    ok = proc.returncode == 0 and proc.stderr.strip() == ""
    frames = -1
    ffprobe = find_ffprobe()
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
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if p2.returncode == 0 and p2.stdout.strip().isdigit():
            frames = int(p2.stdout.strip())
    return ok, frames


def _build_ffmpeg_pipe_cmd(ffmpeg: str, width: int, height: int, out_fps: int, out_path: Path, quality: str) -> list[str]:
    cmd = [
        ffmpeg, "-y",
        "-f", "rawvideo",
        "-vcodec", "rawvideo",
        "-pix_fmt", "bgr24",
        "-s", f"{width}x{height}",
        "-r", str(out_fps),
        "-i", "-",
    ]
    if quality == "share":
        if width > 1920 or height > 1080:
            cmd += ["-vf", "scale=1920:1080:flags=lanczos"]
        cmd += [
            "-c:v", "libx264", "-preset", "medium", "-crf", "21",
            "-maxrate", "12M", "-bufsize", "24M",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart",
            str(out_path),
        ]
    else:
        cmd += [
            "-c:v", "libx264", "-preset", "slow", "-crf", "16",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart",
            str(out_path),
        ]
    return cmd


def run_smear_pipeline(
    cfg: SmearJobConfig,
    seq: SequenceInfo | None = None,
    cancel_event: threading.Event | None = None,
    on_progress: Callable[[int, int, float, float, int, np.ndarray | None], None] | None = None,
    on_log: Callable[[str], None] | None = None,
) -> dict:
    """Run full bidirectional GPU smear -> MP4 encoding pipeline.

    Streams frames directly to ffmpeg stdin pipe (zero temp PNG overhead unless cfg.keep_pngs=True).
    """
    log = on_log or (lambda msg: print(msg, flush=True))
    cancel = cancel_event or threading.Event()

    if seq is None:
        seqs = scan_sequences(cfg.src_dir)
        if not seqs:
            raise FileNotFoundError(f"No numbered image sequences found in {cfg.src_dir}")
        if cfg.prefix:
            matches = [s for s in seqs if s.prefix == cfg.prefix]
            if not matches:
                raise FileNotFoundError(f"Sequence prefix {cfg.prefix!r} not found in {cfg.src_dir}")
            seq = matches[0]
        else:
            seq = seqs[0]

    ffmpeg = find_ffmpeg()
    total_avail = seq.count // cfg.sub
    start_out = max(0, cfg.start_out)
    end_out = total_avail if cfg.end_out < 0 else min(cfg.end_out, total_avail)
    num_frames = max(0, end_out - start_out)
    if num_frames <= 0:
        raise ValueError(f"No output frames in range [{start_out}, {end_out}) (avail={total_avail}).")

    cfg.output_mp4.parent.mkdir(parents=True, exist_ok=True)
    png_dir = None
    if cfg.keep_pngs:
        png_dir = cfg.png_dir or (cfg.output_mp4.parent / f"{cfg.output_mp4.stem}_pngs")
        png_dir.mkdir(parents=True, exist_ok=True)

    cv2.setNumThreads(1)
    engine = BidirSmearEngine(seq.height, seq.width, cfg.k_steps, cfg.flow_clamp, use_gpu=cfg.use_gpu)
    dev_label = get_device_info()[1] if engine.use_gpu else "CPU (cv2.remap)"
    log(f"Source: {seq.folder} | prefix={seq.prefix!r} | {seq.count} frames ({seq.width}x{seq.height})")
    log(f"Settings: SUB={cfg.sub}, K={cfg.k_steps} ({cfg.sub * cfg.k_steps} samples/frame), clamp={cfg.flow_clamp}, {cfg.out_fps} fps")
    log(f"Range: [{start_out}, {end_out}) => {num_frames} output frames ({num_frames / cfg.out_fps:.2f}s) | Device: {dev_label}")

    # Primary encoder target
    primary_quality = "share" if cfg.quality_mode == "share" else "master"
    ff_cmd = _build_ffmpeg_pipe_cmd(ffmpeg, seq.width, seq.height, cfg.out_fps, cfg.output_mp4, primary_quality)
    log(f"Streaming directly to ffmpeg -> {cfg.output_mp4}")

    ff_proc = subprocess.Popen(
        ff_cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )

    # Drain ffmpeg stderr in background to prevent pipe buffer deadlock
    ff_stderr_lines: list[str] = []

    def _drain_stderr() -> None:
        assert ff_proc.stderr is not None
        for line in iter(ff_proc.stderr.readline, b""):
            ff_stderr_lines.append(line.decode("utf-8", errors="replace").rstrip())

    stderr_thread = threading.Thread(target=_drain_stderr, daemon=True)
    stderr_thread.start()

    todo = []
    for out_idx in range(start_out, end_out):
        base_i = out_idx * cfg.sub
        sub_paths = [seq.frames[base_i + j][1] for j in range(cfg.sub)]
        next_path = seq.frames[base_i + cfg.sub][1] if (base_i + cfg.sub) < seq.count else None
        todo.append((out_idx, sub_paths, next_path))

    prefetch_q: queue.Queue = queue.Queue(maxsize=max(4, cfg.workers * 2))
    png_exec = concurrent.futures.ThreadPoolExecutor(max_workers=4) if cfg.keep_pngs else None
    png_futs: list[concurrent.futures.Future] = []
    png_params = [cv2.IMWRITE_PNG_COMPRESSION, 1]

    def _write_png(path: Path, arr: np.ndarray) -> None:
        tmp = path.with_suffix(".tmp.png")
        if not cv2.imwrite(str(tmp), arr, png_params):
            raise RuntimeError(f"Failed writing {tmp}")
        os.replace(tmp, path)

    def producer() -> None:
        try:
            with concurrent.futures.ThreadPoolExecutor(max_workers=cfg.workers) as pool:
                pending: list[concurrent.futures.Future] = []
                max_in_flight = max(cfg.workers * 2, 10)
                for out_idx, sub_paths, next_path in todo:
                    if cancel.is_set():
                        break
                    pending.append(
                        pool.submit(prepare_job_cpu, out_idx, sub_paths, next_path, cfg.dis_preset, cfg.cut_threshold)
                    )
                    if len(pending) >= max_in_flight:
                        prefetch_q.put(pending.pop(0).result())
                for fut in pending:
                    if cancel.is_set():
                        break
                    prefetch_q.put(fut.result())
        except Exception as exc:
            prefetch_q.put(exc)
        finally:
            prefetch_q.put(None)

    prod_thread = threading.Thread(target=producer, daemon=True)
    prod_thread.start()

    t0 = time.perf_counter()
    done_count = 0
    total_cuts = 0
    aborted = False

    try:
        assert ff_proc.stdin is not None
        while True:
            item = prefetch_q.get()
            if item is None:
                break
            if isinstance(item, Exception):
                raise item
            if cancel.is_set():
                aborted = True
                break

            out_idx, imgs, pairs, cuts = item
            total_cuts += cuts
            smeared = engine.smear_frame(imgs, pairs, batch_k=cfg.batch_k)

            ff_proc.stdin.write(smeared.tobytes())

            if png_exec is not None and png_dir is not None:
                while len(png_futs) >= 12:
                    png_futs.pop(0).result()
                out_png = png_dir / f"{cfg.output_mp4.stem}.{out_idx:04d}.png"
                png_futs.append(png_exec.submit(_write_png, out_png, smeared.copy()))

            done_count += 1
            elapsed = time.perf_counter() - t0
            spf = elapsed / done_count
            eta_s = spf * (num_frames - done_count)
            if on_progress is not None:
                thumb = smeared if (done_count == 1 or done_count % 15 == 0 or done_count == num_frames) else None
                on_progress(done_count, num_frames, spf, eta_s, total_cuts, thumb)
            elif done_count == 1 or done_count % 50 == 0 or done_count == num_frames:
                log(f"[{done_count:4d}/{num_frames:4d}] {spf:.3f} s/frame | ETA {eta_s/60.0:.1f} min | cuts={total_cuts}")
    finally:
        try:
            if ff_proc.stdin:
                ff_proc.stdin.close()
        except Exception:
            pass
        if aborted:
            ff_proc.terminate()
        ff_rc = ff_proc.wait()
        stderr_thread.join(timeout=5)
        for wf in png_futs:
            wf.result()
        if png_exec is not None:
            png_exec.shutdown(wait=True)
        prod_thread.join(timeout=5)

    if aborted or cancel.is_set():
        log("Cancelled by user.")
        return {"cancelled": True, "processed": done_count}

    if ff_rc != 0:
        tail = "\n".join(ff_stderr_lines[-15:])
        raise RuntimeError(f"ffmpeg failed (exit {ff_rc}):\n{tail}")

    outputs = [{"label": primary_quality, "path": str(cfg.output_mp4), "size_mb": round(cfg.output_mp4.stat().st_size / (1024 * 1024), 2)}]

    # Optional second 1080p share encode when quality_mode == "both"
    if cfg.quality_mode == "both":
        share_path = cfg.output_mp4.with_name(f"{cfg.output_mp4.stem}_1080p_share.mp4")
        log(f"Encoding 1080p share version -> {share_path}")
        share_cmd = [
            ffmpeg, "-y", "-i", str(cfg.output_mp4),
            "-vf", "scale=1920:1080:flags=lanczos",
            "-c:v", "libx264", "-preset", "medium", "-crf", "21",
            "-maxrate", "12M", "-bufsize", "24M",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart",
            str(share_path),
        ]
        subprocess.run(share_cmd, check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        outputs.append({"label": "share", "path": str(share_path), "size_mb": round(share_path.stat().st_size / (1024 * 1024), 2)})

    # Optional decode verification
    if cfg.verify_decode:
        log("Verifying MP4 decode integrity...")
        for item in outputs:
            ok, fr = verify_mp4_decode(ffmpeg, Path(item["path"]))
            item["decode_ok"] = ok
            item["frames"] = fr
            log(f"  {Path(item['path']).name}: {item['size_mb']} MB | frames={fr}/{num_frames} | decode_ok={ok}")
            if not ok or (fr != -1 and fr != num_frames):
                raise RuntimeError(f"Decode verification failed for {item['path']} (ok={ok}, frames={fr}/{num_frames})")

    total_sec = round(time.perf_counter() - t0, 2)
    log(f"ALL DONE in {total_sec:.1f}s ({total_sec / max(done_count, 1):.3f} s/frame, cuts guarded={total_cuts})")
    return {
        "cancelled": False,
        "processed": done_count,
        "elapsed_sec": total_sec,
        "scene_cuts_guarded": total_cuts,
        "outputs": outputs,
        "png_dir": str(png_dir) if png_dir else None,
    }


if __name__ == "__main__":
    import argparse
    import json

    ap = argparse.ArgumentParser(description="FlowSmear Studio CLI — high-FPS sequence -> optical-flow smeared MP4")
    ap.add_argument("--src", required=True, help="Input PNG/image sequence folder")
    ap.add_argument("--out", required=True, help="Output MP4 file path")
    ap.add_argument("--sub", type=int, default=4, help="Subframes per output frame (4=120fps, 3=90fps, 8=240fps)")
    ap.add_argument("--k", type=int, default=32, help="Virtual warp steps per subframe")
    ap.add_argument("--out-fps", type=int, default=30)
    ap.add_argument("--flow-clamp", type=float, default=160.0)
    ap.add_argument("--quality", choices=("master", "both", "share"), default="master")
    ap.add_argument("--start", type=int, default=0)
    ap.add_argument("--end", type=int, default=-1)
    ap.add_argument("--keep-pngs", action="store_true")
    ap.add_argument("--no-verify", action="store_true")
    a = ap.parse_args()

    res = run_smear_pipeline(
        SmearJobConfig(
            src_dir=Path(a.src),
            output_mp4=Path(a.out),
            out_fps=a.out_fps,
            sub=a.sub,
            k_steps=a.k,
            flow_clamp=a.flow_clamp,
            quality_mode=a.quality,
            start_out=a.start,
            end_out=a.end,
            keep_pngs=a.keep_pngs,
            verify_decode=not a.no_verify,
        )
    )
    print(json.dumps(res, indent=2))
