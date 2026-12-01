"""[runs INSIDE Unreal] Capture the mesh-decal gym: one orthographic shot per pair (ORIG decal left, CARD right),
floor pairs from above, wall pairs from the front, full scene (decals need their receiving surface), fixed manual
exposure. Optional overview shots. Saves nothing; spawns one temporary SceneCapture2D and deletes it.
SAFETY: refuses unless the current world is `map_path`.
params: map_path, out_dir, names=None (short names, default all), res_x=1024, res_y=512, bias=0.0, overview=False"""
import json
import math
import os

import unreal

TAG = "MDGYM"


def run(result_file=None, map_path="", out_dir="", names=None, res_x=1024, res_y=512, bias=0.0, overview=False, **_):
    out = {"ok": False, "lines": [], "shots": []}
    log = out["lines"].append
    world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    if world.get_outermost().get_name() != map_path.split(".")[0]:
        log("REFUSED: current world %s" % world.get_path_name())
        json.dump(out, open(result_file, "w"))
        return out
    os.makedirs(out_dir, exist_ok=True)
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    acts = {a.get_actor_label(): a for a in eas.get_all_level_actors() if TAG in [str(t) for t in a.tags]}
    shorts = sorted(l[5:] for l in acts if l.startswith("CARD_"))
    if names:
        shorts = [s for s in shorts if s in names]
    rt = unreal.RenderingLibrary.create_render_target2d(world, int(res_x), int(res_y),
                                                        unreal.TextureRenderTargetFormat.RTF_RGBA8)
    cap = eas.spawn_actor_from_class(unreal.SceneCapture2D, unreal.Vector(0, 0, 0), unreal.Rotator(0, 0, 0))
    cap.set_actor_label("_TMP_GymCapture")
    c = cap.capture_component2d
    c.set_editor_property("texture_target", rt)
    c.set_editor_property("capture_source", unreal.SceneCaptureSource.SCS_FINAL_COLOR_LDR)
    c.set_editor_property("capture_every_frame", False)
    c.set_editor_property("capture_on_movement", False)
    c.set_editor_property("projection_type", unreal.CameraProjectionMode.ORTHOGRAPHIC)
    pp = c.get_editor_property("post_process_settings")
    for k, v in (("override_auto_exposure_method", True), ("auto_exposure_method", unreal.AutoExposureMethod.AEM_MANUAL),
                 ("override_auto_exposure_bias", True), ("auto_exposure_bias", float(bias)),
                 ("override_auto_exposure_apply_physical_camera_exposure", True),
                 ("auto_exposure_apply_physical_camera_exposure", False)):
        try:
            pp.set_editor_property(k, v)
        except Exception as e:
            log("pp %s: %s" % (k, e))
    c.set_editor_property("post_process_settings", pp)
    c.set_editor_property("post_process_blend_weight", 1.0)

    def shoot(center, wall, width, fname):
        if wall:   # camera in front of the wall (+Y side) looking -Y
            cap.set_actor_location_and_rotation(unreal.Vector(center.x, center.y + 400, center.z),
                                                unreal.Rotator(0, 0, -90), False, False)
        else:      # camera above looking down (yaw -90: +X = image right, -Y = image top, where the label lies)
            cap.set_actor_location_and_rotation(unreal.Vector(center.x, center.y - 45, center.z + 600),
                                                unreal.Rotator(0, -90, -90), False, False)
        c.set_editor_property("ortho_width", float(width))
        c.capture_scene()
        c.capture_scene()
        unreal.RenderingLibrary.export_render_target(world, rt, out_dir, fname)
        return os.path.join(out_dir, fname)

    try:
        for s in shorts:
            d, k = acts.get("ORIG_" + s), acts.get("CARD_" + s)
            if not (d and k):
                log("missing actors %s" % s)
                continue
            a, b = d.get_actor_location(), k.get_actor_location()
            wall = abs(b.y - a.y) > 0.2 and abs(b.z - a.z) < 1 and b.y > a.y and abs(b.x - a.x) > 1 and \
                abs(k.get_actor_rotation().roll) > 45
            center = unreal.Vector((a.x + b.x) / 2, (a.y + b.y) / 2, (a.z + b.z) / 2)
            o, ext = k.get_actor_bounds(False)
            span = abs(b.x - a.x) + 2 * max(ext.x, ext.y, ext.z) + 30
            out["shots"].append({"name": s, "wall": wall,
                                 "file": shoot(center, wall, max(span, 2 * max(ext.x, ext.z) * 2.2), s + ".png")})
        if overview:
            for nm, loc, rot, w in (("_overview_floor", unreal.Vector(630, 900, 3000), unreal.Rotator(0, -90, -90), 2200),
                                    ("_overview_wall", unreal.Vector(950, 1200, 400), unreal.Rotator(0, 0, -90), 2500)):
                cap.set_actor_location_and_rotation(loc, rot, False, False)
                c.set_editor_property("ortho_width", float(w))
                c.capture_scene()
                c.capture_scene()
                unreal.RenderingLibrary.export_render_target(world, rt, out_dir, nm + ".png")
                out["shots"].append({"name": nm, "file": os.path.join(out_dir, nm + ".png")})
        out["ok"] = True
    finally:
        eas.destroy_actor(cap)
    log("captured %d" % len(out["shots"]))
    json.dump(out, open(result_file, "w", encoding="utf-8"), indent=1, default=str)
    return out
