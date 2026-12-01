"""Offline: pack the mesh-decal cards into shared 4K atlas page(s) (one MI for all cards).
Per card: crop the texture region the card shows (MI UV sub-region), restricted to the fitted mesh's bbox,
bake BaseColorTint (linear) + opacity (-> D alpha) + normal (intensity) + SRO (R spec 0.5 / metal 1.0 from MRO.R,
G roughness, B AO), bleed colours into the empty texels (no dark fringes in mips), pack (MaxRects, mdcommon.Page,
no rotation) at ONE uniform texel density = the largest that fits PAGES x 4096^2 and never upscales a source.
Writes atlas/pages/T_MD_Atlas_P<n>_{D,N,SRO,H}.png, atlas/fit/<MI>.json (verts01 + page UVs), atlas/atlas.json."""
import json
import math
import os
import sys

import numpy as np
from PIL import Image
from scipy import ndimage

from mdcommon import WORK as HERE, SCRIPTS, LIBS, job, pick_fit  # noqa: E402  (HERE = job work dir)
from classify_edges import uv_crop  # noqa: E402
from mdcommon import Page  # noqa: E402
from heightgen import integrate, load_normal  # noqa: E402

Image.MAX_IMAGE_PIXELS = None
P = 4096
GUTTER = int(os.environ.get("MD_GUTTER", "24"))   # POM offsets UVs up to ~depth*tan(view) -> 24 px for 2 cm at 60 deg
PAGES = int(os.environ.get("MD_PAGES", "1"))
TINT_MASK = os.environ.get("MD_TINT_MASK", "1") == "1"
POM_DEPTH_CM = float(os.environ.get("MD_POM_DEPTH_CM") or job().get("pom_depth_cm", 4.0))   # world depth of the full 0..1 height range
FLAT_CM = 0.03                                                   # integrated relief below this -> flat height
OUT = os.path.join(HERE, "atlas")
SURF = "Surface map(R: Spec & Metalness ;G: Roughness ; B: AO)"


def png(path):
    n = path.split("/")[-1].split(".")[0]
    for d in ("tex_png", "mro_png", "calib"):
        p = os.path.join(HERE, d, n + ".png")
        if os.path.exists(p):
            return p
    raise FileNotFoundError(n)


def s2l(x):
    return np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4)


def l2s(x):
    x = np.clip(x, 0, 1)
    return np.where(x <= 0.0031308, x * 12.92, 1.055 * np.power(x, 1 / 2.4) - 0.055)


def region(path, uv):
    return uv_crop(Image.open(png(path)).convert("RGBA"), uv)


def sample(img, box01, wh):
    """crop img over a 0..1 box (may extend past 0..1 -> edge clamp) and resize to wh; float 0..1 RGBA."""
    W, H = img.size
    pad = 64
    a = np.pad(np.asarray(img), ((pad, pad), (pad, pad), (0, 0)), mode="edge")
    im = Image.fromarray(a)
    x0, y0, x1, y1 = box01
    lim_x, lim_y = (pad - 1) / W, (pad - 1) / H
    x0, x1 = max(x0, -lim_x), min(x1, 1 + lim_x)
    y0, y1 = max(y0, -lim_y), min(y1, 1 + lim_y)
    box = (x0 * W + pad, y0 * H + pad, x1 * W + pad, y1 * H + pad)
    down = (box[2] - box[0]) > wh[0]
    r = im.resize(wh, Image.Resampling.BOX if down else Image.Resampling.BILINEAR, box=box)
    return np.asarray(r, np.float32) / 255.0


def bleed(arr, keep):
    """copy the nearest kept texel into every other texel (all channels)."""
    if keep.all() or not keep.any():
        return arr
    _, (iy, ix) = ndimage.distance_transform_edt(~keep, return_indices=True)
    return arr[iy, ix]


