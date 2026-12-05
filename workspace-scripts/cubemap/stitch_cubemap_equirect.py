"""Standalone 6-face -> UE5-aligned Equirectangular HDR Cubemap Stitcher.

Supports both true HDR float EXR faces (from MRQ EXR output) and sRGB PNG faces.
Uses the verified UE5 TextureCubeExporterHDR longitude convention (deg=-90, sign=+1)
so the resulting .hdr imports back into UE5 as a world-aligned TextureCube.

Usage (toolbuild Python 3.12 with numpy + opencv-python-headless):
    python stitch_cubemap_equirect.py --in-dir <faces_dir> --out-hdr <out.hdr> [--width 2048] [--preview <preview.png>]
"""
from __future__ import annotations

import argparse
import glob
import json
import math
import os
import sys

# Allow OpenCV to read OpenEXR files
os.environ["OPENCV_IO_ENABLE_OPENEXR"] = "1"

import cv2
import numpy as np

# Exact UE5 left-handed Z-up basis for the 6 orthogonal faces:
#   px: pitch=0,   yaw=0,   roll=0
#   py: pitch=0,   yaw=90,  roll=0
#   nx: pitch=0,   yaw=180, roll=0
#   ny: pitch=0,   yaw=-90, roll=0
#   pz: pitch=90,  yaw=0,   roll=0
#   nz: pitch=-90, yaw=0,   roll=0
DEFAULT_BASIS = {
    "px": {"fwd": [1.0, 0.0, 0.0],  "rgt": [0.0, 1.0, 0.0],  "up": [0.0, 0.0, 1.0]},
    "py": {"fwd": [0.0, 1.0, 0.0],  "rgt": [-1.0, 0.0, 0.0], "up": [0.0, 0.0, 1.0]},
    "nx": {"fwd": [-1.0, 0.0, 0.0], "rgt": [0.0, -1.0, 0.0], "up": [0.0, 0.0, 1.0]},
    "ny": {"fwd": [0.0, -1.0, 0.0], "rgt": [1.0, 0.0, 0.0],  "up": [0.0, 0.0, 1.0]},
    "pz": {"fwd": [0.0, 0.0, 1.0],  "rgt": [0.0, 1.0, 0.0],  "up": [-1.0, 0.0, 0.0]},
    "nz": {"fwd": [0.0, 0.0, -1.0], "rgt": [0.0, 1.0, 0.0],  "up": [1.0, 0.0, 0.0]},
}
FACE_ORDER = ("px", "py", "nx", "ny", "pz", "nz")


def _read_exr_openexr(path: str) -> np.ndarray | None:
    try:
        import OpenEXR  # type: ignore
    except ImportError:
        return None
    with OpenEXR.File(path) as f:
        part = f.parts[0]
        if "RGB" in part.channels:
            arr = part.channels["RGB"].pixels
            return arr.astype(np.float32)
        if "RGBA" in part.channels:
            arr = part.channels["RGBA"].pixels
            return arr[:, :, :3].astype(np.float32)
        if all(c in part.channels for c in ("R", "G", "B")):
            r = part.channels["R"].pixels.astype(np.float32)
            g = part.channels["G"].pixels.astype(np.float32)
            b = part.channels["B"].pixels.astype(np.float32)
            return np.stack([r, g, b], axis=-1)
    return None


