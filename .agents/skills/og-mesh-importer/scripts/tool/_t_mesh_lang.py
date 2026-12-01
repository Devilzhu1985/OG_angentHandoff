"""Row selection, language and default-path behaviour of the Mesh Importer GUI."""
import json
import os
import re
import shutil
import string
import sys
import tempfile
import types

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import tkinter as tk

import mesh_i18n
import mesh_importer_gui as G
import mesh_import as mi
import mro_packer as mp

PASS = FAIL = 0
KWC = "/Game/OG2/IMMOArts/Environments/Props/KWC"


def check(name, cond, got=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("  ok   %s" % name)
    else:
        FAIL += 1
        print("  FAIL %s  got=%r" % (name, got))


def png(path, rgb):
    a = np.zeros((32, 32, 3), np.uint8)
    a[...] = rgb
    Image.fromarray(a, "RGB").save(path)


def drop(folder, name, sets=("",)):
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, name + ".fbx"), "wb") as f:
        f.write(b"x")
    for s in sets:
        b = "%s%s" % (name, s)
        png(os.path.join(folder, b + "_D.png"), (120, 120, 120))
        png(os.path.join(folder, b + "_N.png"), (128, 128, 255))
        png(os.path.join(folder, b + "_SRO.png"), (30, 140, 235))


def fields(key):
    return {f[1] for f in string.Formatter().parse(key) if f[1]}


def fake_project(content):
    p = types.SimpleNamespace(content_dir=content, uproject="x.uproject", name="x", ok=True,
                              problems=[], engine_root="", engine_dir=None)
    return p


