"""Tests for mesh_import - discovery, pairing, naming, staging, manifest."""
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

import mesh_import as mi       # noqa: E402

PASS = FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("  ok   %s" % name)
    else:
        FAIL += 1
        print("  FAIL %s  %s" % (name, detail))


def png(path, rgb, size=(64, 64)):
    a = np.zeros((size[1], size[0], 3), np.uint8)
    a[..., 0], a[..., 1], a[..., 2] = rgb
    Image.fromarray(a, "RGB").save(path)
    return path


def build(tmp, name="CounterKiosk", packed="MRA"):
    d = os.path.join(tmp, "src")
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, name + ".fbx"), "wb") as f:
        f.write(b"fake fbx")            # discovery only reads the name
    png(os.path.join(d, "%s_D.png" % name), (120, 120, 120))
    png(os.path.join(d, "%s_N.png" % name), (128, 128, 255))
    png(os.path.join(d, "%s_%s.png" % (name, packed)), (30, 140, 235))
    return d


def run():
    tmp = tempfile.mkdtemp(prefix="meshimp_")
    staging = os.path.join(tmp, "staging")
    try:
        print("== discovery + pairing ==")
        d = build(tmp)
        sets, skipped = mi.discover([d], staging)
        check("one mesh found", len(sets) == 1, sets)
        ms = sets[0]
        check("one texture set matched", len(ms.sets) == 1, ms.sets)
        ts = ms.sets[0]
        check("MRA needs conversion", ts.needs_convert, ts.src.profile)
        check("packed suffix defaults to _SRO", ts.packed_suffix == "_SRO")

        print("== naming ==")
        mi.apply_names(sets, "Props", "Kitchen", "01")
        check("mesh name", ms.mesh == "SM_Props_Kitchen_CounterKiosk_01", ms.mesh)
        check("texture base", ts.base == "T_Props_Kitchen_CounterKiosk_01", ts.base)
        check("mi name", ts.mi == "MI_Props_Kitchen_CounterKiosk_01", ts.mi)

        print("== prepare (foreign set -> packed) ==")
        ms.mesh_dir = "/Game/X/Mesh"
        ms.tex_dir = "/Game/X/Textures"
        ms.mi_dir = "/Game/X/MI"
        problems = mi.prepare(sets, staging, color_suffix="D")
        check("no problems", not problems, problems)
        for role in ("color", "normal", "sro"):
            check("staged %s" % role, role in ts.staged and
                  os.path.isfile(ts.staged[role]), ts.staged)
        check("packed is named _SRO",
              os.path.basename(ts.staged["sro"]).endswith("_SRO.png"),
              ts.staged.get("sro"))
        check("no problem reported", mi.problem(ms, ms.tex_dir, ms.mi_dir) == "",
              mi.problem(ms, ms.tex_dir, ms.mi_dir))

        print("== manifest ==")
        mpath = os.path.join(staging, "manifest.json")
        mi.write_manifest(sets, {"root": "/Game/X"}, mpath)
        import json
        with open(mpath, encoding="utf-8") as f:
            man = json.load(f)
        check("one set in manifest", len(man["sets"]) == 1)
        e = man["sets"][0]
        check("manifest mesh", e["mesh"] == ms.mesh, e["mesh"])
        check("manifest has fbx", os.path.isfile(e["fbx"]))
        check("manifest texture dir", e["textures"][0]["dir"] == "/Game/X/Textures")
        check("manifest mi", e["mi"][0]["name"] == ts.mi)

        print("== already-packed set keeps its name and is copied, not converted ==")
        tmp2 = tempfile.mkdtemp(prefix="meshimp2_")
        d2 = build(tmp2, name="Bench", packed="SRO")
        sets2, _ = mi.discover([d2], staging)
        ts2 = sets2[0].sets[0]
        check("SRO needs no conversion", not ts2.needs_convert, ts2.src.profile)
        check("keeps _SRO", ts2.packed_suffix == "_SRO", ts2.packed_suffix)
        mi.apply_names(sets2, "Props", "Outdoor", "02")
        for s in sets2:
            s.mesh_dir, s.tex_dir, s.mi_dir = "/Game/X/Mesh", "/Game/X/Textures", "/Game/X/MI"
        mi.prepare(sets2, staging)
        check("copied D", "color" in ts2.staged and os.path.isfile(ts2.staged["color"]))
        check("copied packed", ts2.staged.get("sro", "").endswith("_SRO.png"),
              ts2.staged)

        print("== zip input ==")
        zp = os.path.join(tmp, "pack.zip")
        with zipfile.ZipFile(zp, "w") as z:
            for root, _dirs, files in os.walk(d):
                for fn in files:
                    p = os.path.join(root, fn)
                    z.write(p, os.path.relpath(p, d))
        sets3, skipped3 = mi.discover([zp], staging)
        check("zip gives one mesh", len(sets3) == 1, skipped3)
        check("zip textures matched", len(sets3[0].sets) == 1, skipped3)

        print("== multi-slot: two texture sets, one mesh ==")
        tmp3 = tempfile.mkdtemp(prefix="meshimp3_")
        d3 = os.path.join(tmp3, "src")
        os.makedirs(d3)
        with open(os.path.join(d3, "Kiosk.fbx"), "wb") as f:
            f.write(b"x")
        for suf in ("A", "B"):
            png(os.path.join(d3, "Kiosk_%s_D.png" % suf), (110, 110, 110))
            png(os.path.join(d3, "Kiosk_%s_N.png" % suf), (128, 128, 255))
            png(os.path.join(d3, "Kiosk_%s_SRO.png" % suf), (30, 140, 235))
        sets4, _ = mi.discover([d3], staging)
        check("one mesh", len(sets4) == 1, sets4)
        check("two texture sets on it", len(sets4[0].sets) == 2, sets4[0].sets)
        mi.apply_names(sets4, "Props", "Kitchen", "01")
        names = [t.base for t in sets4[0].sets]
        check("bases are distinct", len(set(names)) == 2, names)

        print("== naming edge cases ==")
        check("SM_ stripped once",
              mi.suggest_mesh_name("SM_Bowl", "Props", "Kitchen", "01")
              == "SM_Props_Kitchen_Bowl_01")
        check("existing number kept",
              mi.suggest_mesh_name("Chopsticks_02", "Props", "Kitchen", "01")
              == "SM_Props_Kitchen_Chopsticks_02")
        check("no category",
              mi.suggest_mesh_name("Bench", "Props", "", "")
              == "SM_Props_Bench")
        check("type token from root",
              mi.type_token_for("/Game/OG2/IMMOArts/Environments/Building/HK")
              == "Buildings")
        check("derive base", mi.derive_tex_base("SM_Props_A_B_01") == "T_Props_A_B_01")
        check("derive mi", mi.derive_mi_name("T_Props_A_B_01") == "MI_Props_A_B_01")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        shutil.rmtree(tmp2, ignore_errors=True) if 'tmp2' in dir() else None
        shutil.rmtree(tmp3, ignore_errors=True) if 'tmp3' in dir() else None
    print("\n%d passed, %d failed" % (PASS, FAIL))
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(run())
