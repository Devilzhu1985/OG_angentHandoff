"""Height from tangent-space normals (Frankot-Chellappa FFT integration) + calibration against authored H maps.
  slopes p = -nx/nz, q = -ny/nz (q sign = normal-map green convention, picked by calibration)
  Z = F^-1[ (-i wx P - i wy Q) / (wx^2 + wy^2) ] on a mirror-padded field (no wrap seams), then optional
  high-pass (subtract gaussian blur, sigma = HP * size) to remove integration drift, then robust 0..1 normalise.
usage: python heightgen.py calib   -> prints correlation table, writes calib/_cmp.jpg"""
import glob
import os
import sys

import numpy as np
from PIL import Image
from scipy import ndimage

from mdcommon import WORK as HERE, SCRIPTS, LIBS, job, pick_fit  # noqa: E402  (HERE = job work dir)
Image.MAX_IMAGE_PIXELS = None


def load_gray(path):
    im = Image.open(path)
    a = np.asarray(im)
    if a.dtype == np.uint16 or im.mode.startswith("I"):
        a = a.astype(np.float32) / 65535.0
    else:
        a = np.asarray(im.convert("L"), np.float32) / 255.0
    return a


def load_normal(path_or_arr):
    a = np.asarray(Image.open(path_or_arr).convert("RGB"), np.float32) / 255.0 \
        if isinstance(path_or_arr, str) else path_or_arr
    n = a[..., :3] * 2 - 1
    nz = np.clip(n[..., 2], 0.15, 1.0)          # BC5 drops B: clamp grazing values
    return n[..., 0], n[..., 1], nz


def integrate(nx, ny, nz, green=+1.0, hp=0.0, strength=1.0):
    p = -nx / nz * strength
    q = -ny / nz * strength * green
    h, w = p.shape
    # mirror to 2h x 2w: p is odd in x, q is odd in y under the mirror -> periodic, seam-free
    P = np.block([[p, -p[:, ::-1]], [p[::-1, :], -p[::-1, ::-1]]])
    Q = np.block([[q, q[:, ::-1]], [-q[::-1, :], -q[::-1, ::-1]]])
    H, W = P.shape
    wx = np.fft.fftfreq(W) * 2 * np.pi
    wy = np.fft.fftfreq(H) * 2 * np.pi
    WX, WY = np.meshgrid(wx, wy)
    d = WX ** 2 + WY ** 2
    d[0, 0] = 1.0
    Z = (-1j * WX * np.fft.fft2(P) - 1j * WY * np.fft.fft2(Q)) / d
    Z[0, 0] = 0
    z = np.real(np.fft.ifft2(Z))[:h, :w]
    if hp > 0:
        z = z - ndimage.gaussian_filter(z, hp * max(h, w), mode="reflect")
    return z


def normalise(z, mask=None, lo=1.0, hi=99.0):
    v = z[mask] if mask is not None and mask.any() else z
    a, b = np.percentile(v, lo), np.percentile(v, hi)
    return np.clip((z - a) / max(b - a, 1e-6), 0, 1)


def corr(a, b):
    a, b = a - a.mean(), b - b.mean()
    return float((a * b).sum() / np.sqrt((a * a).sum() * (b * b).sum() + 1e-12))


def calib():
    pairs = []
    for hpth in sorted(glob.glob(os.path.join(HERE, "calib", "*_H.png"))):
        npth = hpth[:-6] + "_N.png"
        H = load_gray(hpth)
        if H.std() < 1e-4:
            print("skip flat", os.path.basename(hpth))
            continue
        N = np.asarray(Image.open(npth).convert("RGB"), np.float32) / 255.0
        s = 512 / max(H.shape)
        size = (max(8, int(H.shape[1] * s)), max(8, int(H.shape[0] * s)))
        H = np.asarray(Image.fromarray(H).resize(size, Image.Resampling.BOX), np.float32)
        N = np.asarray(Image.fromarray((N * 255).astype(np.uint8)).resize(size, Image.Resampling.BOX), np.float32) / 255
        pairs.append((os.path.basename(hpth)[:-6], H, load_normal(N)))
    res = {}
    for green in (+1.0, -1.0):
        for hp in (0.0, 0.25, 0.1, 0.05):
            cs = [corr(integrate(*n, green=green, hp=hp), h) for _, h, n in pairs]
            res[(green, hp)] = cs
    names = [p[0].replace("T_", "")[:24] for p in pairs]
    print("%-14s" % "green,hp" + "".join("%26s" % n for n in names) + "   mean")
    for k, cs in res.items():
        print("%-14s" % ("%+.0f,%.2f" % k) + "".join("%26.3f" % c for c in cs) + "   %.3f" % np.mean(cs))
    best = max(res, key=lambda k: np.mean(res[k]))
    print("BEST", best, round(float(np.mean(res[best])), 3))
    # comparison sheet: authored | generated
    tiles = []
    for (n, h, nn) in pairs:
        g = normalise(integrate(*nn, green=best[0], hp=best[1]))
        hh = normalise(h)
        t = np.hstack([hh, np.ones((h.shape[0], 6)), g])
        tiles.append(Image.fromarray((t * 255).astype(np.uint8)).resize((768, int(768 * t.shape[0] / t.shape[1]))))
    S = Image.new("L", (768, sum(t.height + 8 for t in tiles)), 128)
    y = 0
    for t in tiles:
        S.paste(t, (0, y))
        y += t.height + 8
    S.save(os.path.join(HERE, "calib", "_cmp.jpg"), quality=88)
    return best


if __name__ == "__main__":
    if sys.argv[1:] == ["calib"]:
        calib()
