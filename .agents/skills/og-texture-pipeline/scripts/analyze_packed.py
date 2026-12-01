"""Measure a packed map (MRO/SRO) against the studio bands, optionally against
an earlier version of the same map.

    python analyze_packed.py T_x_SRO.png
    python analyze_packed.py T_x_SRO.png --ref old_T_x_SRO.png

Bands (PS levels, red channel): spec 115-140, guard 141-179, metal 180-255,
below 115 = not packed yet. With --ref it also reports whether G/B are
identical and whether R is ref + k (clamped) for some constant k - the
signature of a blanket "add k to red" edit.
"""
import argparse
import sys

import numpy as np
from PIL import Image

BANDS = (("unpacked <115", 0, 114), ("spec 115-140", 115, 140),
         ("guard 141-179", 141, 179), ("metal 180-255", 180, 255))


def load(path):
    return np.asarray(Image.open(path).convert("RGB")).astype(np.int32)


def bands(r):
    return {n: round(float(((r >= lo) & (r <= hi)).mean() * 100), 2) for n, lo, hi in BANDS}


def shift_signature(ref, cur):
    """(k, exact) if cur.R == clamp(ref.R + k) everywhere, else (k_guess, False)."""
    m = cur[..., 0] < 255
    if not m.any():
        k = int(255 - ref[..., 0].max())
    else:
        k = int(np.median(cur[..., 0][m] - ref[..., 0][m]))
    exact = bool((np.clip(ref[..., 0] + k, 0, 255) == cur[..., 0]).all())
    return k, exact


def compare(ref, cur):
    if ref.shape != cur.shape:
        return {"same_size": False}
    k, exact = shift_signature(ref, cur)
    return {"same_size": True,
            "G_identical": bool((ref[..., 1] == cur[..., 1]).all()),
            "B_identical": bool((ref[..., 2] == cur[..., 2]).all()),
            "R_identical": bool((ref[..., 0] == cur[..., 0]).all()),
            "R_shift_k": k, "R_shift_exact": exact}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("image")
    ap.add_argument("--ref")
    a = ap.parse_args()
    cur = load(a.image)
    print("%s %dx%d" % (a.image, cur.shape[1], cur.shape[0]))
    print("  R bands %:", bands(cur[..., 0]))
    for i, ch in enumerate("GB"):
        v = cur[..., i + 1]
        print("  %s min %d max %d mean %.1f" % (ch, v.min(), v.max(), v.mean()))
    if a.ref:
        ref = load(a.ref)
        print("ref %s R bands %%: %s" % (a.ref, bands(ref[..., 0])))
        print("  vs ref:", compare(ref, cur))
    return 0


if __name__ == "__main__":
    sys.exit(main())
