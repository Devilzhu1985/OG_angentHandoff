"""[runs INSIDE Unreal] Populate the emissive review map from review_layout.json.

SAFETY: refuses to spawn anything unless the CURRENT editor world is exactly
`map_path` (the dev-sandbox review level). Re-running first deletes the actors it
spawned before (tag 'EmissiveReview'). Originals are only referenced, never edited.
dry_run=True: load meshes + compute layout only, spawn nothing (safe in any world).

params: layout_path, map_path, dry_run=False, row_width=6000, save=True
"""
import json
import re
import unreal

TAG = "EmissiveReview"
_CDO = "/Script/UnrealEd.Default__EditorLoadingSavingSettings"
_AUTO = "bSCCAutoAddNewFiles"
ORDER = ["A", "B", "C", "D", "X", "V", "OK!", "OK", "OKW", "OFF"]


def _vec(s, default=(100.0, 100.0, 100.0)):
    nums = re.findall(r"[xyz]:\s*(-?[\d.]+)", str(s))
    return [float(n) for n in nums] if len(nums) == 3 else list(default)


def _short(p):
    return (p or "").split(".")[0].rsplit("/", 1)[-1]


def plan(layout, row_width):
    """-> list of placements with location + bounds, grouped in rows along -X."""
    places, x, lines = [], 0.0, []
    by_g = {}
    for it in layout:
        by_g.setdefault(it["group"], []).append(it)
    for g in ORDER:
        items = by_g.get(g, [])
        if not items:
            continue
        places.append({"kind": "header", "group": g, "text": "%s  (%d objects)" % (items[0]["group_desc"], len(items)),
                       "loc": [x + 200, -400, 300]})
        y, row_depth = 0.0, 0.0
        for it in items:
            if it.get("mesh") and "SkeletalMesh" not in it["comp_class"]:
                sm = unreal.EditorAssetLibrary.load_asset(it["mesh"])
                if not isinstance(sm, unreal.StaticMesh):
                    lines.append("skip %s: mesh not loaded" % it["id"])
                    continue
                b = sm.get_bounds()
                o, e, r = b.origin, b.box_extent, b.sphere_radius
                cell = max(250.0, 2.0 * r * 1.1)
                kind = "mesh"
                extra = {"origin": [o.x, o.y, o.z], "extent": [e.x, e.y, e.z], "radius": r}
            elif it["comp_class"] == "DecalComponent":
                ds = _vec(it.get("decal_size"))
                cell = max(250.0, 2.2 * max(ds[1], ds[2]))
                kind = "decal"
                extra = {"decal_size": ds}
            else:
                lines.append("skip %s: %s" % (it["id"], it["comp_class"]))
                continue
            pair = bool(it.get("mats_conv"))
            width = cell * 2 if pair else cell
            if y > 0 and y + width > row_width:
                x -= row_depth + 250
                y, row_depth = 0.0, 0.0
            cx, cy = x - cell / 2.0, y + cell / 2.0
            p = dict(it, kind=kind, cell=cell, center=[cx, cy], pair=pair, **extra)
            places.append(p)
            y += width
            row_depth = max(row_depth, cell)
        x -= row_depth + 900          # gap between groups
    return places, lines


