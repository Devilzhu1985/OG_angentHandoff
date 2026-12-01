"""Offline: classify decal MIs as hard-edged (mesh-decal candidate) vs soft (stay deferred decal).
Reads survey.json, mi_static.json, users.json, tex_png/*.png. Writes edges.json.
Opacity source per CNR MI: 'Use OpacityMap' on -> Opacity Map (channel unknown via Python: grayscale -> R,
else the channel that looks most like a mask), else BaseColor alpha. Metrics on a 512 px copy:
  cov   = fraction with a > 0.5 (visible area)
  semi  = fraction of the visible footprint (a > 0.05) that is partially transparent (0.05..0.95)
  edge  = semi-transparent pixels per pixel of 1 px silhouette boundary (hard ~1-3, feathered >> 5)
"""
import json
import os

import numpy as np
from PIL import Image
from scipy import ndimage

from mdcommon import WORK as HERE, SCRIPTS, LIBS, job, pick_fit  # noqa: E402  (HERE = job work dir)
J = lambda n: json.load(open(os.path.join(HERE, n), encoding="utf-8"))
SOFT_SWITCHES = ("Use SphereEdgeFade", "Use AngleFade", "Use HeightBlending", "Use OpacityNoise", "UsePuddleRipple",
                 "SplineEdgeFade")


def png(path):
    return os.path.join(HERE, "tex_png", path.split("/")[-1].split(".")[0] + ".png")


def uv_crop(im, uv):
    """UV' = UV * tile + offset ('UV - Adjust'): the decal shows texture region [off, off + tile] (wrapping)."""
    if not uv:
        return im
    tu, tv, ou, ov = uv[:4]
    if abs(tu - 1) < 1e-3 and abs(tv - 1) < 1e-3 and abs(ou) < 1e-3 and abs(ov) < 1e-3:
        return im
    W, H = im.size
    big = Image.new(im.mode, (W * 3, H * 3))
    for i in range(3):
        for j in range(3):
            big.paste(im, (i * W, j * H))
    x0, y0 = (ou % 1.0 + 1) * W, (ov % 1.0 + 1) * H
    return big.crop((int(x0), int(y0), int(x0 + abs(tu) * W), int(y0 + abs(tv) * H)))


def load(path, size=512, uv=None):
    im = Image.open(png(path))
    has_a = im.mode in ("RGBA", "LA") or "transparency" in im.info
    im = uv_crop(im.convert("RGBA"), uv).resize((size, size), Image.Resampling.BILINEAR)
    return np.asarray(im, np.float32) / 255.0, has_a


def metrics(a):
    vis = a > 0.05
    if vis.mean() < 1e-4:
        return None
    semi = (a > 0.05) & (a < 0.95)
    m = a > 0.5
    boundary = m ^ ndimage.binary_erosion(m)
    return {"cov": round(float(m.mean()), 3),
            "semi": round(float(semi.sum() / max(vis.sum(), 1)), 3),
            "edge": round(float(semi.sum() / max(boundary.sum(), 1)), 2),
            "mean_vis": round(float(a[vis].mean()), 3)}


def mask_score(ch):
    """how mask-like a channel is: bimodal near 0/1 with some coverage."""
    if ch.std() < 0.02:
        return -1
    return float(((ch < 0.1) | (ch > 0.9)).mean()) + min(float((ch > 0.5).mean()), 0.5)


