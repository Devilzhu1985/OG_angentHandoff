"""Offline preview sheets for Hong to confirm mesh-decal candidates.
Each tile: LEFT = decal as it renders today (soft alpha blend over a grey plaster backdrop),
RIGHT = mesh-decal preview (same texture, alpha hard-cut at 0.5 = masked material) over the same backdrop,
plus an alpha thumbnail. Texture previews from the source PNGs, not in-engine captures."""
import json
import os

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage

from mdcommon import WORK as HERE, SCRIPTS, LIBS, job, pick_fit  # noqa: E402  (HERE = job work dir)
OUT = os.path.join(HERE, "sheets")
T = 300          # tile image size
PAD = 8


def png(p):
    return os.path.join(HERE, "tex_png", p.split("/")[-1].split(".")[0] + ".png")


def fit(im, size):
    w, h = im.size
    s = size / max(w, h)
    return im.resize((max(1, int(w * s)), max(1, int(h * s))), Image.Resampling.LANCZOS)


def backdrop(w, h):
    rng = np.random.default_rng(3)
    n = ndimage.gaussian_filter(rng.random((h, w)), 2.0)
    g = 0.42 + (n - n.mean()) * 0.6
    return np.repeat(g[..., None], 3, axis=2).clip(0, 1)


def font(sz):
    for f in ("C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/arial.ttf"):
        if os.path.exists(f):
            return ImageFont.truetype(f, sz)
    return ImageFont.load_default()


F, FS = font(15), font(12)


def tile(name, r):
    from classify_edges import uv_crop
    base = r.get("base")
    uv = r.get("uv")
    col = uv_crop(Image.open(png(base)).convert("RGBA"), uv) if base and os.path.exists(png(base)) else None
    if r.get("mask_tex"):
        m = uv_crop(Image.open(png(r["mask_tex"])).convert("RGBA"), uv)
        a = np.asarray(m, np.float32)[..., "RGBA".index(r["mask_ch"])] / 255.0
        a = Image.fromarray((a * 255).astype(np.uint8))
    elif col is not None:
        a = col.split()[3]
    else:
        return None
    ref = col if col is not None else a.convert("RGBA")
    ref = fit(ref, T)
    w, h = ref.size
    c = np.asarray(ref.convert("RGB"), np.float32) / 255.0
    tint = (r.get("tint") or [1, 1, 1])[:3]
    lin = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4) * np.array(tint, np.float32)
    c = np.where(lin <= 0.0031308, lin * 12.92, 1.055 * np.power(np.clip(lin, 0, 1), 1 / 2.4) - 0.055)
    al = np.asarray(a.resize((w, h), Image.Resampling.LANCZOS), np.float32) / 255.0
    mul = r.get("opacity_mul", 1.0)
    al = np.clip(al * mul, 0, 1)
    bg = backdrop(w, h)
    soft = c * al[..., None] + bg * (1 - al[..., None])
    hard_a = (al > 0.5).astype(np.float32)
    hard = c * hard_a[..., None] + bg * (1 - hard_a[..., None])
    to = lambda x: Image.fromarray((x.clip(0, 1) * 255).astype(np.uint8))
    W = 2 * T + 110 + 3 * PAD
    H = T + 62
    im = Image.new("RGB", (W, H), (245, 245, 245))
    im.paste(to(soft), (PAD, 42))
    im.paste(to(hard), (T + 2 * PAD, 42))
    im.paste(to(np.repeat(al[..., None], 3, 2)).resize((110, int(110 * h / w))), (2 * T + 3 * PAD, 42))
    d = ImageDraw.Draw(im)
    d.text((PAD, 4), name, fill=(10, 10, 10), font=F)
    mt = r.get("metrics") or {}
    info = "placed %d  |  semi %s  edge %s  |  %s" % (r["placed"], mt.get("semi", "-"), mt.get("edge", "-"),
                                                     r.get("source", "")[:60])
    d.text((PAD, 23), info, fill=(70, 70, 70), font=FS)
    d.text((PAD, T + 44), "today (soft blend)", fill=(90, 90, 90), font=FS)
    d.text((T + 2 * PAD, T + 44), "mesh decal (masked 0.5)", fill=(90, 90, 90), font=FS)
    d.text((2 * T + 3 * PAD, 26 + 0), "alpha", fill=(90, 90, 90), font=FS)
    if r.get("notes"):
        d.text((2 * T + 3 * PAD, 160), "\n".join(x[:18] for x in r["notes"])[:120], fill=(160, 60, 0), font=FS)
    return im