def _load_face(path: str) -> tuple[np.ndarray, bool]:
    ext = os.path.splitext(path)[1].lower()
    if ext == ".exr":
        rgb = _read_exr_openexr(path)
        if rgb is None:
            bgr = cv2.imread(path, cv2.IMREAD_ANYDEPTH | cv2.IMREAD_COLOR)
            if bgr is None:
                raise RuntimeError(f"Failed to read EXR face (install `pip install OpenEXR`): {path}")
            rgb = cv2.cvtColor(bgr.astype(np.float32), cv2.COLOR_BGR2RGB)
        rgb = np.nan_to_num(rgb, nan=0.0, posinf=65000.0, neginf=0.0)
        rgb = np.maximum(rgb, 0.0)
        return rgb, True
    if ext == ".hdr":
        bgr = cv2.imread(path, cv2.IMREAD_ANYDEPTH | cv2.IMREAD_COLOR)
        if bgr is None:
            raise RuntimeError(f"Failed to read HDR face: {path}")
        rgb = cv2.cvtColor(bgr.astype(np.float32), cv2.COLOR_BGR2RGB)
        rgb = np.nan_to_num(rgb, nan=0.0, posinf=65000.0, neginf=0.0)
        rgb = np.maximum(rgb, 0.0)
        return rgb, True
    bgr = cv2.imread(path, cv2.IMREAD_COLOR)
    if bgr is None:
        raise RuntimeError(f"Failed to read LDR face: {path}")
    rgb_srgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
    rgb_lin = np.where(
        rgb_srgb <= 0.04045,
        rgb_srgb / 12.92,
        ((rgb_srgb + 0.055) / 1.055) ** 2.4,
    ).astype(np.float32)
    return rgb_lin, False


def _discover_faces(in_dir: str) -> dict[str, str]:
    """Find face_map.json (preferred for multi-frame holds), face_{px..nz}, or MRQ 0000..0005."""
    fmap_path = os.path.join(in_dir, "face_map.json")
    if os.path.isfile(fmap_path):
        with open(fmap_path, "r", encoding="utf-8") as f:
            fmap = json.load(f)
        resolved = {}
        for k in FACE_ORDER:
            fn = fmap.get(k)
            if fn:
                p = os.path.join(in_dir, fn)
                if os.path.isfile(p):
                    resolved[k] = p
        if len(resolved) == 6:
            return resolved

    named = {}
    for k in FACE_ORDER:
        for ext in (".exr", ".hdr", ".png"):
            p = os.path.join(in_dir, f"face_{k}{ext}")
            if os.path.isfile(p):
                named[k] = p
                break
    if len(named) == 6:
        return named

    # Fallback: MRQ frame-numbered sequence (frames 0..5 -> px, py, nx, ny, pz, nz)
    for ext in ("*.exr", "*.hdr", "*.png"):
        files = sorted(glob.glob(os.path.join(in_dir, ext)))
        files = [f for f in files if "preview" not in os.path.basename(f).lower()]
        if len(files) >= 6:
            return {k: files[i] for i, k in enumerate(FACE_ORDER)}

    raise FileNotFoundError(f"Expected 6 cubemap face images in {in_dir}")


def stitch_equirect(
    faces_rgb: dict[str, np.ndarray],
    basis: dict,
    width: int = 2048,
    lon_offset_deg: float = -90.0,
    lon_sign: float = 1.0,
) -> np.ndarray:
    height = width // 2
    res = faces_rgb["px"].shape[0]

    u = (np.arange(width, dtype=np.float32) + 0.5) / width
    v = (np.arange(height, dtype=np.float32) + 0.5) / height
    uu, vv = np.meshgrid(u, v)

    lon = lon_sign * (uu - 0.5) * (2.0 * math.pi) + math.radians(lon_offset_deg)
    lat = (0.5 - vv) * math.pi

    cos_lat = np.cos(lat)
    dx = cos_lat * np.cos(lon)
    dy = cos_lat * np.sin(lon)
    dz = np.sin(lat)

    dots = {
        k: dx * basis[k]["fwd"][0] + dy * basis[k]["fwd"][1] + dz * basis[k]["fwd"][2]
        for k in FACE_ORDER
    }
    dot_stack = np.stack([dots[k] for k in FACE_ORDER], axis=0)
    best_idx = np.argmax(dot_stack, axis=0)

    out_img = np.zeros((height, width, 3), dtype=np.float32)
    chunk = 16384  # stay safely below OpenCV SHRT_MAX (32767)

    for fi, k in enumerate(FACE_ORDER):
        mask = best_idx == fi
        if not np.any(mask):
            continue
        rx, ry, rz = basis[k]["rgt"]
        ux, uy, uz = basis[k]["up"]

        df = dots[k][mask]
        dr = dx[mask] * rx + dy[mask] * ry + dz[mask] * rz
        du = dx[mask] * ux + dy[mask] * uy + dz[mask] * uz

        sx = dr / df
        sy = -du / df
        px = np.clip((sx * 0.5 + 0.5) * (res - 1.0), 0.0, res - 1.0).astype(np.float32)
        py = np.clip((sy * 0.5 + 0.5) * (res - 1.0), 0.0, res - 1.0).astype(np.float32)

        n_pts = px.size
        sampled = np.empty((n_pts, 3), dtype=np.float32)
        face = faces_rgb[k]
        for s0 in range(0, n_pts, chunk):
            s1 = min(n_pts, s0 + chunk)
            sampled[s0:s1] = cv2.remap(
                face,
                px[s0:s1].reshape(-1, 1),
                py[s0:s1].reshape(-1, 1),
                interpolation=cv2.INTER_LINEAR,
                borderMode=cv2.BORDER_REPLICATE,
            ).reshape(-1, 3)
        out_img[mask] = sampled

    return out_img


