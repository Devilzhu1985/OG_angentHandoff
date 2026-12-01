"""The 4K limit: sizes, and that scaling doesn't damage what each map means.
Uses a small limit so a test doesn't push 8K images around."""
import hashlib
import os
import shutil
import sys
import tempfile

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import mesh_import as mi       # noqa: E402

PASS = FAIL = 0
LIMIT = 64
FULL = 128


def check(name, cond, got=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("  ok   %s" % name)
    else:
        FAIL += 1
        print("  FAIL %s  got=%r" % (name, got))


def noise(seed, lo, hi, shape=(FULL, FULL)):
    return np.random.default_rng(seed).integers(lo, hi + 1, shape, dtype=np.uint8)


def write(folder, stem, arr):
    os.makedirs(folder, exist_ok=True)
    p = os.path.join(folder, stem + ".png")
    Image.fromarray(arr).save(p)
    return p


def fbx(folder, name):
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, name + ".fbx"), "wb") as f:
        f.write(b"x")


def normal_map():
    a = np.zeros((FULL, FULL, 3), np.uint8)
    a[..., 0] = np.linspace(40, 215, FULL).astype(np.uint8)[None, :]
    a[..., 1] = 128
    x = a[..., 0] / 127.5 - 1.0
    a[..., 2] = np.rint((np.sqrt(np.clip(1 - x * x, 0, 1)) + 1) * 127.5).astype(np.uint8)
    return a


def sha(p):
    return hashlib.sha1(open(p, "rb").read()).hexdigest()


def run_set(sets, staging):
    mi.apply_names(sets, "Props", "KWC", "01")
    for m in sets:
        m.mesh_dir, m.tex_dir, m.mi_dir = "/Game/X/Mesh", "/Game/X/Tex", "/Game/X/MI"
    return mi.prepare(sets, staging)


