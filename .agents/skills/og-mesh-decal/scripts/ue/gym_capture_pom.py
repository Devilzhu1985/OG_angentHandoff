"""[runs INSIDE Unreal] Oblique A/B of the mesh-decal POM: for each card, set POM Control.x on the shared atlas MI to
each value in `intensities` and capture the card with a perspective camera at a grazing angle (floor: from -Y, pitch
-35; wall: from +Y and the side). Restores the original POM Control and saves the MI at the end.
SAFETY: refuses unless the current world is `map_path`. params: map_path, out_dir, mi, names, intensities, res=768"""
import json
import math
import os

import unreal

TAG = "MDGYM"
MEL = unreal.MaterialEditingLibrary


def run(result_file=None, map_path="", out_dir="", mi="", names=None, intensities=(0.0, 0.00605), res=768,
        pitch=35.0, **_):
    out = {"ok": False, "lines": [], "shots": []}
    log = out["lines"].append
    world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    if world.get_outermost().get_name() != map_path.split(".")[0]:
        log("REFUSED: current world %s" % world.get_path_name())
        json.dump(out, open(result_file, "w"))
        return out
    os.makedirs(out_dir, exist_ok=True)
    m = unreal.EditorAssetLibrary.load_asset(mi)
    orig = None
    for v in m.get_editor_property("vector_parameter_values"):
        if str(v.parameter_info.name) == "POM Control":
            c = v.parameter_value
            orig = unreal.LinearColor(c.r, c.g, c.b, c.a)
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    acts = {a.get_actor_label(): a for a in eas.get_all_level_actors() if TAG in [str(t) for t in a.tags]}
    rt = unreal.RenderingLibrary.create_render_target2d(world, int(res), int(res),
                                                        unreal.TextureRenderTargetFormat.RTF_RGBA8)
    cap = eas.spawn_actor_from_class(unreal.SceneCapture2D, unreal.Vector(0, 0, 0), unreal.Rotator(0, 0, 0))
    cap.set_actor_label("_TMP_PomCapture")
    cc = cap.capture_component2d
    cc.set_editor_property("texture_target", rt)
    cc.set_editor_property("capture_source", unreal.SceneCaptureSource.SCS_FINAL_COLOR_LDR)
    cc.set_editor_property("capture_every_frame", False)
    cc.set_editor_property("capture_on_movement", False)
    cc.set_editor_property("fov_angle", 30.0)
    pp = cc.get_editor_property("post_process_settings")
    for k, v in (("override_auto_exposure_method", True), ("auto_exposure_method", unreal.AutoExposureMethod.AEM_MANUAL),
                 ("override_auto_exposure_bias", True), ("auto_exposure_bias", -1.3),
                 ("override_auto_exposure_apply_physical_camera_exposure", True),
                 ("auto_exposure_apply_physical_camera_exposure", False)):
        try:
            pp.set_editor_property(k, v)
        except Exception:
            pass
    cc.set_editor_property("post_process_settings", pp)
    cc.set_editor_property("post_process_blend_weight", 1.0)
    try:
        for s in names or []:
            k = acts.get("CARD_" + s)
            if not k:
                log("missing %s" % s)
                continue
            o, ext = k.get_actor_bounds(False)
            size = max(ext.x, ext.y, ext.z) * 2
            dist = size / math.tan(math.radians(15)) * 0.75
            wall = abs(k.get_actor_rotation().roll) > 45
            p = math.radians(pitch)
            if wall:   # in front of the wall, from above-right
                yaw = -90.0 + 30.0
                d = unreal.Vector(math.cos(math.radians(yaw)), math.sin(math.radians(yaw)), 0)
                loc = unreal.Vector(o.x - d.x * dist * math.cos(p), o.y - d.y * dist * math.cos(p),
                                    o.z + dist * math.sin(p))
            else:      # floor: from -Y side, looking +Y and down
                yaw = 90.0
                loc = unreal.Vector(o.x, o.y - dist * math.cos(p), o.z + dist * math.sin(p))
            cap.set_actor_location_and_rotation(loc, unreal.Rotator(0, -pitch, yaw), False, False)
            files = []
            for x in intensities:
                MEL.set_material_instance_vector_parameter_value(
                    m, "POM Control", unreal.LinearColor(float(x), orig.g if orig else 56.0, orig.b if orig else 0.5, 0))
                MEL.update_material_instance(m)
                for _ in range(3):
                    cc.capture_scene()
                f = "%s_pom%.5f.png" % (s, x)
                unreal.RenderingLibrary.export_render_target(world, rt, out_dir, f)
                files.append(os.path.join(out_dir, f))
            out["shots"].append({"name": s, "wall": wall, "files": files})
        out["ok"] = True
    finally:
        if orig is not None:
            MEL.set_material_instance_vector_parameter_value(m, "POM Control", orig)
            MEL.update_material_instance(m)
            unreal.EditorAssetLibrary.save_loaded_asset(m, False)
        eas.destroy_actor(cap)
    log("captured %d cards" % len(out["shots"]))
    json.dump(out, open(result_file, "w", encoding="utf-8"), indent=1, default=str)
    return out