def aces_tonemap_srgb(hdr_rgb: np.ndarray, ev_shift: float = 0.0) -> np.ndarray:
    x = np.maximum(hdr_rgb * (2.0 ** ev_shift), 0.0)
    mapped = np.clip((x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14), 0.0, 1.0)
    return np.clip((mapped ** (1.0 / 2.2)) * 255.0, 0.0, 255.0).astype(np.uint8)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Stitch 6 UE5 cubemap faces into a UE-aligned equirectangular .hdr.")
    ap.add_argument("--in-dir", required=True, help="Directory with 6 faces (face_{px..nz} or MRQ 0000..0005)")
    ap.add_argument("--out-hdr", required=True, help="Output .hdr path")
    ap.add_argument("--width", type=int, default=2048, help="Output equirectangular width (height = width/2)")
    ap.add_argument("--preview", default="", help="Optional tone-mapped PNG preview path")
    ap.add_argument("--preview-ev", type=float, default=0.0, help="Preview EV shift for ACES tone-mapping")
    ap.add_argument("--lon-offset", type=float, default=-90.0, help="UE5 cubemap longitude offset (default -90)")
    ap.add_argument("--lon-sign", type=float, default=1.0, help="UE5 cubemap longitude sign (default +1)")
    args = ap.parse_args(argv)

    basis_path = os.path.join(args.in_dir, "basis.json")
    if os.path.isfile(basis_path):
        with open(basis_path, "r", encoding="utf-8") as f:
            basis = json.load(f)
    else:
        basis = DEFAULT_BASIS

    face_paths = _discover_faces(args.in_dir)
    faces_rgb = {}
    is_hdr_src = False
    for k, p in face_paths.items():
        faces_rgb[k], hdr_flag = _load_face(p)
        is_hdr_src = is_hdr_src or hdr_flag

    eq_hdr = stitch_equirect(
        faces_rgb, basis, width=args.width, lon_offset_deg=args.lon_offset, lon_sign=args.lon_sign
    )

    os.makedirs(os.path.dirname(os.path.abspath(args.out_hdr)), exist_ok=True)
    cv2.imwrite(args.out_hdr, cv2.cvtColor(eq_hdr.astype(np.float32), cv2.COLOR_RGB2BGR))

    preview_path = args.preview
    if preview_path:
        os.makedirs(os.path.dirname(os.path.abspath(preview_path)), exist_ok=True)
        if is_hdr_src:
            srgb = aces_tonemap_srgb(eq_hdr, ev_shift=args.preview_ev)
        else:
            srgb = np.clip((np.clip(eq_hdr, 0.0, 1.0) ** (1.0 / 2.2)) * 255.0, 0.0, 255.0).astype(np.uint8)
        cv2.imwrite(preview_path, cv2.cvtColor(srgb, cv2.COLOR_RGB2BGR))

    print(
        json.dumps(
            {
                "ok": True,
                "source_hdr": is_hdr_src,
                "faces": face_paths,
                "out_hdr": args.out_hdr,
                "bytes": os.path.getsize(args.out_hdr),
                "min": round(float(eq_hdr.min()), 5),
                "mean": round(float(eq_hdr.mean()), 5),
                "max": round(float(eq_hdr.max()), 4),
                "preview": preview_path or None,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