def authored_height(base_tex):
    """real _H next to the set's _D (e.g. RoadPatch_01) -> path in calib/, else None."""
    stem = base_tex.split("/")[-1].split(".")[0]
    if not stem.endswith("_D"):
        return None
    for d in ("calib", "tex_png"):
        p = os.path.join(HERE, d, stem[:-2] + "_H.png")
        if os.path.exists(p):
            return p
    return None


def sample_gray16(path, uv, box01, wh):
    im = Image.open(path)
    a = np.asarray(im)
    a = a.astype(np.float32) / (65535.0 if a.dtype == np.uint16 else 255.0)
    if a.ndim == 3:
        a = a[..., 0]
    img = Image.fromarray((a * 255).astype(np.uint8)).convert("RGBA")
    return sample(uv_crop(img, uv), box01, wh)[..., 0]


def main():
    spec = json.load(open(os.path.join(HERE, "gym", os.environ.get("MD_SPEC", "gym_spec.json")), encoding="utf-8"))
    flips = json.load(open(os.path.join(HERE, "flipgreen.json"), encoding="utf-8"))
    os.makedirs(os.path.join(OUT, "pages"), exist_ok=True)
    os.makedirs(os.path.join(OUT, "fit"), exist_ok=True)
    pieces = []
    for s in spec:
        n = s["name"]
        fit = pick_fit(n)
        v = np.array(fit["verts01"])
        b = [max(0.0, v[:, 0].min()), max(0.0, v[:, 1].min()), min(1.0, v[:, 0].max()), min(1.0, v[:, 1].max())]
        uv = s["vec"].get("UV_Transform")
        src = region(s["tex"]["BaseColor Map"], uv)
        cm = ((b[2] - b[0]) * s["w_cm"], (b[3] - b[1]) * s["h_cm"])
        src_ppcm = src.size[0] / s["w_cm"]                    # source texels per cm (never upscale)
        key = json.dumps([sorted(s["tex"].items()), uv, s["vec"].get("BaseColorTint"), s["vec"].get("OpacityMapChannel"),
                          s["vec"].get("Opacity Control"), s["vec"].get("Roughness Control"),
                          s["scal"].get("NormalIntensity"), [round(x, 4) for x in b], s["w_cm"], s["h_cm"]])
        pieces.append(dict(s=s, fit=fit, box=b, cm=cm, src_ppcm=src_ppcm, uv=uv, key=key))
    # identical texture region + bake settings -> one shared rect (members keep their own mesh UVs mapping)
    groups = {}
    for p in pieces:
        groups.setdefault(p["key"], []).append(p)
    members = {id(g[0]): g for g in groups.values()}
    pieces = [g[0] for g in groups.values()]
    print("cards %d -> unique pieces %d; shared: %s" % (sum(len(g) for g in groups.values()), len(pieces),
          [[m["s"]["name"][3:] for m in g] for g in groups.values() if len(g) > 1]))
    cap = min(p["src_ppcm"] for p in pieces)

    def try_pack(dens):
        pages = [Page(i, P) for i in range(PAGES)]
        rects = []
        order = sorted(range(len(pieces)), key=lambda i: -max(pieces[i]["cm"]))
        for i in order:
            p = pieces[i]
            k = min(dens, p["src_ppcm"])
            w = int(math.ceil(p["cm"][0] * k)) + 2 * GUTTER
            h = int(math.ceil(p["cm"][1] * k)) + 2 * GUTTER
            r = None
            for pg in pages:
                r = pg.insert(w, h)
                if r:
                    rects.append((i, pg.id, r, k))
                    break
            if r is None:
                return None
        return rects

    lo, hi, best = 0.5, 40.0, None
    for _ in range(30):
        mid = (lo + hi) / 2
        r = try_pack(mid)
        if r:
            best, lo = (mid, r), mid
        else:
            hi = mid
    dens, rects = best
    print("density %.2f px/cm (%.0f px/m), source cap min %.1f px/cm, pages %d" % (dens, dens * 100, cap, PAGES))
    D = [np.zeros((P, P, 4), np.float32) for _ in range(PAGES)]
    N = [np.zeros((P, P, 3), np.float32) + np.float32([0.5, 0.5, 1.0]) for _ in range(PAGES)]
    S = [np.zeros((P, P, 3), np.float32) + np.float32([0.5, 0.5, 1.0]) for _ in range(PAGES)]
    Z = [np.zeros((P, P), np.float32) for _ in range(PAGES)]           # height in cm, centred per piece
    zstats = []
    used = [0] * PAGES
    report = {"density_px_per_cm": dens, "pages": PAGES, "cards": {}}
    for i, pid, (x, y, w, h), k in rects:
        p = pieces[i]
        s = p["s"]
        b = p["box"]
        iw, ih = w - 2 * GUTTER, h - 2 * GUTTER
        gx = GUTTER / iw * (b[2] - b[0])
        gy = GUTTER / ih * (b[3] - b[1])
        box = (b[0] - gx, b[1] - gy, b[2] + gx, b[3] + gy)
        t = s["tex"]
        col = sample(region(t["BaseColor Map"], p["uv"]), box, (w, h))
        # M_Masked_Simple_POM colour path (MF_Color_Adjust + MFW_ML_Base_GeoUV): tint is saturated, then applied
        # through lerp(base, base * tint, mask) with mask = BaseColor Map channel 'TintMaskChannel' (default B).
        tint = np.clip(np.float32((s["vec"].get("BaseColorTint") or [1, 1, 1])[:3]), 0, 1)
        lin = s2l(col[..., :3])
        mask = lin[..., 2:3] if TINT_MASK else 1.0
        rgb = l2s(lin + (lin * tint - lin) * mask)
        ch = "RGBA"[int(np.argmax(s["vec"]["OpacityMapChannel"]))]
        a = sample(region(t["Opacity Map"], p["uv"]), box, (w, h))[..., "RGBA".index(ch)]
        if s["vec"].get("Opacity Control", [0, 1])[0] > 0.5:
            a = 1 - a
        keep = a > 0.5
        if "Normal Map" in t:
            nm = sample(region(t["Normal Map"], p["uv"]), box, (w, h))[..., :3]
            if flips.get(t["Normal Map"], {}).get("flip_green"):      # UE flips green on import -> bake the same
                nm[..., 1] = 1.0 - nm[..., 1]
            inten = s["scal"].get("NormalIntensity", 1.0)
            if abs(inten - 1) > 1e-3:
                xy = (nm[..., :2] * 2 - 1) * inten
                z = np.sqrt(np.clip(1 - (xy ** 2).sum(-1), 0, 1))
                nm = np.dstack([xy * 0.5 + 0.5, z * 0.5 + 0.5])
        else:
            nm = np.zeros((h, w, 3), np.float32) + np.float32([0.5, 0.5, 1.0])
        if SURF in t:
            m = sample(region(t[SURF], p["uv"]), box, (w, h))
            sro = np.dstack([np.where(m[..., 0] > 0.5, 1.0, 0.5), m[..., 1], m[..., 2]])
        else:
            rr = s["vec"].get("Roughness Control", [0.5])[0]
            sro = np.zeros((h, w, 3), np.float32) + np.float32([0.5, rr, 1.0])
        # ---- height (cm): authored _H if the set has one (shape kept, scale matched), else integrate the normal
        # flat normal outside the (slightly grown) visible mask: bled normals would integrate into fake ramps
        inside = ndimage.binary_dilation(keep, iterations=3) if keep.any() else np.ones_like(keep)
        nm_int = np.where(inside[..., None], nm, np.float32([0.5, 0.5, 1.0]))
        z = integrate(*load_normal(nm_int), green=1.0, hp=0.05) / k                # texel units -> cm
        src_h = authored_height(t["BaseColor Map"])
        if src_h:
            ha = sample_gray16(src_h, p["uv"], box, (w, h))
            m_ = keep if keep.any() else np.ones_like(keep)
            z = (ha - ha[m_].mean()) / max(ha[m_].std(), 1e-6) * max(z[m_].std(), 1e-6)
        m_ = keep if keep.any() else np.ones_like(keep)
        z = z - np.median(z[m_])
        p99 = float(np.percentile(np.abs(z[m_]), 99))
        zstats.append((s["name"], p99, bool(src_h)))
        # per-piece normalisation (like authored height maps): +-1 = the piece's own relief; near-flat stays flat
        z = np.clip(z / p99, -1, 1) if p99 > FLAT_CM else np.zeros_like(z)
        rgb, nm, sro, z = bleed(rgb, keep), bleed(nm, keep), bleed(sro, keep), bleed(z, keep)
        if keep.any() and not keep.all():       # height: fade the bled values back to the surface (0) over 6 px
            dist = ndimage.distance_transform_edt(~keep)
            z = z * np.clip(1.0 - dist / 6.0, 0.0, 1.0)
        Z[pid][y:y + h, x:x + w] = z
        D[pid][y:y + h, x:x + w, :3] = rgb
        D[pid][y:y + h, x:x + w, 3] = a
        N[pid][y:y + h, x:x + w] = nm
        S[pid][y:y + h, x:x + w] = sro
        used[pid] += w * h
        # card UVs: verts01 (region space) -> page space through the inner rect (every member of the group)
        for mp in members[id(p)]:
            v = np.array(mp["fit"]["verts01"])
            u = (x + GUTTER + (v[:, 0] - b[0]) / (b[2] - b[0]) * iw) / P
            vv = (y + GUTTER + (v[:, 1] - b[1]) / (b[3] - b[1]) * ih) / P
            out = dict(mp["fit"], page=pid, uv_page=np.stack([u, vv], 1).round(6).tolist())
            json.dump(out, open(os.path.join(OUT, "fit", mp["s"]["name"] + ".json"), "w"))
            report["cards"][mp["s"]["name"]] = {"page": pid, "rect": [x, y, w, h], "px_per_cm": round(k, 2),
                                                "shared_with": [m["s"]["name"] for m in members[id(p)] if m is not mp]}
    # one global depth scale: 99th percentile of |z| over pieces -> half range of the 8-bit height (0.5 = surface)
    dh = 1.0                                                          # z is already normalised to -1..1
    report["pom_depth_cm"] = POM_DEPTH_CM
    report["pom_intensity_uv"] = round(POM_DEPTH_CM * dens / P, 5)    # full 0..1 height range in atlas UV units
    report["flat_pieces"] = [n for n, z, _ in zstats if z <= FLAT_CM]
    report["height_sources"] = {n: ("authored" if a else "generated") for n, _, a in zstats}
    report["height_p99_cm"] = {n: round(z, 3) for n, z, _ in zstats}
    for pid in range(PAGES):
        hgt = np.clip(0.5 + Z[pid] / (2 * dh), 0, 1)
        Image.fromarray((hgt * 255 + 0.5).astype(np.uint8)).convert("RGB").save(
            os.path.join(OUT, "pages", "T_MD_Atlas_P%02d_H.png" % pid))
    for pid in range(PAGES):
        # empty page area: mid grey / flat normal, alpha 0
        Image.fromarray((np.clip(D[pid], 0, 1) * 255 + 0.5).astype(np.uint8), "RGBA").save(
            os.path.join(OUT, "pages", "T_MD_Atlas_P%02d_D.png" % pid))
        Image.fromarray((np.clip(N[pid], 0, 1) * 255 + 0.5).astype(np.uint8)).save(
            os.path.join(OUT, "pages", "T_MD_Atlas_P%02d_N.png" % pid))
        Image.fromarray((np.clip(S[pid], 0, 1) * 255 + 0.5).astype(np.uint8)).save(
            os.path.join(OUT, "pages", "T_MD_Atlas_P%02d_SRO.png" % pid))
        report["fill_p%02d" % pid] = round(used[pid] / (P * P), 3)
    json.dump(report, open(os.path.join(OUT, "atlas.json"), "w"), indent=1)
    print({k: v for k, v in report.items() if k != "cards"})


if __name__ == "__main__":
    main()
