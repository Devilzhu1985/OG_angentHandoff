"""Mesh Importer GUI - headless smoke test: build the window, drive it, read
the table back. No Unreal, no pixels, no mainloop."""
import os
import shutil
import sys
import tempfile

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import tkinter as tk

import mesh_importer_gui as G

PASS = FAIL = 0


def check(name, cond, got=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("  ok   %s" % name)
    else:
        FAIL += 1
        print("  FAIL %s  got=%r" % (name, got))


def png(path, rgb, size=(32, 32)):
    a = np.zeros((size[1], size[0], 3), np.uint8)
    a[..., 0], a[..., 1], a[..., 2] = rgb
    Image.fromarray(a, "RGB").save(path)


def main():
    tmp = tempfile.mkdtemp(prefix="meshgui_")
    src = os.path.join(tmp, "src")
    os.makedirs(src)
    try:
        with open(os.path.join(src, "CounterKiosk.fbx"), "wb") as f:
            f.write(b"x")
        png(os.path.join(src, "CounterKiosk_D.png"), (120, 120, 120))
        png(os.path.join(src, "CounterKiosk_N.png"), (128, 128, 255))
        png(os.path.join(src, "CounterKiosk_SRO.png"), (30, 140, 235))

        root = tk.Tk()
        prefs = dict(G.PREF_DEFAULTS, staging=os.path.join(tmp, "staging"))
        app = G.App(root, prefs=prefs, persist=False)

        print("== scan ==")
        app.add_sources([src])
        app.scan(block=True)
        rows = app.tree.get_children()
        check("one row", len(rows) == 1, len(rows))
        check("mesh named", app.sets and app.sets[0].mesh ==
              "SM_Props_KWC_CounterKiosk_01", app.sets[0].mesh if app.sets else None)

        print("== where ==")
        app.v_category.set("Kitchen")
        app.v_type.set("Props")
        app.v_number.set("01")
        app.refresh_categories() if app.project else None
        app.rename_all()
        md, td, idir = app.dirs()
        check("mesh dir", md == "/Game/OG2/IMMOArts/Environments/Props/KWC/Kitchen/Mesh", md)
        check("tex dir", td.endswith("/Kitchen/Textures"), td)
        check("mi dir", idir.endswith("/Kitchen/MI"), idir)
        check("mesh name with category",
              app.sets[0].mesh == "SM_Props_Kitchen_CounterKiosk_01", app.sets[0].mesh)
        check("tex base", app.sets[0].sets[0].base ==
              "T_Props_Kitchen_CounterKiosk_01", app.sets[0].sets[0].base)
        check("mi name", app.sets[0].sets[0].mi ==
              "MI_Props_Kitchen_CounterKiosk_01", app.sets[0].sets[0].mi)

        print("== bad root is caught ==")
        app.v_root.set("/Game/Somewhere/Else")
        check("root problem", bool(app.root_problem()), app.root_problem())
        app.v_root.set(G.DEFAULT_ROOT)
        check("good root has no problem", app.root_problem() == "", app.root_problem())

        print("== per-set texture subfolder ==")
        app.v_per_set.set(True)
        app.sync_dirs()
        check("per-set dir", app.sets[0].sets[0].dir.endswith(
            "/Textures/T_Props_Kitchen_CounterKiosk_01"), app.sets[0].sets[0].dir)
        app.v_per_set.set(False)
        app.sync_dirs()

        print("== prepare ==")
        app.prepare(block=True)
        check("manifest written", bool(app.manifest_path) and
              os.path.isfile(app.manifest_path), app.manifest_path)
        import json
        with open(app.manifest_path, encoding="utf-8") as f:
            man = json.load(f)
        check("manifest mesh", man["sets"][0]["mesh"] ==
              "SM_Props_Kitchen_CounterKiosk_01", man["sets"][0]["mesh"])
        check("manifest has 3 maps", len(man["sets"][0]["textures"][0]["files"]) >= 3,
              man["sets"][0]["textures"][0]["files"])

        print("== moved MI parents (TA deleted Props/MT_Props_SimpleVariation) ==")
        old = "/Game/OG2/IMMOArts/Materials/03_MaterialTemplates/Props/MT_Props_SimpleVariation"
        check("old default follows to MT_Props_MS", G.moved_parent(old) == G.DEFAULT_MI_PARENT,
              G.moved_parent(old))
        check("object path form too", G.moved_parent(old + ".MT_Props_SimpleVariation")
              == G.DEFAULT_MI_PARENT)
        check("deleted template dropped",
              G.moved_parent(old.replace("SimpleVariation", "Simple_01")) == "")
        check("unknown parent untouched", G.moved_parent("/Game/X/MT_Mine") == "/Game/X/MT_Mine")
        pp = dict(G.PREF_DEFAULTS, prefs_version=2, mi_parent=old,
                  mi_parents=[old, "/Game/X/MT_Mine", old.replace("SimpleVariation", "Simple_01")])
        G.migrate_prefs(pp)
        check("saved parent migrated", pp["mi_parent"] == G.DEFAULT_MI_PARENT, pp["mi_parent"])
        check("remembered list migrated, own kept, gone dropped",
              pp["mi_parents"] == [G.DEFAULT_MI_PARENT, "/Game/X/MT_Mine"], pp["mi_parents"])
        check("no preset points into the deleted folder",
              not any("/03_MaterialTemplates/Props/MT_Props" in x for x in G.MI_PARENT_PRESETS))

        print("== import params ==")
        p = app.import_params(True)
        check("dry run flag", p["dry_run"] is True)
        check("parent default", p["mi_parent"] == G.DEFAULT_MI_PARENT, p["mi_parent"])
        check("mi root", p["mi_root"].endswith("/Kitchen/MI"), p["mi_root"])
        check("nanite on", p["nanite"] is True)
        check("MetalnessThreshold 0.2", p["mi_scalars"] == {"MetalnessThreshold": 0.2},
              p["mi_scalars"])
        check("scale", p["import_scale"] == 1.0, p["import_scale"])

        print("== rename from the panel ==")
        app.tree.focus(app.tree.get_children()[0])
        app._on_select()
        app.v_sel_mesh.set("SM_Props_Kitchen_Kiosk_09")
        app.v_sel_tex.set("T_Props_Kitchen_Kiosk_09")
        app.v_sel_mi.set("MI_Props_Kitchen_Kiosk_09")
        app.apply_rename()
        check("renamed mesh", app.sets[0].mesh == "SM_Props_Kitchen_Kiosk_09",
              app.sets[0].mesh)
        check("renamed base", app.sets[0].sets[0].base == "T_Props_Kitchen_Kiosk_09")

        print("== remember a new parent ==")
        app.v_mi_parent.set("/Game/OG2/IMMOArts/Materials/03_MaterialTemplates/GenericShaders/"
                            "MT_Props_Simple_Mask")
        app.remember_parent()
        check("parent remembered",
              app.prefs["mi_parents"][0].endswith("MT_Props_Simple_Mask"),
              app.prefs["mi_parents"][0])

        print("== row toggling ==")
        app._tree_click()
        check("row excluded", app.sets[0].sets[0].include is False)
        app._tree_click()
        check("row back on", app.sets[0].sets[0].include is True)

        print("== prefs survive a round trip ==")
        app.collect_prefs()
        check("prefs has root", app.prefs["root"] == G.DEFAULT_ROOT, app.prefs["root"])
        check("prefs has category", app.prefs["category"] == "Kitchen")

        root.destroy()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("\n%d passed, %d failed" % (PASS, FAIL))
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
