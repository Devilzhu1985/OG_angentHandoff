"""Prototype: shape-fitted mesh-decal geometry that REUSES the decal's existing textures (no new atlas).

Method (own implementation; idea = contour -> simplify -> earcut, as in DECAL SAGE, plus coverage safety):
  1. opacity a (same source/channel/UV sub-region as classify_edges) -> mask = a > CLIP (0.5, masked material)
  2. drop islands < MIN_ISLAND px, close tiny gaps, then DILATE by (pad + eps) px so the simplified outline
     stays OUTSIDE the visible pixels (approxPolyDP may cut corners by up to eps; DECAL SAGE dilates only 2 px)
  3. contours (outer + holes >= HOLE_MIN px), approxPolyDP(eps), earcut; eps grows until tris <= budget
  4. UVs = position inside the texture region the decal already shows (UV-Adjust tile/offset respected),
     so the card uses the ORIGINAL textures through an MI on M_Masked_Simple_POM
  5. report: tris, area of the card vs full quad (overdraw saved), visible texels outside the mesh (must be 0)
Writes fit/<MI>.json (verts in 0..1 region space + faces) and fit/<MI>.png (wireframe over the texture)."""
import json
import os
import sys

from mdcommon import WORK as HERE, SCRIPTS, LIBS, job, pick_fit  # noqa: E402  (HERE = job work dir)

sys.path.insert(0, LIBS)
import cv2  # noqa: E402
import mapbox_earcut as earcut  # noqa: E402
import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from classify_edges import png, uv_crop  # noqa: E402

CLIP = 0.5
WORK = 1024          # analysis resolution (long side)
PAD = 3              # px safety margin at WORK res (mip / bilinear bleed)
MIN_ISLAND = 40      # px at WORK res
HOLE_MIN = 900       # px at WORK res: smaller holes are left to the mask
BUDGET = int(os.environ.get("FIT_BUDGET", "400"))   # triangles per decal


def opacity(r):
    m = uv_crop(Image.open(png(r["mask_tex"])).convert("RGBA"), r.get("uv"))
    a = np.asarray(m, np.float32)[..., "RGBA".index(r["mask_ch"])] / 255.0
    s = r.get("opacity_mul", 1.0)
    return np.clip(a * s, 0, 1)


def ring_area(p):
    x, y = p[:, 0], p[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))