def sheet(items, fn, cols=2):
    tiles = [t for t in (tile(n, r) for n, r in items) if t]
    if not tiles:
        return None
    tw, th = tiles[0].size
    rows = (len(tiles) + cols - 1) // cols
    S = Image.new("RGB", (cols * tw + (cols + 1) * 6, rows * th + (rows + 1) * 6), (205, 205, 205))
    for i, t in enumerate(tiles):
        S.paste(t, (6 + (i % cols) * (tw + 6), 6 + (i // cols) * (th + 6)))
    p = os.path.join(OUT, fn)
    S.save(p, quality=88)
    return p, len(tiles)


def main():
    os.makedirs(OUT, exist_ok=True)
    e = json.load(open(os.path.join(HERE, "edges.json"), encoding="utf-8"))
    sv = json.load(open(os.path.join(HERE, "survey.json"), encoding="utf-8"))
    vec = {k.split("/")[-1]: v["vec"] for k, v in sv["mis"].items()}
    for n, r in e.items():
        r["tint"] = vec.get(n, {}).get("BaseColor Tint")
        s = r.get("scal", {})
        r["opacity_mul"] = s.get("Opacity", 1.0) * s.get("OpacityIntensity", 1.0) if r["root"] == "M_DBufferDecal_CNR" else 1.0
        if r["root"] != "M_DBufferDecal_CNR":   # cards / M_EV_Scene_Decal: basecolor alpha
            b = r["tex"].get("BaseColor Map") or r["tex"].get("BaseColor")
            r["base"] = b
            if b and os.path.exists(png(b)):
                a = np.asarray(Image.open(png(b)).convert("RGBA"), np.float32)[..., 3] / 255
                r["mask_tex"], r["mask_ch"], r["source"] = b, "A", "BaseColor alpha %s" % b.split("/")[-1]
                vis = a > 0.05
                semi = (a > 0.05) & (a < 0.95)
                r["metrics"] = {"semi": round(float(semi.sum() / max(vis.sum(), 1)), 3), "edge": "-"}
    # visual overrides after looking at the sheets: <work>/overrides.json {"MI_x": ["hard"|"borderline"|"soft", "why"]}
    op = os.path.join(HERE, "overrides.json")
    OVERRIDE = json.load(open(op, encoding="utf-8")) if os.path.exists(op) else {}
    for n, (v, why) in OVERRIDE.items():
        if n in e and e[n]["verdict"] != v:
            e[n]["notes"].append("moved %s -> %s after visual check: %s" % (e[n]["verdict"], v, why))
            e[n]["verdict"] = v
    order = lambda v: sorted([(n, r) for n, r in e.items() if r["verdict"] == v],
                             key=lambda x: -x[1]["placed"])
    res = {}
    res["1_hard"] = sheet(order("hard"), "1_hard_candidates.jpg")
    res["2_borderline"] = sheet(order("borderline"), "2_borderline.jpg")
    res["3_cards_other"] = sheet(order("card")[:1], "3_existing_wall_cards.jpg")
    res["4_soft"] = sheet(order("soft"), "4_soft_stay_deferred.jpg", cols=3)
    json.dump(e, open(os.path.join(HERE, "edges.json"), "w", encoding="utf-8"), indent=1)
    for k, v in res.items():
        print(k, v)


if __name__ == "__main__":
    main()