def run(result_file=None, layout_path="", map_path="", dry_run=False, row_width=6000.0, save=True, **_):
    out = {"ok": False, "lines": [], "assets": [], "unexpected_add": []}
    log = out["lines"].append
    layout = json.load(open(layout_path, encoding="utf-8"))
    places, plines = plan(layout, float(row_width))
    out["lines"] += plines
    out["n_places"] = sum(1 for p in places if p["kind"] != "header")
    ues = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)
    world = ues.get_editor_world()
    out["world"] = world.get_path_name()
    if dry_run:
        out["ok"] = True
        xs = [p["center"][0] for p in places if "center" in p]
        out["extent_x"] = [min(xs), max(xs)] if xs else None
        out["biggest"] = sorted([(round(p["radius"]), p["id"], _short(p["mesh"])) for p in places if p["kind"] == "mesh"])[-8:]
        log("dry run: %d placements planned, nothing spawned" % out["n_places"])
        if result_file:
            json.dump(out, open(result_file, "w", encoding="utf-8"), default=str)
        return out

    if world.get_outermost().get_name() != map_path.split(".")[0]:
        log("REFUSED: current world is %s, expected %s. Open the review map first." % (out["world"], map_path))
        if result_file:
            json.dump(out, open(result_file, "w", encoding="utf-8"), default=str)
        return out

    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    old = [a for a in eas.get_all_level_actors() if TAG in [str(t) for t in a.tags]]
    for a in old:
        eas.destroy_actor(a)
    log("removed %d previous review actors" % len(old))

    def tag(a, label, folder, extra=None):
        a.set_actor_label(label)
        a.set_folder_path(folder)
        a.tags = [TAG] + ([extra] if extra else [])

    def label(text, loc, size=14.0, color=None):
        t = eas.spawn_actor_from_class(unreal.TextRenderActor, unreal.Vector(*loc), unreal.Rotator(0, 0, 0))
        c = t.text_render
        c.set_text(text)
        c.set_world_size(size)
        c.set_horizontal_alignment(unreal.HorizTextAligment.EHTA_LEFT)
        if color:
            c.set_text_render_color(unreal.Color(*color))
        return t

    # lighting/exposure: NOT spawned here. Run setup_review_env.py first (one sun, atmosphere,
    # height fog, sky light, one PPV). Use night=True for emissive reviews.
    plane = unreal.EditorAssetLibrary.load_asset("/Engine/BasicShapes/Plane")

    n = 0
    manifest = []
    for p in places:
        if p["kind"] == "header":
            t = label(p["text"], p["loc"], 60.0, (255, 210, 120, 255))
            tag(t, "Header_%s" % p["group"], "Emissive/%s" % p["group"])
            continue
        cx, cy = p["center"]
        folder = "Emissive/%s" % p["group"]
        name = _short(p.get("mesh")) if p["kind"] == "mesh" else "Decal"
        def spawn(mats, cx, cy, suffix, mesh_path=None):
            if p["kind"] == "mesh":
                o, e = p["origin"], p["extent"]
                loc = unreal.Vector(cx - o[0], cy - o[1], -(o[2] - e[2]))
                sm = unreal.EditorAssetLibrary.load_asset(mesh_path or p["mesh"])
                a = eas.spawn_actor_from_object(sm, loc, unreal.Rotator(0, 0, 0))
                comp = a.static_mesh_component
                for i, mp in enumerate(mats):
                    if not mp:
                        continue
                    cur = sm.get_material(i)
                    if cur is None or cur.get_path_name() != mp:
                        mat = unreal.EditorAssetLibrary.load_asset(mp)
                        if mat:
                            comp.set_material(i, mat)
                        else:
                            log("%s slot %d: could not load %s" % (p["id"], i, mp))
            else:
                fl = eas.spawn_actor_from_object(plane, unreal.Vector(cx, cy, 0), unreal.Rotator(0, 0, 0))
                fl.set_actor_scale3d(unreal.Vector(p["cell"] / 100.0, p["cell"] / 100.0, 1))
                tag(fl, "%s%s_floor" % (p["id"], suffix), folder, p["id"])
                a = eas.spawn_actor_from_class(unreal.DecalActor, unreal.Vector(cx, cy, 0), unreal.Rotator(-90, 0, 0))
                a.decal.set_editor_property("decal_size", unreal.Vector(*p["decal_size"]))
                a.set_decal_material(unreal.EditorAssetLibrary.load_asset(mats[0]))
            tag(a, "%s%s_%s" % (p["id"], suffix, name), folder, p["id"])
            return a

        WHITE, GREEN, YELLOW = (235, 235, 235, 255), (120, 255, 140, 255), (255, 220, 60, 255)
        a = spawn(p["mats"], cx, cy, "_ORIG" if p.get("pair") else "")
        head = "%s [%s] %s  x%d" % (p["id"], p["group"], name, p["count"])
        txt = "%s<br>%s<br>%s" % (head + ("   ORIGINAL" if p.get("pair") else ""), " | ".join(p["emissive"]), p.get("note", ""))
        t = label(txt, (cx + p["cell"] / 2.0 - 10, cy - p["cell"] / 2.0 + 10, 10), 10.0, WHITE)
        tag(t, "%s_label" % p["id"], folder + "/labels", p["id"])
        conv_actor = None
        if p.get("pair"):
            ccy = cy + p["cell"]
            conv_actor = spawn(p["mats_conv"], cx, ccy, "_CONV", p.get("mesh_conv"))   # mesh_conv: mesh A/B
            infos = p.get("conv_info") or []
            flagged = any(i["flags"] for i in infos)
            lines = ["%s   CONVERTED -> %s" % (head, p.get("conv_target") or "M_Emissive_Lit_Simple")]
            for i in infos:
                if i.get("text"):           # non-emissive recipes: free-text summary per slot
                    lines.append(i["text"])
                elif i.get("merged_into"):
                    lines.append("%s: %s -> MERGED into %s (cat %d I %g)" % (i["slot_mi"], i["old"], i["merged_into"],
                                                                         i["keep_cat"], i["keep_I"]))
                else:
                    lines.append("%s: %s -> cat %d  I %g%s" % (i["slot_mi"], i["old"], i["cat"], i["I"],
                                                           "  OFF" if not i["switch"] else ""))
                if i["flags"]:
                    lines.append("  ! " + ", ".join(i["flags"]))
            t2 = label("<br>".join(lines), (cx + p["cell"] / 2.0 - 10, ccy - p["cell"] / 2.0 + 10, 10), 10.0,
                       YELLOW if flagged else GREEN)
            tag(t2, "%s_label_conv" % p["id"], folder + "/labels", p["id"])
        manifest.append({"id": p["id"], "group": p["group"], "actor": a.get_actor_label(),
                         "actor_conv": conv_actor.get_actor_label() if conv_actor else None,
                         "mesh": p.get("mesh"), "mats": p["mats"], "mats_conv": p.get("mats_conv"),
                         "emissive": p["emissive"], "cell": p["cell"], "center": p["center"],
                         "origin": p.get("origin"), "extent": p.get("extent"), "radius": p.get("radius"),
                         "kind": p["kind"], "conv_info": p.get("conv_info")})
        n += 1
    log("spawned %d review objects" % n)
    out["manifest"] = manifest

    if save:
        cdo = unreal.find_object(None, _CDO)
        prev = bool(cdo.get_editor_property(_AUTO))
        cdo.set_editor_property(_AUTO, False)
        try:
            ok = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).save_current_level()
            log("saved level: %s" % ok)
        finally:
            cdo.set_editor_property(_AUTO, prev)
    out["ok"] = True
    if result_file:
        json.dump(out, open(result_file, "w", encoding="utf-8"), default=str)
    return out