def fit(a):
    h, w = a.shape
    sc = WORK / max(h, w)
    a = cv2.resize(a, (max(4, int(w * sc)), max(4, int(h * sc))), interpolation=cv2.INTER_AREA)
    H, W = a.shape
    vis = a > CLIP
    n, lab, stats, _ = cv2.connectedComponentsWithStats(vis.astype(np.uint8), 8)
    keep = np.zeros(n, bool)
    keep[1:] = stats[1:, cv2.CC_STAT_AREA] >= MIN_ISLAND
    vis_k = keep[lab]
    best = None
    for eps in (1.0, 1.5, 2.2, 3.2, 4.6, 6.5, 9.0, 12.5, 17.0):
        r = int(np.ceil(PAD + eps))
        k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
        m = cv2.dilate(vis_k.astype(np.uint8), k)
        cs, hier = cv2.findContours(m, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
        if hier is None:
            return None
        hier = hier[0]
        V, F = [], []
        for i, c in enumerate(cs):
            if hier[i][3] >= 0:
                continue
            outer = cv2.approxPolyDP(c, eps, True).reshape(-1, 2).astype(np.float64)
            if len(outer) < 3:
                continue
            rings = [outer]
            j = hier[i][2]
            while j >= 0:
                if abs(cv2.contourArea(cs[j])) >= HOLE_MIN:
                    hp = cv2.approxPolyDP(cs[j], eps, True).reshape(-1, 2).astype(np.float64)
                    # shrink holes away from visible pixels: erode hole = it was dilated with the mask already
                    if len(hp) >= 3:
                        rings.append(hp)
                j = hier[j][0]
            for q, rg in enumerate(rings):
                if (ring_area(rg) > 0) != (q == 0):
                    rings[q] = rg[::-1]
            poly = np.vstack(rings)
            ends = np.cumsum([len(x) for x in rings]).astype(np.uint32)
            tri = np.asarray(earcut.triangulate_float64(poly, ends), np.int64).reshape(-1, 3)
            base = sum(len(v) for v in V)
            V.append(poly)
            F.append(tri + base)
        if not V:
            return None
        V, F = np.vstack(V), np.vstack(F)
        # coverage check: rasterise the triangles, every visible texel must be inside
        cov = np.zeros((H, W), np.uint8)
        for t in F:
            cv2.fillPoly(cov, [np.round(V[t]).astype(np.int32)], 1)
        lost = int((vis_k & (cov == 0)).sum())
        res = dict(eps=eps, V=V, F=F, tris=len(F), area=float(cov.mean()), lost=lost,
                   lost_frac=lost / max(int(vis_k.sum()), 1), W=W, H=H)
        if best is None or (res["tris"] <= BUDGET and res["lost_frac"] <= 1e-4):
            best = res
        if res["tris"] <= BUDGET:
            break
    best["vis_frac"] = float(vis_k.mean())
    best["dropped_islands"] = int((~keep[1:]).sum())
    best["vis_k"] = vis_k
    return best


def preview(r, f, out):
    col = r.get("base") or r["mask_tex"]
    im = uv_crop(Image.open(png(col)).convert("RGBA"), r.get("uv")).resize((f["W"], f["H"]))
    bg = Image.new("RGBA", im.size, (110, 110, 110, 255))
    a = Image.fromarray((f["vis_k"] * 255).astype(np.uint8))
    bg.paste(im, (0, 0), a)
    d = ImageDraw.Draw(bg)
    for t in f["F"]:
        p = [tuple(f["V"][i]) for i in t] + [tuple(f["V"][t[0]])]
        d.line(p, fill=(0, 255, 255, 255), width=1)
    W, H = f["W"], f["H"]
    d.rectangle((0, 0, W - 1, H - 1), outline=(255, 80, 80, 255), width=2)
    s = 420 / max(W, H)
    bg = bg.convert("RGB").resize((int(W * s), int(H * s)), Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", (bg.width, bg.height + 44), (245, 245, 245))
    canvas.paste(bg, (0, 44))
    dd = ImageDraw.Draw(canvas)
    dd.text((4, 2), r["name"], fill=(0, 0, 0))
    dd.text((4, 18), "%d tris | card = %d%% of quad | lost visible texels %d | eps %.1f" % (
        f["tris"], round(100 * f["area"]), f["lost"], f["eps"]), fill=(60, 60, 60))
    canvas.save(out)


def main(names):
    e = json.load(open(os.path.join(HERE, "edges.json"), encoding="utf-8"))
    sv = json.load(open(os.path.join(HERE, "survey.json"), encoding="utf-8"))
    vec = {k.split("/")[-1]: v for k, v in sv["mis"].items()}
    od = os.path.join(HERE, "fit_%d" % BUDGET)
    os.makedirs(od, exist_ok=True)
    rows = []
    for n in names:
        r = dict(e[n], name=n)
        s = vec[n]["scal"]
        r["opacity_mul"] = s.get("Opacity", 1.0) * s.get("OpacityIntensity", 1.0) if r["root"] == "M_DBufferDecal_CNR" else 1.0
        if not r.get("mask_tex"):
            continue
        f = fit(opacity(r))
        if not f:
            rows.append((n, "no geometry"))
            continue
        preview(r, f, os.path.join(od, n + ".png"))
        json.dump({"name": n, "uv": r.get("uv"), "verts01": (f["V"] / [f["W"], f["H"]]).round(5).tolist(),
                   "faces": f["F"].tolist(), "region_px": [f["W"], f["H"]]},
                  open(os.path.join(od, n + ".json"), "w"))
        rows.append((n, f["tris"], round(100 * f["area"]), round(100 * f["vis_frac"]), f["lost"], f["eps"]))
    for x in rows:
        print(x)
    return rows


if __name__ == "__main__":
    e = json.load(open(os.path.join(HERE, "edges.json"), encoding="utf-8"))
    sel = sys.argv[1:] or [n for n, r in e.items() if r["verdict"] in ("hard", "borderline")]
    main(sel)