def main():
    try:                       # the same pixels Hong's screenshots are in
        from ctypes import windll
        windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    tmp = tempfile.mkdtemp(prefix="meshlang_")
    real_prefs = G._prefs_file()
    before = open(real_prefs, "rb").read() if os.path.isfile(real_prefs) else None
    try:
        print("== catalogue ==")
        src = open(os.path.join(HERE, "mesh_importer_gui.py"), encoding="utf-8").read()
        keys = set()
        for m in re.finditer(r'\bt\(\s*((?:"(?:[^"\\]|\\.)*"\s*)+)', src):
            keys.add(eval("(" + m.group(1) + ")"))
        for m in re.finditer(r'_busy\((?:True|False), "((?:[^"\\]|\\.)*)"', src):
            keys.add(m.group(1))
        for m in re.finditer(r'_busy\(True, "([^"]+)" if dry else "([^"]+)"\)', src):
            keys.update(m.groups())
        for m in re.finditer(r'(?<!put)\(\("(\w[^"]*)", self\.', src):
            keys.add(m.group(1))
        for k in ("= mesh", "up", "{axis}-up", "via Blender", "Other (needs Blender)",
                  "mesh", "tex", "MI", "type", "no.", "packed", "colour", "source", "state", "maps",
                  "mesh  (SM_)", "textures", "instance", "Zip/Mesh...", "Clear",
                  "assign to slots", "combine", "collision", "lightmap UVs", "Nanite", "p4 add"):
            keys.add(k)
        keys.discard("")
        keys -= {"SM_", "T_", "MI_"}          # asset prefixes, never translated
        missing = sorted(k for k in keys if k not in mesh_i18n.ZH)
        check("%d strings all translated" % len(keys), not missing, missing)
        bad = [k for k, v in mesh_i18n.ZH.items() if fields(k) != fields(v)]
        check("placeholders match", not bad, bad)

        print("== messages from outside the window ==")
        mp.set_lang("zh")
        tl = mesh_i18n.tr_line
        check("skip reason", "匹配" in tl("Brick: no mesh name matches 'Brick'"),
              tl("Brick: no mesh name matches 'Brick'"))
        check("indent kept, name kept",
              tl("    created T_A_D 4096x4096   [p4: not tracked]").startswith("    已创建 T_A_D"),
              tl("    created T_A_D 4096x4096   [p4: not tracked]"))
        check("unknown line passes through", tl("whatever else") == "whatever else")
        mp.set_lang("en")
        check("English untouched", tl("no colour map") == "no colour map")

        print("== language follows the system, and the choice sticks ==")
        real = mp.detect_system_lang
        try:
            mp.detect_system_lang = lambda: "zh"
            root = tk.Tk()
            app = G.App(root, prefs=dict(G.PREF_DEFAULTS, staging=os.path.join(tmp, "st")),
                        persist=False)
            check("Chinese system: starts in Chinese", mp.get_lang() == "zh", mp.get_lang())
            check("status in Chinese", app.v_status.get() == "就绪", app.v_status.get())
            root.destroy()
            mp.detect_system_lang = lambda: "en"
            root = tk.Tk()
            app = G.App(root, prefs=dict(G.PREF_DEFAULTS, staging=os.path.join(tmp, "st")),
                        persist=False)
            check("English system: starts in English", mp.get_lang() == "en", mp.get_lang())
            check("default is auto", app.prefs["lang"] == "auto")
        finally:
            mp.detect_system_lang = real

        print("== selection ==")
        d = os.path.join(tmp, "drop")
        drop(d, "Stairs_High")
        drop(d, "Stairs_Raw")
        drop(d, "Kiosk", ("_A", "_B"))
        app.add_sources([d])
        app.scan(block=True)
        rows = app.tree.get_children()
        check("four rows", len(rows) == 4, len(rows))
        check("all ticked to start", all(app.tree.set(r, "run") == G.CHECK_ON for r in rows))
        check("default names use KWC", app.sets[0].mesh.startswith("SM_Props_KWC_"),
              app.sets[0].mesh)
        check("count reads back", app.v_count.get().startswith("4 of 4"), app.v_count.get())

        by = {m.fbx_name: m for m in app.sets}
        raw = by["Stairs_Raw.fbx"]
        iid = next(i for i, r in app.rows.items() if r[0] is raw)
        app.tree.focus(iid)
        app._tree_click()
        check("unticked in the table", app.tree.set(
            next(i for i, r in app.rows.items() if r[0] is raw), "run") == G.CHECK_OFF)
        app.sync_dirs()
        app.prepare(block=True)
        man = json.load(open(app.manifest_path, encoding="utf-8"))
        names = [s["mesh"] for s in man["sets"]]
        check("unticked mesh is not imported", raw.mesh not in names, names)
        check("the others are", len(names) == 2, names)
        check("confirm text leaves it out",
              not any(raw.mesh in l for l in mi.summary_lines(app.sets)))
        staged = os.path.join(app.v_staging.get(), raw.sets[0].key)
        check("unticked set is not converted or copied", not os.path.exists(staged), staged)

        kiosk = by["Kiosk.fbx"]
        kiosk.sets[0].include = False
        man2 = mi.manifest(app.sets, {})
        e = next(s for s in man2["sets"] if s["mesh"] == kiosk.mesh)
        check("one of two sets: the mesh stays, one MI", len(e["mi"]) == 1, e["mi"])
        check("the set keeps its slot position", e["mi"][0]["index"] == 1, e["mi"])
        kiosk.sets[1].include = False
        check("none of its sets: the mesh goes too", not kiosk.active)

        print("== All / None / heading box ==")
        app.set_all(False)
        check("None", not any(m.active for m in app.sets))
        asked = []
        G.messagebox.showinfo = lambda *a, **k: asked.append(a)
        app.project = fake_project(os.path.join(tmp, "Content"))
        app.run_ue(True, block=True)
        check("nothing ticked says so", any("least one" in str(a) for a in asked), asked)
        app.set_all(True)
        check("All", all(m.active for m in app.sets))
        app.toggle_all()
        check("heading box clears when all are on", not any(m.active for m in app.sets))
        app.toggle_all()
        check("and fills again", all(m.active for m in app.sets))

        print("== a rescan keeps ticks and hand-typed names ==")
        raw.sets[0].include = False
        iid = next(i for i, r in app.rows.items() if r[0] is by["Stairs_High.fbx"])
        app.tree.focus(iid)
        app._on_select()
        app.v_sel_mesh.set("SM_Props_KWC_MyStairs_09")
        app.apply_rename()
        d2 = os.path.join(tmp, "drop2")
        drop(d2, "Extra")
        app.add_sources([d2])
        app.scan(block=True)
        by = {m.fbx_name: m for m in app.sets}
        check("tick kept", by["Stairs_Raw.fbx"].sets[0].include is False)
        check("name kept", by["Stairs_High.fbx"].mesh == "SM_Props_KWC_MyStairs_09",
              by["Stairs_High.fbx"].mesh)
        check("new file ticked", by["Extra.fbx"].sets[0].include is True)

        print("== default path, categories ==")
        check("default root", G.DEFAULT_ROOT == KWC, G.DEFAULT_ROOT)
        content = os.path.join(tmp, "Content")
        rel = os.path.join(content, "OG2", "IMMOArts", "Environments", "Props", "KWC")
        for sub in ("BP", "MI", "Mesh", "Prefabs", "Textures", "Food"):
            os.makedirs(os.path.join(rel, sub))
            open(os.path.join(rel, sub, "a.uasset"), "w").close()
        app.project = fake_project(content)
        app.v_root.set(KWC)
        app.v_category.set("")
        app.refresh_categories()
        check("asset-kind folders aren't categories",
              list(app.cat_combo.cget("values"))[1:] == ["Food"], app.cat_combo.cget("values"))
        check("no category is chosen for you", app.category() == "", app.category())
        md, td, idir = app.dirs()
        check("lands in KWC/Mesh", md == KWC + "/Mesh", md)
        check("textures", td == KWC + "/Textures", td)
        check("MI", idir == KWC + "/MI", idir)
        app.v_category.set("Mesh")
        check("typing Mesh as a category is refused", bool(app.root_problem()), app.root_problem())
        app.v_category.set("Food")
        app._where_changed()
        check("names follow the category", by["Extra.fbx"].mesh == "SM_Props_Food_Extra_01",
              by["Extra.fbx"].mesh)
        check("hand-typed name doesn't", by["Stairs_High.fbx"].mesh == "SM_Props_KWC_MyStairs_09")
        app.rename_all()
        check("Reset names clears it", by["Stairs_High.fbx"].mesh.startswith("SM_Props_Food_"),
              by["Stairs_High.fbx"].mesh)
        app.v_category.set(mesh_i18n.ZH[G.NO_CATEGORY])
        check("Chinese no-category label is no category", app.category() == "")
        app.v_category.set("")
        app._where_changed()

        print("== old prefs move to the new default ==")
        pf = os.path.join(tmp, "prefs.json")
        with open(pf, "w", encoding="utf-8") as f:
            json.dump({"root": G.OLD_DEFAULT_ROOT, "category": "Mesh",
                       "roots": [G.OLD_DEFAULT_ROOT],
                       "staging": r"C:\Temp\meshgui_x\staging", "nanite": False}, f)
        keep = G._prefs_file
        G._prefs_file = lambda: pf
        try:
            p = G.load_prefs()
            check("root moved to KWC", p["root"] == KWC, p["root"])
            check("the Mesh category is gone", p["category"] == "", p["category"])
            check("KWC first, Common still offered", p["roots"][0] == KWC and
                  G.OLD_DEFAULT_ROOT in p["roots"], p["roots"])
            check("test folder dropped from staging", "meshgui_" not in p["staging"])
            check("other settings kept", p["nanite"] is False)
            p2 = dict(p, root="/Game/Developers/hongczhu/Stuff", prefs_version=1)
            with open(pf, "w", encoding="utf-8") as f:
                json.dump(p2, f)
            check("a root you chose stays", G.load_prefs()["root"].endswith("Stuff"))
            with open(pf, "w", encoding="utf-8") as f:
                json.dump(dict(p, root=G.OLD_DEFAULT_ROOT), f)
            check("after migrating, Common can be picked again",
                  G.load_prefs()["root"] == G.OLD_DEFAULT_ROOT)
        finally:
            G._prefs_file = keep

        print("== switching language live ==")
        app.v_type.set("Props")
        app.say("no colour map", "warn")
        rows_before = len(app.tree.get_children())
        ticks = sum(1 for r in app.tree.get_children() if app.tree.set(r, "run") == G.CHECK_ON)
        srcs = app.src_list.size()
        app.set_language("zh")
        check("language changed", mp.get_lang() == "zh")
        check("table survives", len(app.tree.get_children()) == rows_before)
        check("ticks survive", ticks == sum(1 for r in app.tree.get_children()
                                            if app.tree.set(r, "run") == G.CHECK_ON))
        check("sources survive", app.src_list.size() == srcs)
        check("headings translated", app.tree.heading("state", "text") == "状态",
              app.tree.heading("state", "text"))
        check("log redrawn in Chinese", "缺颜色图" in app.log.get("1.0", "end"))
        check("project path untouched", "project" not in app.v_status.get())
        check("heading box still there", app.tree.heading("run", "text") == G.CHECK_ON)
        check("drag and drop still bound", app.src_list.winfo_exists())
        app.set_language("en")
        check("back to English", app.tree.heading("state", "text") == "state")
        check("log back in English", "no colour map" in app.log.get("1.0", "end"))
        app.set_language("auto")
        check("auto resolves", mp.get_lang() in ("en", "zh"))
        app.busy = True
        app.prefs["lang"] = "en"
        app.set_language("zh")
        check("refused while busy", app.prefs["lang"] == "en")
        app.busy = False

        print("== OBJ up axis ==")
        d9 = os.path.join(tmp, "objdrop")
        os.makedirs(d9)
        with open(os.path.join(d9, "Rock.obj"), "w") as f:
            f.write("v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n")
        png(os.path.join(d9, "Rock_D.png"), (100, 100, 100))
        app.clear_sources()
        app.add_sources([d9])
        app.scan(block=True)
        iid = app.tree.get_children()[0]
        app.tree.focus(iid)
        app._on_select()
        check("up box shown for an OBJ", app.up_combo.winfo_manager() == "grid")
        check("Y by default", app.v_up.get() == "Y")
        check("table says so", "Y" in app.tree.set(iid, "state"), app.tree.set(iid, "state"))
        app.v_up.set("Z")
        app._up_picked()
        check("switched to Z", app.sets[0].up == "Z" and app.sets[0].rotation is None)
        check("table follows", "Z" in app.tree.set(app.tree.get_children()[0], "state"))
        app._show_up(None)
        check("hidden for other rows", app.up_combo.winfo_manager() == "")

        p = app.collect_prefs()
        check("language saved", "lang" in p)
        check("category saved plain", p["category"] == "", p["category"])
        root.destroy()

        print("== everything fits Hong's window, in both languages ==")
        for code in ("en", "zh"):
            r2 = tk.Tk()
            a2 = G.App(r2, prefs=dict(G.PREF_DEFAULTS, lang=code, geometry="1080x750+0+0",
                                      staging=os.path.join(tmp, "fit")), persist=False)
            d3 = os.path.join(tmp, "fit_src")
            drop(d3, "One")
            drop(d3, "Two")
            drop(d3, "Three")
            a2.add_sources([d3])
            a2.scan(block=True)
            r2.update()
            h, w = r2.winfo_height(), r2.winfo_width()
            top, left = r2.winfo_rooty(), r2.winfo_rootx()
            b = a2.btn_import
            bottom = b.winfo_rooty() - top + b.winfo_height()
            check(code + ": Import button inside the window", bottom <= h, (bottom, h))
            s2 = a2.btn_scan
            right = s2.winfo_rootx() - left + s2.winfo_width()
            lim = s2.master.master.winfo_rootx() - left + s2.master.master.winfo_width()
            check(code + ": Scan button inside its card", right <= lim, (right, lim))
            need = sum(1 for i in a2.tree.get_children() if a2.tree.bbox(i))
            check(code + ": three rows showing", need >= 3, need)
            lang = a2.lang_combo
            check(code + ": language box inside the window",
                  lang.winfo_rootx() - left + lang.winfo_width() <= w)
            check(code + ": log has room",
                  a2.log.winfo_height() >= 2 * 14, a2.log.winfo_height())
            r2.destroy()
        mp.set_lang("en")

        print("== prefs ==")
        after = open(real_prefs, "rb").read() if os.path.isfile(real_prefs) else None
        check("the real prefs file wasn't touched", before == after)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("\n%d passed, %d failed" % (PASS, FAIL))
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
