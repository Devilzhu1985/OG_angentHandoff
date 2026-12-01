"""[runs INSIDE Unreal] Populate the mesh-decal gym L_MeshDecal_Gym from gym_spec.json.
Per decal: ORIGINAL Decal Actor (original PW MI) on the left, NEW mesh-decal card (SM_MD_* + MI_MD_*) on the right,
same size, plus a text label. Floor decals on a ground plane, wall decals on a wall facing -Y.
SAFETY: refuses unless the current world is `map_path` under sandbox_root (/Game/Developers/<user>/). Deletes only actors tagged
MDGYM before re-spawning. Saves the level with P4 auto-add off (caller still runs p4 revert -k on the sandbox).
params: spec_path, map_path, ground_mi="", card_yaw=0, card_mirror=False, decal_rot=0, save=True
unreal.Rotator positional order is (roll, pitch, yaw)."""
import json

import unreal

TAG = "MDGYM"
CDO = "/Script/UnrealEd.Default__EditorLoadingSavingSettings"
PLANE = "/Engine/BasicShapes/Plane"          # 100 x 100 cm, normal +Z
CUBE = "/Engine/BasicShapes/Cube"            # 100 cm cube
COLS_F, CELL_FX, CELL_FY = 4, 420.0, 300.0   # floor grid
COLS_W, CELL_WX, CELL_WZ = 6, 380.0, 190.0   # wall grid
WALL_Y = -600.0                              # front face of the wall (faces +Y); floor grid is at y >= 0
GAP = 130.0                                  # centre offset of each item from the pair centre


