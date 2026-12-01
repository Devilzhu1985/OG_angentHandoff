"""[runs INSIDE Unreal] Capture every ORIGINAL / CONVERTED pair in the review map
with a SceneCapture2D (show-only list = just that actor, black background,
fixed MANUAL exposure so both sides are judged identically). PNGs go to out_dir.
Spawns one temporary capture actor, deletes it at the end, saves nothing.

SAFETY: refuses unless the current world is `map_path`.
params: manifest_path, map_path, out_dir, start=0, count=30, res=512, fov=40,
        exposure_bias=0.55 (~ L_HK_Map night: EV100 clamp 0.5, bias 1.05)
"""
import json
import math
import os
import unreal


def run(result_file=None, manifest_path="", map_path="", out_dir="", start=0, count=30, res=512,
        fov=40.0, exposure_bias=0.55, show_only=True, ids=None, main_renderer=False, nanite_off=False, views=4, **_):
    out = {"ok": False, "lines": [], "shots": []}
    log = out["lines"].append
    world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    if world.get_outermost().get_name() != map_path.split(".")[0]:
        log("REFUSED: current world %s" % world.get_path_name())
        if result_file:
            json.dump(out, open(result_file, "w"), default=str)
        return out
    os.makedirs(out_dir, exist_ok=True)
    man = [m for m in json.load(open(manifest_path, encoding="utf-8"))["manifest"] if m.get("actor_conv")]
    man = [m for m in man if m["id"] in ids] if ids else man[int(start):int(start) + int(count)]
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    by_label = {a.get_actor_label(): a for a in eas.get_all_level_actors()}

    rt = unreal.RenderingLibrary.create_render_target2d(world, int(res), int(res),
                                                        unreal.TextureRenderTargetFormat.RTF_RGBA8)
    cap = eas.spawn_actor_from_class(unreal.SceneCapture2D, unreal.Vector(0, 0, 0), unreal.Rotator(0, 0, 0))
    cap.set_actor_label("_TMP_ReviewCapture")
    c = cap.capture_component2d
    c.set_editor_property("texture_target", rt)
    c.set_editor_property("capture_source", unreal.SceneCaptureSource.SCS_FINAL_COLOR_LDR)
    c.set_editor_property("fov_angle", float(fov))
    if main_renderer:   # needed for Nanite meshes on this branch
        try:
            c.set_editor_property("render_in_main_renderer", True)
        except Exception as e:
            log("render_in_main_renderer: %s" % e)
    c.set_editor_property("capture_every_frame", False)
    c.set_editor_property("capture_on_movement", False)
    c.set_editor_property("primitive_render_mode", unreal.SceneCapturePrimitiveRenderMode.PRM_USE_SHOW_ONLY_LIST
                          if show_only else unreal.SceneCapturePrimitiveRenderMode.PRM_RENDER_SCENE_PRIMITIVES)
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

    def shoot(actor, fname):
        """4 views (front +X, back -X, +Y, -Y) -> fname_v0..v3.png; returns list of paths."""
        origin, ext = actor.get_actor_bounds(False)
        r = max(1.0, math.sqrt(ext.x ** 2 + ext.y ** 2 + ext.z ** 2))
        dist = r / math.tan(math.radians(fov / 2.0)) * 1.05
        paths = []
        for vi, yaw in enumerate((180.0, 0.0, 270.0, 90.0)[:int(views)]):
            d = (math.cos(math.radians(yaw)), math.sin(math.radians(yaw)))
            cap.set_actor_location_and_rotation(
                unreal.Vector(origin.x - d[0] * dist, origin.y - d[1] * dist, origin.z),
                unreal.Rotator(0, 0, yaw), False, False)
            c.clear_show_only_components()
            c.show_only_actor_components(actor)
            c.capture_scene()
            c.capture_scene()                  # second pass: streaming / temporal warm-up
            f = fname.replace(".png", "_v%d.png" % vi)
            unreal.RenderingLibrary.export_render_target(world, rt, out_dir, f)
            paths.append(os.path.join(out_dir, f))
        return paths

    prev_nanite = unreal.SystemLibrary.get_console_variable_int_value("r.Nanite")
    if nanite_off:   # SceneCapture renders Nanite meshes black on this branch -> use fallback meshes
        unreal.SystemLibrary.execute_console_command(world, "r.Nanite 0")
        unreal.SystemLibrary.execute_console_command(world, "r.Nanite 0")
    try:
        for m in man:
            a, b = by_label.get(m["actor"]), by_label.get(m["actor_conv"])
            if not a or not b:
                log("missing actors for %s" % m["id"])
                continue
            fa = shoot(a, "%s_orig.png" % m["id"])
            fb = shoot(b, "%s_conv.png" % m["id"])
            out["shots"].append({"id": m["id"], "orig": fa, "conv": fb})
        out["ok"] = True
    finally:
        eas.destroy_actor(cap)
        if nanite_off:
            unreal.SystemLibrary.execute_console_command(world, "r.Nanite %d" % (prev_nanite or 1))
        out["r_nanite_restored"] = unreal.SystemLibrary.get_console_variable_int_value("r.Nanite")
    log("captured %d pairs" % len(out["shots"]))
    if result_file:
        json.dump(out, open(result_file, "w", encoding="utf-8"), default=str)
    return out
