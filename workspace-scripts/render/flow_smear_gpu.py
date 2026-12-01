#!/usr/bin/env python3
"""GPU-accelerated bidirectional optical-flow motion blur smear for high-FPS UE5 PNG sequences.

Implements the OG2 Garage 120fps -> 30fps optical-flow smear pipeline (§5.5) with
upgraded bidirectional subframe warping:
- Half-resolution CPU DIS dense optical flow (both forward s_j->s_{j+1} and backward s_{j+1}->s_j)
- Scene-cut guard: disables flow across hard camera cuts (prevents ghosting)
- Flow magnitude clamping (--flow-clamp, default 160 px/subframe to preserve whip-pans)
- GPU torch.nn.functional.grid_sample bidirectional blending across K virtual steps per subframe:
    I(t) = (1 - t) * warp(s_j, +t * flow_bwd) + t * warp(s_{j+1}, +(1 - t) * flow_fwd)
  Eliminates subframe boundary stepping and high-contrast edge halos (128 samples @ SUB=4, K=32)
- Multi-threaded CPU I/O + DIS flow prefetch pipelined with RTX 4090 GPU warping
- Full --resume support (skips already-written valid output PNGs)
"""

import argparse
import concurrent.futures
import json
import os
import queue
import re
import threading
import time
from pathlib import Path

import cv2
import numpy as np
import torch
import torch.nn.functional as F


def discover_frames(src_dir: Path, prefix: str | None = None) -> tuple[str, list[tuple[int, Path]]]:
    groups: dict[str, list[tuple[int, Path]]] = {}
    for p in src_dir.iterdir():
        if not p.is_file() or p.suffix.lower() != ".png":
            continue
        m = re.match(r"^(.+?)\.(\d+)\.png$", p.name)
        if not m:
            continue
        pfx, num = m.group(1), int(m.group(2))
        if prefix and pfx != prefix:
            continue
        groups.setdefault(pfx, []).append((num, p))

    if not groups:
        raise FileNotFoundError(f"No matching <prefix>.<NNNN>.png files found in {src_dir}")

    best_pfx, items = max(groups.items(), key=lambda kv: len(kv[1]))
    items.sort(key=lambda kv: kv[0])
    return best_pfx, items


def make_dis(preset: str = "medium") -> cv2.DISOpticalFlow:
    presets = {
        "ultrafast": cv2.DISOPTICAL_FLOW_PRESET_ULTRAFAST,
        "fast": cv2.DISOPTICAL_FLOW_PRESET_FAST,
        "medium": cv2.DISOPTICAL_FLOW_PRESET_MEDIUM,
    }
    return cv2.DISOpticalFlow_create(presets[preset])


def compute_bidir_flow_half(
    img_a: np.ndarray,
    img_b: np.ndarray,
    dis: cv2.DISOpticalFlow,
    cut_threshold: float,
) -> tuple[np.ndarray, np.ndarray, bool]:
    """Compute half-res forward (a->b) and backward (b->a) optical flows in full-res pixels."""
    h, w = img_a.shape[:2]
    hh, hw = h // 2, w // 2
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
    """Load subframes (+ lookahead frame) and compute bidirectional half-res DIS flows."""
    dis = make_dis(preset)
    imgs = []
    for p in sub_paths:
        im = cv2.imread(str(p), cv2.IMREAD_COLOR)
        if im is None:
            raise RuntimeError(f"Failed to read PNG: {p}")
        imgs.append(im)

    if next_path is not None:
        nxt = cv2.imread(str(next_path), cv2.IMREAD_COLOR)
        if nxt is None:
            nxt = imgs[-1]
    else:
        nxt = imgs[-1]
    imgs.append(nxt)

    pairs = []
    cuts = 0
    sub = len(sub_paths)
    for j in range(sub):
        fl_fwd, fl_bwd, is_cut = compute_bidir_flow_half(imgs[j], imgs[j + 1], dis, cut_threshold)
        if is_cut:
            cuts += 1
        pairs.append((fl_fwd, fl_bwd, is_cut))

    return out_idx, imgs, pairs, cuts