def run(result_file=None, spec_path="", map_path="", ground_mi="", card_yaw=0.0, card_mirror=False,
        decal_rot=0.0, wall_decal_rot=90.0, wall_card_roll=90.0, save=True, sandbox_root="", **_):
    sandbox_root = (sandbox_root or "/Game/Developers/hongczhu/").rstrip("/") + "/"
    if not sandbox_root.startswith("/Game/Developers/"):
        raise ValueError("sandbox_root must be under /Game/Developers/")
    out = {"ok": False, "lines": [], "spawned": 0, "missing": []}
    log = out["lines"].append
    ues = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)
    world = ues.get_editor_world()
    cur = world.get_outermost().get_name()
    if cur != map_path.split(".")[0] or not cur.startswith(sandbox_root):
        log("REFUSED: current world %s" % cur)
        json.dump(out, open(result_file, "w"))
        return out
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    eal = unreal.EditorAssetLibrary
    for a in eas.get_all_level_actors():
        if TAG in [str(t) for t in a.tags]:
            eas.destroy_actor(a)
    spec = json.load(open(spec_path, encoding="utf-8"))
    floor = [s for s in spec if s["surface"] == "floor"]
    wall = [s for s in spec if s["surface"] == "wall"]

    def tag(a, label):
        a.set_actor_label(label)
        a.tags = [TAG]
        a.set_folder_path("MDGYM")
        return a

    def mesh_actor(mesh, loc, rot, scale, mi=None, label=""):
        a = eas.spawn_actor_from_object(eal.load_asset(mesh), loc, rot)
        a.set_actor_scale3d(scale)
        if mi:
            a.static_mesh_component.set_material(0, mi)
        return tag(a, label)

    def text(s, loc, rot, size=14.0, color=(0, 0, 0)):
        t = eas.spawn_actor_from_class(unreal.TextRenderActor, loc, rot)
        c = t.text_render
        c.set_text(s)
        c.set_editor_property("world_size", size)
        c.set_editor_property("text_render_color", unreal.Color(color[0], color[1], color[2], 255))
        c.set_editor_property("horizontal_alignment", unreal.HorizTextAligment.EHTA_CENTER)
        return tag(t, "LBL_" + s.split("\n")[0][:40])

    gmi = eal.load_asset(ground_mi) if ground_mi else None
    # ground under the floor grid (+ margin), wall behind the wall grid
    rows_f = (len(floor) + COLS_F - 1) // COLS_F
    gw, gd = COLS_F * CELL_FX + 400, rows_f * CELL_FY + 400
    mesh_actor(PLANE, unreal.Vector(COLS_F * CELL_FX / 2 - CELL_FX / 2, rows_f * CELL_FY / 2 - CELL_FY / 2, 0),
               unreal.Rotator(0, 0, 0), unreal.Vector(gw / 100, gd / 100, 1), gmi, "GYM_Ground")
    rows_w = (len(wall) + COLS_W - 1) // COLS_W
    ww, wh = COLS_W * CELL_WX + 300, rows_w * CELL_WZ + 200
    mesh_actor(CUBE, unreal.Vector(COLS_W * CELL_WX / 2 - CELL_WX / 2, WALL_Y - 10, wh / 2),
               unreal.Rotator(0, 0, 0), unreal.Vector(ww / 100, 0.2, wh / 100), gmi, "GYM_Wall")

    def place(s, center, on_wall):
        orig, card, mi = eal.load_asset(s["orig_mi"]), eal.load_asset(s["mesh"]), eal.load_asset(s["new_mi"])
        if not (orig and card and mi):
            out["missing"].append(s["name"])
            return
        w, h = s["w_cm"], s["h_cm"]
        short = s["name"][3:]
        if on_wall:
            dl = unreal.Vector(center.x - GAP, WALL_Y, center.z)
            cl = unreal.Vector(center.x + GAP, WALL_Y + 0.3, center.z)
            drot = unreal.Rotator(wall_decal_rot, 0, -90)     # decal +X -> -Y: projects into the wall
            crot = unreal.Rotator(wall_card_roll, 0, card_yaw)   # card normal +Z -> +Y (wall face); +90 verified 2026-11-23
            lbl = unreal.Vector(center.x, WALL_Y + 1, center.z + h / 2 + 22)
            lrot = unreal.Rotator(0, 0, 90)
        else:
            dl = unreal.Vector(center.x - GAP, center.y, 0)
            cl = unreal.Vector(center.x + GAP, center.y, 0.3)
            drot = unreal.Rotator(decal_rot, -90, 0)
            crot = unreal.Rotator(0, 0, card_yaw)
            lbl = unreal.Vector(center.x, center.y - max(w, h) / 2 - 35, 0.5)
            lrot = unreal.Rotator(0, 90, 90)
        d = eas.spawn_actor_from_class(unreal.DecalActor, dl, drot)
        dc = d.decal
        dc.set_decal_material(orig)
        dc.set_editor_property("decal_size", unreal.Vector(20.0, h / 2.0, w / 2.0))   # UE5: half extents; decal Y runs along the card height (floor pitch -90 / wall roll 90), verified 2026-11-23
        tag(d, "ORIG_" + short)
        c = eas.spawn_actor_from_object(card, cl, crot)
        c.static_mesh_component.set_editor_property("cast_shadow", False)
        if card_mirror:
            c.set_actor_scale3d(unreal.Vector(-1, 1, 1))
        tag(c, "CARD_" + short)
        text("%s  [%s]  %d tris\nleft: deferred decal | right: mesh decal" % (short, s["verdict"], s["tris"]),
             lbl, lrot, 11.0)
        out["spawned"] += 1

    for i, s in enumerate(floor):
        place(s, unreal.Vector((i % COLS_F) * CELL_FX, (i // COLS_F) * CELL_FY, 0), False)
    for i, s in enumerate(wall):
        place(s, unreal.Vector((i % COLS_W) * CELL_WX, WALL_Y, wh - 150 - (i // COLS_W) * CELL_WZ), True)
    log("spawned %d pairs, missing %s" % (out["spawned"], out["missing"]))
    if save:
        cdo = unreal.find_object(None, CDO)
        prev = bool(cdo.get_editor_property("bSCCAutoAddNewFiles"))
        cdo.set_editor_property("bSCCAutoAddNewFiles", False)
        try:
            out["saved"] = bool(unreal.EditorLoadingAndSavingUtils.save_current_level())
        finally:
            cdo.set_editor_property("bSCCAutoAddNewFiles", prev)
    out["ok"] = not out["missing"]
    json.dump(out, open(result_file, "w", encoding="utf-8"), indent=1, default=str)
    return out
