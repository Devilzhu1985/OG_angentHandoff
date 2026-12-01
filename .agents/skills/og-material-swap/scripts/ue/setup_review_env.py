"""[runs INSIDE Unreal] Standard lighting environment for review / test maps (Hong's rule):
exactly ONE sun (DirectionalLight, movable, atmosphere sun), SkyAtmosphere, ExponentialHeightFog,
SkyLight (movable, real-time capture) and ONE unbound PostProcessVolume. Nothing else.

- Removes every other DirectionalLight / SkyLight / SkyAtmosphere / ExponentialHeightFog /
  PostProcessVolume in the CURRENT review map first (so re-running never stacks lights).
- SAFETY: refuses unless the current world is `map_path` AND it lives under /Game/Developers/hongczhu/.
- Saves the level with P4 auto-add off; caller still runs `p4 revert -k` on the sandbox.

params: map_path, sun_lux=10.0, sun_pitch=-45, sun_yaw=135, night=False (night: sun 0.5 lux,
        for emissive reviews), exposure="auto" | "manual", ev100=10 (manual only), save=True
"""
import json
import unreal

TAG = "REVIEW_ENV"
_CDO = "/Script/UnrealEd.Default__EditorLoadingSavingSettings"
_AUTO = "bSCCAutoAddNewFiles"
KILL = (unreal.DirectionalLight, unreal.SkyLight, unreal.SkyAtmosphere, unreal.ExponentialHeightFog,
        unreal.PostProcessVolume)


def run(result_file=None, map_path="", sun_lux=10.0, sun_pitch=-45.0, sun_yaw=135.0, night=False,
        exposure="auto", ev100=10.0, save=True, sandbox_root="", **_):
    sandbox_root = (sandbox_root or "/Game/Developers/hongczhu/").rstrip("/") + "/"
    if not sandbox_root.startswith("/Game/Developers/"):
        raise ValueError("sandbox_root must be under /Game/Developers/")
    out = {"ok": False, "lines": [], "removed": [], "spawned": []}
    log = out["lines"].append
    world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    cur = world.get_outermost().get_name()
    if cur != map_path.split(".")[0] or not cur.startswith(sandbox_root):
        log("REFUSED: current world is %s (need %s, under %s)" % (cur, map_path, sandbox_root))
        if result_file:
            json.dump(out, open(result_file, "w"), default=str)
        return out
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    for a in eas.get_all_level_actors():
        if isinstance(a, KILL):
            out["removed"].append(a.get_actor_label())
            eas.destroy_actor(a)

    def tag(a, label):
        a.set_actor_label(label)
        a.set_folder_path("_Env")
        a.tags = [TAG]
        out["spawned"].append(label)

    sun = eas.spawn_actor_from_class(unreal.DirectionalLight, unreal.Vector(0, 0, 500),
                                     unreal.Rotator(0, float(sun_pitch), float(sun_yaw)))   # (roll, pitch, yaw)
    lc = sun.light_component
    lc.set_mobility(unreal.ComponentMobility.MOVABLE)
    lc.set_intensity(0.5 if night else float(sun_lux))
    lc.set_editor_property("atmosphere_sun_light", True)
    lc.set_editor_property("atmosphere_sun_light_index", 0)
    tag(sun, "Sun")

    atm = eas.spawn_actor_from_class(unreal.SkyAtmosphere, unreal.Vector(0, 0, 0), unreal.Rotator(0, 0, 0))
    tag(atm, "SkyAtmosphere")

    fog = eas.spawn_actor_from_class(unreal.ExponentialHeightFog, unreal.Vector(0, 0, -100), unreal.Rotator(0, 0, 0))
    fc = fog.component
    fc.set_editor_property("fog_density", 0.002)
    tag(fog, "ExponentialHeightFog")

    sky = eas.spawn_actor_from_class(unreal.SkyLight, unreal.Vector(0, 0, 300), unreal.Rotator(0, 0, 0))
    sc = sky.light_component
    sc.set_mobility(unreal.ComponentMobility.MOVABLE)
    sc.set_editor_property("real_time_capture", True)
    sc.set_editor_property("source_type", unreal.SkyLightSourceType.SLS_CAPTURED_SCENE)
    tag(sky, "SkyLight")

    ppv = eas.spawn_actor_from_class(unreal.PostProcessVolume, unreal.Vector(0, 0, 0), unreal.Rotator(0, 0, 0))
    ppv.set_editor_property("unbound", True)
    if exposure == "manual":
        s = ppv.get_editor_property("settings")
        for k, v in (("override_auto_exposure_method", True), ("auto_exposure_method", unreal.AutoExposureMethod.AEM_MANUAL),
                     ("override_auto_exposure_bias", True), ("auto_exposure_bias", -float(ev100)),
                     ("override_auto_exposure_apply_physical_camera_exposure", True),
                     ("auto_exposure_apply_physical_camera_exposure", False)):
            s.set_editor_property(k, v)
        ppv.set_editor_property("settings", s)
    tag(ppv, "PostProcess")
    log("removed %d env actors, spawned %s" % (len(out["removed"]), ", ".join(out["spawned"])))

    if save:
        cdo = unreal.find_object(None, _CDO)
        prev = bool(cdo.get_editor_property(_AUTO))
        cdo.set_editor_property(_AUTO, False)
        try:
            log("saved: %s" % unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).save_current_level())
        finally:
            cdo.set_editor_property(_AUTO, prev)
    out["ok"] = True
    if result_file:
        json.dump(out, open(result_file, "w"), default=str)
    return out