class GpuBidirSmearEngine:
    """Runs K-step bidirectional optical-flow warping on CUDA GPU using F.grid_sample."""

    def __init__(self, height: int, width: int, k_steps: int, flow_clamp: float, device: str = "cuda"):
        self.height = height
        self.width = width
        self.k_steps = k_steps
        self.flow_clamp = flow_clamp
        self.device = torch.device(device)

        ys = torch.linspace(-1.0, 1.0, height, device=self.device, dtype=torch.float32)
        xs = torch.linspace(-1.0, 1.0, width, device=self.device, dtype=torch.float32)
        grid_y, grid_x = torch.meshgrid(ys, xs, indexing="ij")
        self.base_grid = torch.stack((grid_x, grid_y), dim=-1).unsqueeze(0).contiguous()

        self.scale_x = 2.0 / max(width - 1, 1)
        self.scale_y = 2.0 / max(height - 1, 1)
        self.alphas = [(k + 0.5) / k_steps for k in range(k_steps)]

    def _upload_flow_norm(self, fl_half: np.ndarray) -> torch.Tensor:
        fl_t = torch.from_numpy(fl_half).to(self.device, non_blocking=True).permute(2, 0, 1).unsqueeze(0)
        fl_full = F.interpolate(fl_t, size=(self.height, self.width), mode="bilinear", align_corners=True)
        if self.flow_clamp > 0.0:
            mag = torch.linalg.norm(fl_full, dim=1, keepdim=True).clamp(min=1e-6)
            fl_full = fl_full * torch.clamp(self.flow_clamp / mag, max=1.0)
        dx = fl_full[:, 0] * self.scale_x
        dy = fl_full[:, 1] * self.scale_y
        return torch.stack((dx, dy), dim=-1)  # [1, H, W, 2]

    @torch.inference_mode()
    def smear_frame(
        self,
        imgs: list[np.ndarray],
        pairs: list[tuple[np.ndarray, np.ndarray, bool]],
        batch_k: int = 8,
    ) -> np.ndarray:
        sub = len(pairs)
        accum = torch.zeros((1, 3, self.height, self.width), device=self.device, dtype=torch.float32)
        total_samples = sub * self.k_steps

        # Pre-upload the (sub + 1) frames to GPU once
        gpu_imgs = [
            torch.from_numpy(im).to(self.device, non_blocking=True).permute(2, 0, 1).unsqueeze(0).to(torch.float32)
            for im in imgs
        ]

        for j in range(sub):
            fl_fwd_np, fl_bwd_np, is_cut = pairs[j]
            im0 = gpu_imgs[j]
            im1 = gpu_imgs[j + 1]

            if is_cut:
                # Hard camera cut: hold im0 without smearing across the cut
                accum += im0 * float(self.k_steps)
                continue

            fl_fwd = self._upload_flow_norm(fl_fwd_np)
            fl_bwd = self._upload_flow_norm(fl_bwd_np)

            for start in range(0, self.k_steps, batch_k):
                chunk_t = self.alphas[start : start + batch_k]
                b = len(chunk_t)
                t_grid = torch.tensor(chunk_t, device=self.device, dtype=torch.float32).view(b, 1, 1, 1)
                t_w = t_grid  # [b, 1, 1, 1] broadcastable to [b, 3, H, W]

                # Warp im0 forward by t using backward flow (output-indexed -> minimal halo)
                w0 = F.grid_sample(
                    im0.expand(b, -1, -1, -1),
                    self.base_grid + t_grid * fl_bwd,
                    mode="bilinear",
                    padding_mode="border",
                    align_corners=True,
                )
                # Warp im1 backward by (1 - t) using forward flow
                w1 = F.grid_sample(
                    im1.expand(b, -1, -1, -1),
                    self.base_grid + (1.0 - t_grid) * fl_fwd,
                    mode="bilinear",
                    padding_mode="border",
                    align_corners=True,
                )
                blended = (1.0 - t_w) * w0 + t_w * w1
                accum += blended.sum(dim=0, keepdim=True)

        out = (accum / float(total_samples)).squeeze(0).permute(1, 2, 0)
        return out.round().clamp(0.0, 255.0).to(torch.uint8).cpu().numpy()


