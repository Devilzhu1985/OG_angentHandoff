"""OBJ, USD and the other formats: routing, the .mtl, Blender, and what goes
into the manifest. The Blender tests run only when Blender is installed."""
import json
import os
import shutil
import sys
import tempfile
import zipfile

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import mesh_formats as mf    # noqa: E402
import mesh_import as mi     # noqa: E402

PASS = FAIL = 0


def check(name, cond, got=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("  ok   %s" % name)
    else:
        FAIL += 1
        print("  FAIL %s  got=%r" % (name, got))


def png(path, rgb, size=32):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    a = np.zeros((size, size, 3), np.uint8)
    a[...] = rgb
    Image.fromarray(a).save(path)


CUBE = ["v %g %g %g" % p for p in [(x, y, z) for x in (0, 1) for y in (0, 1) for z in (0, 1)]]
CUBE += ["vt 0 0", "vt 1 0", "vt 1 1", "vt 0 1"]
FACES = ["f 1/1 3/2 4/3 2/4", "f 5/1 6/2 8/3 7/4", "f 1/1 2/2 6/3 5/4", "f 3/1 7/2 8/3 4/4",
         "f 1/1 5/2 7/3 3/4", "f 2/1 4/2 8/3 6/4"]


def obj(folder, name, mtl=None, materials=()):
    os.makedirs(folder, exist_ok=True)
    lines = (["mtllib %s" % mtl] if mtl else []) + CUBE
    if materials:
        for i, m in enumerate(materials):
            lines += ["usemtl " + m] + FACES[i * 3:(i + 1) * 3]
    else:
        lines += FACES
    with open(os.path.join(folder, name + ".obj"), "w") as f:
        f.write("\n".join(lines) + "\n")


def main():
    tmp = tempfile.mkdtemp(prefix="meshfmt_")
    try:
        print("== routing ==")
        for ext, want in ((".fbx", "native"), (".OBJ", "native"), (".glb", "gltf"),
                          (".usdz", "blender"), (".usda", "blender"), (".abc", "blender"),
                          (".stl", "blender"), (".ply", "blender"), (".blend", "blender"),
                          (".max", ""), (".txt", "")):
            check("%s -> %s" % (ext, want or "none"), mf.route(ext) == want, mf.route(ext))
        check("FBX is preferred over everything", mf.PRIORITY[0] == ".fbx")

        print("== the .mtl ==")
        d = os.path.join(tmp, "mtl")
        png(os.path.join(d, "tex", "crate_albedo.png"), (150, 120, 90))
        png(os.path.join(d, "tex", "crate_normal.png"), (128, 128, 255))
        png(os.path.join(d, "crate rough.png"), (100, 100, 100))
        with open(os.path.join(d, "crate.mtl"), "w") as f:
            f.write("newmtl Wood\nKd 1 1 1\nmap_Kd tex\\crate_albedo.png\n"
                    "map_Bump -bm 0.5 tex/crate_normal.png\nmap_Pr crate rough.png\n"
                    "newmtl Metal\nKd 0.5 0.5 0.5\n")
        m = mf.read_mtl(os.path.join(d, "crate.mtl"))
        check("two materials", sorted(m) == ["Metal", "Wood"], m)
        check("backslash path resolved", os.path.isfile(m["Wood"]["color"]), m["Wood"])
        check("-bm option skipped", m["Wood"]["normal"].endswith("crate_normal.png"), m["Wood"])
        check("space in a file name", m["Wood"]["rough"].endswith("crate rough.png"), m["Wood"])
        check("a material with no maps", m["Metal"] == {})

        print("== OBJ with a .mtl: textures come from it ==")
        obj(d, "crate", "crate.mtl", ("Wood", "Metal"))
        png(os.path.join(d, "crate_D.png"), (10, 10, 10))       # would win a name match
        st = os.path.join(tmp, "st")
        sets, sk = mi.discover([d], st)
        check("one mesh", len(sets) == 1, (sets, sk))
        ms = sets[0]
        check("Y-up by default", ms.up == "Y" and ms.rotation == mf.OBJ_Y_UP_ROTATION,
              (ms.up, ms.rotation))
        mi.set_up_axis(ms, "Z")
        check("Z-up: no rotation", ms.rotation is None)
        e = mi.manifest([ms], {})["sets"][0] if ms.active else None
        mi.set_up_axis(ms, "Y")
        try:
            mi.set_up_axis(ms, "X")
            check("a bad axis is refused", False)
        except ValueError:
            check("a bad axis is refused", True)
        check("the OBJ itself is imported", ms.fbx.endswith("crate.obj"), ms.fbx)
        check("one set, for the textured material", [t.slot for t in ms.sets] == ["Wood"],
              [t.slot for t in ms.sets])
        ts = ms.sets[0]
        check("colour from the .mtl, not the name match",
              ts.src.maps["color"].path.endswith("crate_albedo.png"), ts.src.maps)
        check("loose roughness is packed", ts.needs_convert and "rough" in ts.src.maps)
        mi.apply_names(sets, "Props", "KWC", "01")
        ms.mesh_dir, ms.tex_dir, ms.mi_dir = "/Game/X/M", "/Game/X/T", "/Game/X/I"
        probs = mi.prepare(sets, st)
        check("prepared", not probs, probs)
        man = mi.manifest(sets, {})
        e = man["sets"][0]
        check("rotation in the manifest", e["rotation"] == [90.0, 0.0, 0.0], e["rotation"])
        check("slot name in the manifest", e["mi"][0]["slot"] == "Wood", e["mi"])
        check("Kd-only material skipped quietly", all(t.slot != "Metal" for t in ms.sets))

        print("== OBJ without a .mtl: paired by name like an FBX ==")
        d2 = os.path.join(tmp, "plain")
        obj(d2, "Barrel")
        png(os.path.join(d2, "Barrel_D.png"), (90, 90, 90))
        png(os.path.join(d2, "Barrel_N.png"), (128, 128, 255))
        sets2, _ = mi.discover([d2], st)
        check("found", len(sets2) == 1 and sets2[0].fbx_name == "Barrel.obj", sets2)
        check("textures paired by name", len(sets2[0].sets) == 1 and
              "color" in sets2[0].sets[0].src.maps, sets2[0].sets)
        check("still rotated", sets2[0].rotation == mf.OBJ_Y_UP_ROTATION)

        print("== big OBJ: only the ends are read ==")
        big = os.path.join(tmp, "big")
        os.makedirs(big)
        with open(os.path.join(big, "huge.obj"), "w") as f:
            f.write("mtllib huge.mtl\nusemtl Stone\n")
            f.write("v 0 0 0\n" * 1500000)
            f.write("usemtl Moss\nf 1 1 1\n")
        info = mf.scan_obj(os.path.join(big, "huge.obj"), max_bytes=64 * 1024)
        check("partial read", info["partial"] is True)
        check("both ends seen", info["materials"] == ["Stone", "Moss"], info["materials"])

        print("== OBJ in a zip brings its .mtl ==")
        zp = os.path.join(tmp, "pack.zip")
        with zipfile.ZipFile(zp, "w") as z:
            for root, _dd, files in os.walk(d):
                for fn in files:
                    p = os.path.join(root, fn)
                    z.write(p, os.path.relpath(p, d))
        sets3, sk3 = mi.discover([zp], os.path.join(tmp, "st3"))
        check("zip: OBJ + mtl + textures", len(sets3) == 1 and sets3[0].sets and
              sets3[0].sets[0].src.maps["color"].path.endswith("crate_albedo.png"), (sets3, sk3))

        print("== formats nobody can read here are named, not ignored ==")
        d4 = os.path.join(tmp, "dcc")
        os.makedirs(d4)
        for n in ("scene.max", "rig.mb", "sculpt.ztl", "box.c4d"):
            open(os.path.join(d4, n), "w").close()
        obj(d4, "Ok")
        sets4, sk4 = mi.discover([d4], os.path.join(tmp, "st4"))
        check("the OBJ still imports", [m.fbx_name for m in sets4] == ["Ok.obj"], sets4)
        for n, word in (("scene.max", "3ds Max"), ("rig.mb", "Maya"), ("sculpt.ztl", "ZBrush"),
                        ("box.c4d", "Cinema 4D")):
            check(n + " explained", any(s.startswith(n) and word in s for s in sk4), sk4)
        _, sk5 = mi.discover([os.path.join(d4, "scene.max")], os.path.join(tmp, "st5"))
        check("dropped on its own too", any("3ds Max" in s for s in sk5), sk5)

        print("== no Blender: said plainly ==")
        d6 = os.path.join(tmp, "usd")
        os.makedirs(d6)
        with open(os.path.join(d6, "prop.usda"), "w") as f:
            f.write("#usda 1.0\n")
        sets6, sk6 = mi.discover([d6], os.path.join(tmp, "st6"), blender="")
        check("no row", sets6 == [], sets6)
        check("says it needs Blender", any("needs Blender" in s for s in sk6), sk6)

        print("== same name, two formats: one row ==")
        d7 = os.path.join(tmp, "dupe")
        obj(d7, "Chair")
        with open(os.path.join(d7, "Chair.fbx"), "wb") as f:
            f.write(b"x")
        sets7, sk7 = mi.discover([d7], os.path.join(tmp, "st7"))
        check("the FBX", [m.fbx_name for m in sets7] == ["Chair.fbx"], sets7)
        check("reported", any("same mesh" in s for s in sk7), sk7)

        b = mf.find_blender()
        if not b:
            print("== Blender not installed: the Blender tests are skipped ==")
        else:
            print("== through Blender: %s ==" % b)
            d8 = os.path.join(tmp, "stl")
            os.makedirs(d8)
            tri = np.array([[0, 0, 0], [100, 0, 0], [0, 100, 0], [0, 0, 100]], np.float32)
            faces = [(0, 2, 1), (0, 1, 3), (0, 3, 2), (1, 2, 3)]
            with open(os.path.join(d8, "Wedge.stl"), "w") as f:
                f.write("solid w\n")
                for a, bb, c in faces:
                    f.write("facet normal 0 0 0\nouter loop\n")
                    for v in (tri[a], tri[bb], tri[c]):
                        f.write("vertex %g %g %g\n" % tuple(v))
                    f.write("endloop\nendfacet\n")
                f.write("endsolid w\n")
            sets8, sk8 = mi.discover([d8], os.path.join(tmp, "st8"))
            check("STL becomes a row", len(sets8) == 1, sk8)
            if sets8:
                m8 = sets8[0]
                check("as an FBX", m8.fbx.endswith(".fbx") and os.path.isfile(m8.fbx), m8.fbx)
                check("source kept for the table", m8.source.endswith("Wedge.stl"), m8.source)
                check("triangle count", "4 triangles" in " ".join(m8.notes), m8.notes)
                check("no textures, no MI", not m8.sets)
                check("not rotated twice", m8.rotation is None)
                check("no up-axis choice", m8.up == "")
            fab = (r"D:/WorkFiles/OG/DownloadedAssets/13438_FAB_Concrete Stairs/"
                   r"13438_FAB_Concrete Stairs/concrete_stairs_uknjfevga_high.usdz")
            if os.path.isfile(fab):
                sets9, sk9 = mi.discover([fab], os.path.join(tmp, "st9"))
                check("FAB usdz: one row", len(sets9) == 1, sk9)
                if sets9:
                    m9 = sets9[0]
                    t9 = m9.sets[0] if m9.sets else None
                    check("10,311 triangles", "10311 triangles" in " ".join(m9.notes), m9.notes)
                    check("one material", t9 is not None and t9.slot ==
                          "Concrete_Stairs_uknjfevga_High", t9 and t9.slot)
                    check("normal green flipped", t9 is not None and t9.flip_green is True,
                          t9 and t9.flip_green)
                    check("colour, normal and packed", t9 is not None and
                          sorted(t9.src.maps) == ["color", "normal", "packed"],
                          t9 and sorted(t9.src.maps))
                    mi.apply_names(sets9, "Props", "KWC", "01")
                    m9.mesh_dir = m9.tex_dir = m9.mi_dir = "/Game/X"
                    probs9 = mi.prepare(sets9, os.path.join(tmp, "st9"))
                    check("prepared", not probs9, probs9)
                    r = np.asarray(Image.open(t9.staged["sro"]))[..., 0]
                    check("not metal", int(r.max()) <= 140, int(r.max()))
            bad = os.path.join(tmp, "bad")
            os.makedirs(bad)
            with open(os.path.join(bad, "broken.ply"), "w") as f:
                f.write("this is not a ply file\n")
            sets10, sk10 = mi.discover([bad], os.path.join(tmp, "st10"))
            check("a broken file is a reason, not a crash",
                  sets10 == [] and any("broken.ply" in s for s in sk10), sk10)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("\n%d passed, %d failed" % (PASS, FAIL))
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
