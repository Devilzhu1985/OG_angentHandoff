"""[runs INSIDE Unreal] In-map A/B of ONE placed actor: capture it (show-only, manual exposure) with each material
in `mats` on `slot`, plus an empty background plate, then leave `final_mi` on it. In memory only, saves nothing.
params: actor_label, mats=[...], final_mi, out_dir, prefix, exposure_bias, res=768, fov=30, zoom=1,
        views=[[pitch,yaw],...], source="final"|"basecolor"|"normal" (basecolor = albedo, lighting-free)"""
import json
import math
import os

import unreal


def run(result_file=None, actor_label="", mats=None, final_mi="", out_dir="", prefix="ip", exposure_bias=-11.5,
        res=768, fov=30.0, zoom=1.0, views=None, slot=0, source="final", main_renderer=True, hdr=False, **_):
    out = {"ok": False, "lines": [], "shots": {}}
    w = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    act = [a for a in unreal.GameplayStatics.get_all_actors_of_class(w, unreal.StaticMeshActor)
           if a.get_actor_label() == actor_label]
    if len(act) != 1:
        out["lines"].append("need exactly 1 actor %s, found %d" % (actor_label, len(act)))
        json.dump(out, open(result_file, "w"), default=str)
        return out
    a = act[0]
    comp = a.static_mesh_component
    views = views or [[-89.0, 0.0], [-35.0, 30.0], [-35.0, 210.0]]
    os.makedirs(out_dir, exist_ok=True)
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    rt = unreal.RenderingLibrary.create_render_target2d(w, int(res), int(res), unreal.TextureRenderTargetFormat.RTF_RGBA16F if hdr else unreal.TextureRenderTargetFormat.RTF_RGBA8)
    cap = eas.spawn_actor_from_class(unreal.SceneCapture2D, unreal.Vector(0, 0, 0), unreal.Rotator(0, 0, 0))
    cap.set_actor_label("_TMP_InplaceCapture")
    c = cap.capture_component2d
    c.set_editor_property("texture_target", rt)
    if source != "final":   # C7: SCS_BASE_COLOR crashed the editor (decal pass assert) in L_HK_Map
        raise ValueError("only source=final is allowed (crash C7)")
    src = {"final": unreal.SceneCaptureSource.SCS_FINAL_COLOR_LDR, "basecolor": unreal.SceneCaptureSource.SCS_BASE_COLOR,
           "normal": unreal.SceneCaptureSource.SCS_NORMAL}[source]
    c.set_editor_property("capture_source", src)   # basecolor = GBuffer albedo, no lighting/tonemap
    c.set_editor_property("fov_angle", float(fov))
    try:
        c.set_editor_property("render_in_main_renderer", bool(main_renderer))
    except Exception:
        pass
    c.set_editor_property("capture_every_frame", False)
    c.set_editor_property("capture_on_movement", False)
    pp = c.get_editor_property("post_process_settings")
    for k, v in (("override_auto_exposure_method", True), ("auto_exposure_method", unreal.AutoExposureMethod.AEM_MANUAL),
                 ("override_auto_exposure_bias", True), ("auto_exposure_bias", float(exposure_bias)),
                 ("override_auto_exposure_apply_physical_camera_exposure", True),
                 ("auto_exposure_apply_physical_camera_exposure", False)):
        try:
            pp.set_editor_property(k, v)
        except Exception:
            pass
    c.set_editor_property("post_process_settings", pp)
    origin, ext = a.get_actor_bounds(False)
    r = max(1.0, math.sqrt(ext.x ** 2 + ext.y ** 2 + ext.z ** 2))
    dist = r / math.tan(math.radians(fov / 2.0)) * 1.08 / max(0.01, float(zoom))

    def shoot(tag, show):
        paths = []
        for vi, (pitch, yaw) in enumerate(views):
            p, y = math.radians(pitch), math.radians(yaw)
            d = (math.cos(p) * math.cos(y), math.cos(p) * math.sin(y), math.sin(p))
            cap.set_actor_location_and_rotation(unreal.Vector(origin.x - d[0] * dist, origin.y - d[1] * dist,
                                                              origin.z - d[2] * dist),
                                                unreal.Rotator(0, pitch, yaw), False, False)
            c.clear_show_only_components()
            c.set_editor_property("primitive_render_mode",
                                  unreal.SceneCapturePrimitiveRenderMode.PRM_USE_SHOW_ONLY_LIST)
            if show:
                c.show_only_actor_components(a)
            c.capture_scene()
            c.capture_scene()
            f = "%s_%s_v%d.png" % (prefix, tag, vi)
            unreal.RenderingLibrary.export_render_target(w, rt, out_dir, f)
            paths.append(os.path.join(out_dir, f))
        return paths

    try:
        for i, m in enumerate(mats or []):
            comp.set_material(int(slot), unreal.EditorAssetLibrary.load_asset(m))
            out["shots"]["m%d" % i] = shoot("m%d" % i, True)
        out["shots"]["bg"] = shoot("bg", False)
        out["ok"] = True
    finally:
        if final_mi:
            comp.set_material(int(slot), unreal.EditorAssetLibrary.load_asset(final_mi))
        eas.destroy_actor(cap)
    if result_file:
        json.dump(out, open(result_file, "w", encoding="utf-8"), default=str)
    return out