def main():
    sv, st, us = J("survey.json"), J("mi_static.json"), J("users.json")
    out = {}
    for mi, v in sorted(sv["mis"].items()):
        n = mi.split("/")[-1]
        sw = st["mis"].get(mi, {}).get("switch", {})
        users = us.get(mi, {})
        placed = sum(users.get("actors_by_map", {}).values()) + len(users.get("maps", []))
        r = {"root": v["root"].split("/")[-1], "placed": placed, "bps": [b.split("/")[-1] for b in users.get("bps", [])],
             "tex": v["tex"], "scal": v["scal"], "soft_features": [s for s in SOFT_SWITCHES if sw.get(s)], "notes": []}
        t = v["tex"]
        base = t.get("BaseColor Map") or t.get("BaseColor")
        r["base"] = base
        uv = v["vec"].get("UV") if sw.get("UV - Adjust") else None
        r["uv"] = uv
        if uv:
            r["notes"].append("uses a UV sub-region of the texture (tile %.2fx%.2f)" % (uv[0], uv[1]))
        if sw.get("Opacity Map - UseSeparate UV"):
            r["notes"].append("opacity map has its own UV - preview approximate")
        if r["root"] != "M_DBufferDecal_CNR":
            r["source"] = "n/a"
            r["verdict"] = "card" if r["root"] == "M_Decal_CNR" else "other"
            out[n] = r
            continue
        if sw.get("Use OpacityMap") and t.get("Opacity Map"):
            img, has_a = load(t["Opacity Map"], uv=uv)
            chans = {"R": img[..., 0], "G": img[..., 1], "B": img[..., 2]}
            if has_a:
                chans["A"] = img[..., 3]
            gray = np.abs(img[..., 0] - img[..., 1]).mean() < 0.01 and np.abs(img[..., 0] - img[..., 2]).mean() < 0.01
            if gray:
                ch = "R"
            else:
                ch = max(chans, key=lambda k: mask_score(chans[k]))
                r["notes"].append("opacity channel guessed (%s); not readable via Python" % ch)
            a = chans[ch]
            if sw.get("OpacityMap Invert"):
                a = 1 - a
            r["source"] = "Opacity Map %s [%s]" % (t["Opacity Map"].split("/")[-1], ch)
            r["mask_tex"], r["mask_ch"] = t["Opacity Map"], ch
        elif base:
            img, has_a = load(base, uv=uv)
            if not has_a:
                r["source"] = "BaseColor has no alpha -> fully opaque rectangle"
                r["verdict"] = "no-mask"
                out[n] = r
                continue
            a = img[..., 3]
            r["source"] = "BaseColor alpha %s" % base.split("/")[-1]
            r["mask_tex"], r["mask_ch"] = base, "A"
        else:
            r["source"] = "no texture"
            r["verdict"] = "no-mask"
            out[n] = r
            continue
        cut = v["scal"].get("BaseColor-AlphaCutoff", 0.0) if "BaseColor alpha" in r["source"] else 0.0
        a = np.clip(a - cut, 0, 1)
        mul = v["scal"].get("Opacity", 1.0) * v["scal"].get("OpacityIntensity", 1.0)
        a = np.clip(a * mul, 0, 1)
        mt = metrics(a)
        r["metrics"] = mt
        if mt is None:
            r["verdict"] = "empty"
        elif r["soft_features"]:
            r["notes"].append("uses " + ", ".join(r["soft_features"]) + " (lost on a mesh decal)")
            only_blend = set(r["soft_features"]) <= {"Use HeightBlending", "Use OpacityNoise"}
            r["verdict"] = "borderline" if (only_blend and mt["semi"] <= 0.12 and mt["edge"] <= 5) else "soft"
        elif mt["semi"] <= 0.12 and mt["edge"] <= 4 and mul >= 0.9:
            r["verdict"] = "hard"
        elif mt["semi"] <= 0.25 and mt["edge"] <= 8 and mul >= 0.75:
            r["verdict"] = "borderline"
        else:
            r["verdict"] = "soft"
        if mul < 0.9:
            r["notes"].append("overall opacity x%.2f (semi-transparent decal)" % mul)
        out[n] = r
    json.dump(out, open(os.path.join(HERE, "edges.json"), "w", encoding="utf-8"), indent=1)
    from collections import Counter
    print(Counter(x["verdict"] for x in out.values()))


if __name__ == "__main__":
    main()