def main() -> None:
    parser = argparse.ArgumentParser(description="Bidirectional GPU optical-flow smear for high-FPS UE5 PNG sequences")
    parser.add_argument("--src", required=True, help="Source high-FPS PNG folder")
    parser.add_argument("--dst", required=True, help="Output 30fps smeared PNG folder")
    parser.add_argument("--prefix", default=None, help="Source filename prefix (auto-detected if omitted)")
    parser.add_argument("--out-prefix", default="Garage_flowsmear", help="Output filename prefix")
    parser.add_argument("--sub", type=int, default=4, help="Subframes per output frame (4 for 120fps->30fps)")
    parser.add_argument("--k", type=int, default=32, help="Virtual warp steps per subframe (default 32 => 128 samples)")
    parser.add_argument("--flow-clamp", type=float, default=160.0, help="Max flow magnitude in pixels/subframe (0 disables)")
    parser.add_argument("--cut-threshold", type=float, default=35.0, help="Mean grayscale delta threshold for hard scene-cut guard")
    parser.add_argument("--preset", choices=("ultrafast", "fast", "medium"), default="medium", help="OpenCV DIS optical flow preset")
    parser.add_argument("--batch-k", type=int, default=8, help="GPU grid_sample micro-batch size")
    parser.add_argument("--workers", type=int, default=8, help="CPU worker threads for PNG read + DIS flow")
    parser.add_argument("--write-workers", type=int, default=4, help="CPU worker threads for PNG write")
    parser.add_argument("--png-compression", type=int, default=1, help="OpenCV PNG compression level 0..9 (1 is fast & lossless)")
    parser.add_argument("--start", type=int, default=0, help="First 30fps output frame index (inclusive)")
    parser.add_argument("--end", type=int, default=-1, help="Last 30fps output frame index (exclusive; -1 = all complete frames)")
    parser.add_argument("--resume", action="store_true", help="Skip output PNGs that already exist (>1KB)")
    parser.add_argument("--dry-run", action="store_true", help="Inspect inputs and exit without processing")
    parser.add_argument("--summary-json", default=None, help="Optional path to write run stats JSON")
    args = parser.parse_args()

    src_dir = Path(args.src)
    dst_dir = Path(args.dst)

    pfx, frames = discover_frames(src_dir, args.prefix)
    total_src = len(frames)
    total_out_avail = total_src // args.sub

    start_out = max(0, args.start)
    end_out = total_out_avail if args.end < 0 else min(args.end, total_out_avail)
    num_target = max(0, end_out - start_out)

    sample = cv2.imread(str(frames[0][1]), cv2.IMREAD_COLOR)
    if sample is None:
        raise RuntimeError(f"Cannot read sample frame {frames[0][1]}")
    height, width = sample.shape[:2]

    cuda_ok = torch.cuda.is_available()
    gpu_name = torch.cuda.get_device_name(0) if cuda_ok else "CPU"
    print(f"Source:  {src_dir} (prefix={pfx!r}, {total_src} PNGs, {width}x{height})")
    print(f"Output:  {dst_dir} (prefix={args.out_prefix!r})")
    print(f"Config:  BIDIR SUB={args.sub}, K={args.k} ({args.sub * args.k} samples/frame), flow_clamp={args.flow_clamp}, preset={args.preset}")
    print(f"Range:   output frames [{start_out}, {end_out}) => {num_target} frames @ 30fps (avail={total_out_avail})")
    print(f"Device:  {'cuda:0 (' + gpu_name + ')' if cuda_ok else 'CPU (WARNING: CUDA unavailable!)'}")

    if args.dry_run:
        return

    if not cuda_ok:
        raise RuntimeError("CUDA is not available in this Python environment. Aborting GPU smear.")

    dst_dir.mkdir(parents=True, exist_ok=True)
    cv2.setNumThreads(1)

    engine = GpuBidirSmearEngine(height, width, args.k, args.flow_clamp, device="cuda")

    todo = []
    skipped = 0
    for out_idx in range(start_out, end_out):
        out_path = dst_dir / f"{args.out_prefix}.{out_idx:04d}.png"
        if args.resume and out_path.is_file() and out_path.stat().st_size > 1024:
            skipped += 1
            continue
        base_i = out_idx * args.sub
        sub_paths = [frames[base_i + j][1] for j in range(args.sub)]
        next_path = frames[base_i + args.sub][1] if (base_i + args.sub) < total_src else None
        todo.append((out_idx, out_path, sub_paths, next_path))

    print(f"To process: {len(todo)} frames (skipped existing: {skipped})", flush=True)
    if not todo:
        print("Nothing to do.")
        return

    t0 = time.perf_counter()
    done_count = 0
    total_cuts = 0
    png_params = [cv2.IMWRITE_PNG_COMPRESSION, args.png_compression]

    prefetch_q: queue.Queue = queue.Queue(maxsize=max(4, args.workers * 2))
    write_exec = concurrent.futures.ThreadPoolExecutor(max_workers=args.write_workers)
    write_futures: list[concurrent.futures.Future] = []

    def _write_png(path: Path, arr: np.ndarray) -> None:
        tmp = path.with_suffix(".tmp.png")
        ok = cv2.imwrite(str(tmp), arr, png_params)
        if not ok:
            raise RuntimeError(f"cv2.imwrite failed for {tmp}")
        os.replace(tmp, path)

    def producer() -> None:
        try:
            with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
                pending: list[tuple[Path, concurrent.futures.Future]] = []
                max_in_flight = max(args.workers * 2, 10)
                for out_idx, out_path, sub_paths, next_path in todo:
                    fut = pool.submit(
                        prepare_job_cpu,
                        out_idx,
                        sub_paths,
                        next_path,
                        args.preset,
                        args.cut_threshold,
                    )
                    pending.append((out_path, fut))
                    if len(pending) >= max_in_flight:
                        p_out, f_head = pending.pop(0)
                        prefetch_q.put((p_out, f_head.result()))
                for p_out, f_head in pending:
                    prefetch_q.put((p_out, f_head.result()))
        except Exception as exc:
            prefetch_q.put(exc)
        finally:
            prefetch_q.put(None)

    prod_thread = threading.Thread(target=producer, daemon=True)
    prod_thread.start()

    while True:
        item = prefetch_q.get()
        if item is None:
            break
        if isinstance(item, Exception):
            raise item
        out_path, (out_idx, imgs, pairs, cuts) = item
        total_cuts += cuts

        smeared = engine.smear_frame(imgs, pairs, batch_k=args.batch_k)
        while len(write_futures) >= args.write_workers * 3:
            write_futures.pop(0).result()
        write_futures.append(write_exec.submit(_write_png, out_path, smeared))

        done_count += 1
        if done_count == 1 or done_count % 50 == 0 or done_count == len(todo):
            elapsed = time.perf_counter() - t0
            spf = elapsed / done_count
            eta_s = spf * (len(todo) - done_count)
            print(
                f"[{done_count:4d}/{len(todo):4d}] frame={out_idx:04d} "
                f"elapsed={elapsed:6.1f}s ({spf:.3f} s/frame) ETA={eta_s/60.0:5.2f} min cuts={total_cuts}",
                flush=True,
            )

    for wf in write_futures:
        wf.result()
    write_exec.shutdown(wait=True)
    prod_thread.join()

    total_elapsed = time.perf_counter() - t0
    avg_spf = total_elapsed / max(done_count, 1)
    print(f"DONE: {done_count} frames in {total_elapsed:.1f}s ({avg_spf:.3f} s/frame, scene cuts guarded={total_cuts})")

    if args.summary_json:
        summary = {
            "mode": "bidirectional",
            "src": str(src_dir),
            "dst": str(dst_dir),
            "prefix": pfx,
            "out_prefix": args.out_prefix,
            "resolution": [width, height],
            "sub": args.sub,
            "k": args.k,
            "flow_clamp": args.flow_clamp,
            "preset": args.preset,
            "range": [start_out, end_out],
            "processed": done_count,
            "skipped": skipped,
            "scene_cuts_guarded": total_cuts,
            "elapsed_sec": round(total_elapsed, 2),
            "sec_per_frame": round(avg_spf, 4),
            "gpu": gpu_name,
        }
        Path(args.summary_json).write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