def main():
    tmp = tempfile.mkdtemp(prefix="meshsize_")
    keep = mi.MAX_TEXTURE_SIZE
    try:
        print("== sizes ==")
        ts = mi.target_size
        check("8K square", ts(8192, 8192) == (4096, 4096), ts(8192, 8192))
        check("4K exactly is left alone", ts(4096, 4096) is None)
        check("under is left alone", ts(2048, 1024) is None)
        check("one pixel over", ts(4097, 4097) == (4096, 4096), ts(4097, 4097))
        check("aspect kept", ts(8192, 4096) == (4096, 2048), ts(8192, 4096))
        check("tall too", ts(2048, 8192) == (512, 2048) or ts(2048, 8192) == (1024, 4096),
              ts(2048, 8192))
        odd = ts(5000, 3000)
        check("sides stay multiples of 4", odd[0] % 4 == 0 and odd[1] % 4 == 0 and
              max(odd) == 4096, odd)
        check("a thin strip keeps a size", min(ts(16384, 4)) >= 4, ts(16384, 4))
        mi.MAX_TEXTURE_SIZE = LIMIT

        print("== already packed: the R bands survive ==")
        d = os.path.join(tmp, "packed")
        fbx(d, "Crate")
        col = np.stack([noise(1, 60, 200)] * 3, -1)
        write(d, "Crate_D", col)
        write(d, "Crate_N", normal_map())
        r = np.where(noise(2, 0, 1) == 1, noise(3, 180, 255), noise(4, 115, 140))
        g, b = noise(5, 30, 220), noise(6, 200, 255)
        write(d, "Crate_SRO", np.stack([r, g, b], -1))
        st = os.path.join(tmp, "st1")
        sets, _ = mi.discover([d], st)
        tset = sets[0].sets[0]
        check("flagged at scan time", tset.oversize is True)
        check("not a conversion", tset.needs_convert is False)
        probs = run_set(sets, st)
        check("no problems", not probs, probs)
        im = {k: np.asarray(Image.open(v)) for k, v in tset.staged.items()}
        check("all three at the limit", all(a.shape[:2] == (LIMIT, LIMIT) for a in im.values()),
              {k: a.shape for k, a in im.items()})
        red = im["sro"][..., 0]
        gap = (red > 140) & (red < 180)
        check("nothing lands between the bands", int(gap.sum()) == 0, np.unique(red[gap]))
        check("nothing under spec", int(red.min()) >= 115, int(red.min()))
        check("both bands still there", (red >= 180).any() and (red <= 140).any())
        bad = np.asarray(Image.fromarray(r).resize((LIMIT, LIMIT), Image.BOX))
        check("a plain resize would have failed this",
              int(((bad > 140) & (bad < 180)).sum()) > 0)
        want_g = np.asarray(Image.fromarray(g).resize((LIMIT, LIMIT), Image.BOX)).astype(int)
        check("G is a normal average", abs(im["sro"][..., 1].astype(int) - want_g).max() <= 1)
        check("named as PNG with its suffix", tset.staged["sro"].endswith("_SRO.png"),
              tset.staged["sro"])
        check("source file untouched", Image.open(os.path.join(d, "Crate_SRO.png")).size ==
              (FULL, FULL))

        print("== ties on a 2:1 split can't invent a value ==")
        check_r = np.zeros((FULL, FULL), np.uint8)
        check_r[::2, :] = 235
        check_r[1::2, :] = 128
        out = mi._packed_red(check_r, (LIMIT, LIMIT))
        check("even split picks a band", set(np.unique(out)) <= {128, 235}, np.unique(out))

        print("== colour is averaged in linear light ==")
        c = np.zeros((FULL, FULL), np.uint8)
        c[:, ::2] = 255
        out = mi._srgb_band(c, (LIMIT, LIMIT))
        check("half black, half white reads 188, not 128", 186 <= int(out.mean()) <= 189,
              out.mean())
        flat = mi._srgb_band(np.full((FULL, FULL), 120, np.uint8), (LIMIT, LIMIT))
        check("a flat colour doesn't drift", int(flat.min()) == 120 and int(flat.max()) == 120,
              (flat.min(), flat.max()))

        print("== normals stay unit length ==")
        n = im["normal"] / 127.5 - 1.0
        length = np.linalg.norm(n, axis=-1)
        check("renormalised", abs(length - 1).max() < 0.02, (length.min(), length.max()))
        flat = np.full((FULL, FULL, 3), (128, 128, 255), np.uint8)
        check("flat stays flat", tuple(mi._normal(flat, (LIMIT, LIMIT))[0, 0]) == (128, 128, 255),
              mi._normal(flat, (LIMIT, LIMIT))[0, 0])
        zero = np.full((FULL, FULL, 3), (128, 128, 128), np.uint8)
        check("an empty normal doesn't divide by zero",
              int(mi._normal(zero, (LIMIT, LIMIT))[0, 0, 2]) > 200)

        print("== foreign set: shrunk before packing ==")
        d2 = os.path.join(tmp, "foreign")
        fbx(d2, "Kiosk")
        write(d2, "Kiosk_D", np.stack([noise(7, 150, 220)] * 3, -1))
        write(d2, "Kiosk_N", normal_map())
        ao, rough, metal = noise(8, 200, 255), noise(9, 90, 200), np.zeros((FULL, FULL), np.uint8)
        metal[:FULL // 2] = 255
        write(d2, "Kiosk_ORM", np.stack([ao, rough, metal], -1))
        st2 = os.path.join(tmp, "st2")
        sets2, _ = mi.discover([d2], st2)
        ts2 = sets2[0].sets[0]
        probs = run_set(sets2, st2)
        check("packed", not probs, probs)
        s = np.asarray(Image.open(ts2.staged["sro"]))
        check("at the limit", s.shape[:2] == (LIMIT, LIMIT), s.shape)
        gap = (s[..., 0] > 140) & (s[..., 0] < 180)
        check("no band damage", int(gap.sum()) == 0)
        want = np.asarray(Image.fromarray(rough).resize((LIMIT, LIMIT), Image.BOX)).astype(int)
        check("G is roughness", abs(s[..., 1].astype(int) - want).max() <= 1)
        check("the temp folder is gone",
              not os.path.exists(os.path.join(st2, ts2.key, "_small")))
        check("the set still points at the originals",
              ts2.src.maps["packed"].path == os.path.join(d2, "Kiosk_ORM.png"),
              ts2.src.maps["packed"].path)
        again = mi.prepare(sets2, st2)
        check("running it twice is fine", not again, again)

        print("== the name still decides the layout ==")
        d3 = os.path.join(tmp, "mra")
        fbx(d3, "Bin")
        write(d3, "Bin_D", np.stack([noise(10, 150, 220)] * 3, -1))
        m2 = np.zeros((FULL, FULL), np.uint8)
        write(d3, "Bin_MRA", np.stack([m2, noise(11, 90, 200), noise(12, 200, 255)], -1))
        st3 = os.path.join(tmp, "st3")
        sets3, _ = mi.discover([d3], st3)
        run_set(sets3, st3)
        s3 = np.asarray(Image.open(sets3[0].sets[0].staged["sro"]))
        check("MRA is read as MRA after shrinking", int(s3[..., 0].max()) <= 140, s3[..., 0].max())

        print("== colour alpha and 16-bit height ==")
        d4 = os.path.join(tmp, "alpha")
        rgba = np.zeros((FULL, FULL, 4), np.uint8)
        rgba[..., 0] = 200
        rgba[:, :, 3] = 0
        rgba[:, FULL // 2:, 3] = 255
        p = write(d4, "a_D", rgba)
        import texture_convert as tc
        o = os.path.join(d4, "o.png")
        mi.scale_map(tc.SourceFile("a", p), "color", (LIMIT, LIMIT), o)
        out = np.asarray(Image.open(o))
        check("colour under zero alpha survives", int(out[0, 0, 0]) == 200, out[0, 0])
        check("alpha kept", out.shape[2] == 4 and int(out[0, -1, 3]) == 255, out.shape)
        h = (np.arange(FULL * FULL).reshape(FULL, FULL) * 7 % 65535).astype(np.uint16)
        p = os.path.join(d4, "h.png")
        Image.fromarray(h).save(p)
        o = os.path.join(d4, "h2.png")
        mi.scale_map(tc.SourceFile("h", p), "plain", (LIMIT, LIMIT), o)
        hi = Image.open(o)
        check("height stays 16-bit", np.asarray(hi).dtype == np.uint16 or
              int(np.asarray(hi).max()) > 255, (hi.mode, np.asarray(hi).max()))

        print("== under the limit: not touched ==")
        mi.MAX_TEXTURE_SIZE = FULL
        d5 = os.path.join(tmp, "fits")
        fbx(d5, "Ok")
        write(d5, "Ok_D", np.stack([noise(13, 60, 200)] * 3, -1))
        write(d5, "Ok_SRO", np.stack([r, g, b], -1))
        st5 = os.path.join(tmp, "st5")
        sets5, _ = mi.discover([d5], st5)
        t5 = sets5[0].sets[0]
        run_set(sets5, st5)
        check("not flagged", t5.oversize is False)
        check("byte-identical copy", sha(t5.staged["sro"]) == sha(os.path.join(d5, "Ok_SRO.png")))

        print("== the check stops an import ==")
        mi.MAX_TEXTURE_SIZE = LIMIT
        real = mi.target_size
        mi.target_size = lambda w, h, limit=None: None     # scaling silently broken
        sets6, _ = mi.discover([d5], os.path.join(tmp, "st6"))
        probs = run_set(sets6, os.path.join(tmp, "st6"))
        mi.target_size = real
        check("reported as a problem", any("not importing" in x for x in probs), probs)
    finally:
        mi.MAX_TEXTURE_SIZE = keep
        shutil.rmtree(tmp, ignore_errors=True)
    print("\n%d passed, %d failed" % (PASS, FAIL))
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
