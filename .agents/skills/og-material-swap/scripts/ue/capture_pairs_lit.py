"""[runs INSIDE Unreal] A/B capture for lit (non-emissive) props: ORIGINAL vs CONVERTED actors of a
review manifest, from oblique + top-down views, plus an empty background plate per view so the
object can be masked offline. One temporary SceneCapture2D, deleted at the end; saves nothing.
SAFETY: refuses unless the current world is `map_path`.
params: manifest_path, map_path, out_dir, exposure_bias=-11.5, res=768, fov=30,
        views=[[pitch, yaw], ...] (default 4 obliques at -40 deg + top-down), ids=None,
        zoom=1 (>1 = closer to the bounds centre, for close-ups), prefix="" (file name prefix)
"""
import json
import math
import os

import unreal

DEFAULT_VIEWS = [[-40.0, 0.0], [-40.0, 90.0], [-40.0, 180.0], [-40.0, 270.0], [-89.0, 0.0]]


def run(result_file=None, manifest_path="", map_path="", out_dir="", exposure_bias=-11.5, res=768,
        fov=30.0, views=None, ids=None, zoom=1.0, prefix="", **_):
    out = {"ok": False, "lines": [], "shots": []}
    log = out["lines"].append
    world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    if world.get_outermost().get_name() != map_path.split(".")[0]:
        log("REFUSED: current world %s" % world.get_path_name())
        if result_file:
            json.dump(out, open(result_file, "w"), default=str)
        return out
    views = views or DEFAULT_VIEWS
    os.makedirs(out_dir, exist_ok=True)
    man = [m for m in json.load(open(manifest_path, encoding="utf-8"))["manifest"] if m.get("actor_conv")]
    if ids:
        man = [m for m in man if m["id"] in ids]
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    by_label = {a.get_actor_label(): a for a in eas.get_all_level_actors()}
    rt = unreal.RenderingLibrary.create_render_target2d(world, int(res), int(res),
                                                        unreal.TextureRenderTargetFormat.RTF_RGBA8)
    cap = eas.spawn_actor_from_class(unreal.SceneCapture2D, unreal.Vector(0, 0, 0), unreal.Rotator(0, 0, 0))
    cap.set_actor_label("_TMP_ReviewCaptureLit")
    c = cap.capture_component2d
    c.set_editor_property("texture_target", rt)
    c.set_editor_property("capture_source", unreal.SceneCaptureSource.SCS_FINAL_COLOR_LDR)
    c.set_editor_property("fov_angle", float(fov))
    try:
        c.set_editor_property("render_in_main_renderer", True)      # Nanite on this branch
    except Exception as e:
        log("render_in_main_renderer: %s" % e)
    c.set_editor_property("capture_every_frame", False)
    c.set_editor_property("capture_on_movement", False)
    c.set_editor_property("primitive_render_mode", unreal.SceneCapturePrimitiveRenderMode.PRM_USE_SHOW_ONLY_LIST)
    pp = c.get_editor_property("post_process_settings")
    for k, v in (("override_auto_exposure_method", True),
                 ("auto_exposure_method", unreal.AutoExposureMethod.AEM_MANUAL),
                 ("override_auto_exposure_bias", True), ("auto_exposure_bias", float(exposure_bias)),
                 ("override_auto_exposure_apply_physical_camera_exposure", True),
                 ("auto_exposure_apply_physical_camera_exposure", False)):
        try:
            pp.set_editor_property(k, v)
        except Exception as e:
            log("pp %s: %s" % (k, e))
    c.set_editor_property("post_process_settings", pp)
    c.set_editor_property("post_process_blend_weight", 1.0)

    def place(origin, r, pitch, yaw):
        dist = r / math.tan(math.radians(fov / 2.0)) * 1.08 / max(0.01, float(zoom))
        p, y = math.radians(pitch), math.radians(yaw)
        d = unreal.Vector(math.cos(p) * math.cos(y), math.cos(p) * math.sin(y), math.sin(p))
        cap.set_actor_location_and_rotation(
            unreal.Vector(origin.x - d.x * dist, origin.y - d.y * dist, origin.z - d.z * dist),
            unreal.Rotator(0, pitch, yaw), False, False)    # Rotator(roll, pitch, yaw) on this branch

    def shoot(actor, origin, r, fname):
        paths = []
        for vi, (pitch, yaw) in enumerate(views):
            place(origin, r, pitch, yaw)
            c.clear_show_only_components()
            if actor is not None:
                c.show_only_actor_components(actor)
            c.capture_scene()
            c.capture_scene()
            f = fname.replace(".png", "_v%d.png" % vi)
            unreal.RenderingLibrary.export_render_target(world, rt, out_dir, f)
            paths.append(os.path.join(out_dir, f))
        return paths

    try:
        for m in man:
            a, b = by_label.get(m["actor"]), by_label.get(m["actor_conv"])
            if not a or not b:
                log("missing actors for %s" % m["id"])
                continue
            oa, ea = a.get_actor_bounds(False)
            ob, eb = b.get_actor_bounds(False)
            r = max(1.0, math.sqrt(ea.x ** 2 + ea.y ** 2 + ea.z ** 2))
            rec = {"id": m["id"],
                   "orig": shoot(a, oa, r, "%s%s_orig.png" % (prefix, m["id"])),
                   "conv": shoot(b, ob, r, "%s%s_conv.png" % (prefix, m["id"])),
                   "bg": shoot(None, oa, r, "%s%s_bg.png" % (prefix, m["id"]))}
            out["shots"].append(rec)
        out["ok"] = True
    finally:
        eas.destroy_actor(cap)
    log("captured %d pairs x %d views" % (len(out["shots"]), len(views)))
    if result_file:
        json.dump(out, open(result_file, "w", encoding="utf-8"), default=str)
    return out
