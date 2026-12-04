"""[runs INSIDE Unreal] Generic Section 9 verifier for ParaExposed lighting BPs.

Performs:
  1. Reloads BP from disk (ReloadPackagesInteractionMode.ASSUME_POSITIVE).
  2. Spawns a temporary instance and checks world-transform alignment against expected_components.
  3. Exercises all exposed controls + LightOff True -> False -> True toggle and reads back light state.
  4. Runs SCS_FINAL_COLOR_LDR SceneCapture2D (scene lighting OFF, manual exposure) looking at the bulb:
     - Normal Emissive_Global: ON vs OFF (0..255 pixel luminance)
     - Optional color separation check (MPC_Global.Emissive_Global = 0.003, restored in finally)
     - Exports PNGs to capture_dir if provided
  5. Destroys all temp actors in finally and checks dirty packages / leftover actors.
"""
from __future__ import annotations

import json
import os
import unreal

MPC_PATH = "/Game/OG2/IMMOArts/Materials/04_Utility/MPC_Global"


def _measure_rt_255(world, rt, grid=64):
    """read_render_target_raw_uv returns Color values already on 0..255 scale."""
    RL = unreal.RenderingLibrary
    max_lum = 0.0
    total_lum = 0.0
    br, bg, bb, bn = 0.0, 0.0, 0.0, 0
    n = 0
    for iy in range(grid):
        v = (iy + 0.5) / grid
        for ix in range(grid):
            u = (ix + 0.5) / grid
            col = RL.read_render_target_raw_uv(world, rt, u, v)
            r, g, b = float(col.r), float(col.g), float(col.b)
            lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
            total_lum += lum
            n += 1
            if lum > max_lum:
                max_lum = lum
            if lum > 15.0:
                br += r
                bg += g
                bb += b
                bn += 1
    return {
        "max_lum": round(max_lum, 2),
        "mean_lum": round(total_lum / max(n, 1), 2),
        "bright_pixels": bn,
        "bright_rgb": [round(br / bn, 1), round(bg / bn, 1), round(bb / bn, 1)] if bn else [0.0, 0.0, 0.0],
    }


def run(
    result_file=None,
    bp_path="",
    light_component="SpotLight",
    is_spot=True,
    bulb_component="",
    bulb_slot=1,
    bulb_aim_offset=(0.0, 0.0, -6.5),
    cam_offset=(0.0, 0.0, -24.0),
    spawn_loc=(0.0, 0.0, 30000.0),
    spawn_rot=(0.0, 0.0, 0.0),
    expected_components=None,
    test_colors=True,
    capture_dir="",
    capture_prefix="lamp",
    **_,
):
    out = {"ok": False}
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    RL = unreal.RenderingLibrary
    ML = unreal.MaterialLibrary

    tmp = []
    mpc = unreal.load_asset(MPC_PATH)
    orig_emissive_global = None
    if mpc:
        orig_emissive_global = float(ML.get_scalar_parameter_value(world, mpc, "Emissive_Global"))
        out["orig_emissive_global"] = orig_emissive_global

    try:
        if not bp_path:
            raise ValueError("bp_path is required")
        if capture_dir:
            os.makedirs(capture_dir, exist_ok=True)

        # 1. Reload from disk
        pkg = unreal.load_package(bp_path)
        reloaded = unreal.EditorLoadingAndSavingUtils.reload_packages(
            [pkg], unreal.ReloadPackagesInteractionMode.ASSUME_POSITIVE
        )
        out["reloaded_from_disk"] = bool(reloaded)

        bp = unreal.load_asset(bp_path)
        cls = bp.generated_class()
        if not cls:
            raise RuntimeError("Blueprint generated_class is None after reload")

        sloc = unreal.Vector(float(spawn_loc[0]), float(spawn_loc[1]), float(spawn_loc[2]))
        srot = unreal.Rotator(pitch=float(spawn_rot[0]), yaw=float(spawn_rot[1]), roll=float(spawn_rot[2]))

        # 2. Spawn & optional world-transform alignment check
        t = eas.spawn_actor_from_class(cls, sloc, srot)
        tmp.append(t)
        t.set_actor_label("__wb_tmp_lamp_verify")

        if expected_components:
            align = {}
            for cname, spec in expected_components.items():
                mine = t.get_editor_property(cname).get_world_transform()
                eloc = spec["loc"]
                erot = spec.get("rot", spawn_rot)
                esc = spec.get("scale", [1.0, 1.0, 1.0])
                exp = unreal.Transform(
                    location=unreal.Vector(float(eloc[0]), float(eloc[1]), float(eloc[2])),
                    rotation=unreal.Rotator(pitch=float(erot[0]), yaw=float(erot[1]), roll=float(erot[2])),
                    scale=unreal.Vector(float(esc[0]), float(esc[1]), float(esc[2])),
                )
                align[cname] = {
                    "pos_diff_cm": round((mine.translation - exp.translation).length(), 6),
                    "rot_diff_rad": round(mine.rotation.angular_distance(exp.rotation), 6),
                    "scale_diff": round((mine.scale3d - exp.scale3d).length(), 6),
                }
            out["placement_alignment"] = align

        # 3. Control read-back test
        def snap(label):
            lc = t.get_editor_property(light_component)
            col = lc.get_editor_property("light_color")
            row = {
                "label": label,
                "visible": bool(lc.get_editor_property("visible")),
                "mobility": str(lc.get_editor_property("mobility")),
                "cast_shadows": bool(lc.get_editor_property("cast_shadows")),
                "intensity": round(float(lc.get_editor_property("intensity")), 3),
                "intensity_units": str(lc.get_editor_property("intensity_units")),
                "attenuation_radius": round(float(lc.get_editor_property("attenuation_radius")), 3),
                "source_radius": round(float(lc.get_editor_property("source_radius")), 3),
                "volumetric_scattering_intensity": round(float(lc.get_editor_property("volumetric_scattering_intensity")), 3),
                "light_color": [col.r, col.g, col.b, col.a],
            }
            if is_spot:
                row["inner_cone_angle"] = round(float(lc.get_editor_property("inner_cone_angle")), 3)
                row["outer_cone_angle"] = round(float(lc.get_editor_property("outer_cone_angle")), 3)
            if bulb_component:
                bm = t.get_editor_property(bulb_component)
                m = bm.get_material(int(bulb_slot))
                row["bulb_mat"] = m.get_name() if m else None
                row["bulb_mat_class"] = m.get_class().get_name() if m else None
            return row

        default_color = t.get_editor_property("LightColor")
        states = [snap("defaults")]
        changes = [
            ("LightIntensity", 300.0),
            ("AttenuationRadius", 500.0),
            ("SourceRadius", 4.0),
            ("VolumetricFogAmount", 0.3),
            ("LightColor", unreal.LinearColor(0.1, 0.4, 1.0, 1.0)),
        ]
        if is_spot:
            changes.extend([("InnerConeAngle", 20.0), ("OuterConeAngle", 40.0)])
        for k, v in changes:
            t.set_editor_property(k, v)
        states.append(snap("all_changed"))
        t.set_editor_property("LightOff", True)
        states.append(snap("LightOff_True"))
        t.set_editor_property("LightOff", False)
        states.append(snap("LightOff_False"))
        t.set_editor_property("LightOff", True)
        states.append(snap("LightOff_True_again"))
        out["control_states"] = states

        # 4. Mandatory SCS_FINAL_COLOR_LDR render verification (if bulb_component provided)
        if bulb_component:
            t.set_actor_location(sloc + unreal.Vector(0.0, 0.0, 30000.0), False, False)
            aim = t.get_editor_property(bulb_component).get_world_location() + unreal.Vector(
                float(bulb_aim_offset[0]), float(bulb_aim_offset[1]), float(bulb_aim_offset[2])
            )
            cam = aim + unreal.Vector(float(cam_offset[0]), float(cam_offset[1]), float(cam_offset[2]))
            cap = eas.spawn_actor_from_class(
                unreal.SceneCapture2D, cam, unreal.MathLibrary.find_look_at_rotation(cam, aim)
            )
            tmp.append(cap)
            cap.set_actor_label("__wb_tmp_lamp_capture")
            cc = cap.get_editor_property("capture_component2d")
            rt = RL.create_render_target2d(world, 256, 256, unreal.TextureRenderTargetFormat.RTF_RGBA8)
            cc.set_editor_property("texture_target", rt)
            cc.set_editor_property("capture_source", unreal.SceneCaptureSource.SCS_FINAL_COLOR_LDR)
            cc.set_editor_property("fov_angle", 45.0)
            cc.set_editor_property(
                "show_flag_settings",
                [
                    unreal.EngineShowFlagsSetting(show_flag_name=n, enabled=False)
                    for n in (
                        "SkyLighting", "DirectionalLights", "PointLights", "SpotLights", "RectLights",
                        "GlobalIllumination", "LumenGlobalIllumination", "LumenReflections",
                        "ReflectionEnvironment", "Atmosphere", "Fog", "VolumetricFog",
                        "Bloom", "EyeAdaptation", "AmbientOcclusion", "ScreenSpaceReflections",
                    )
                ],
            )
            pps = cc.get_editor_property("post_process_settings")
            pps.set_editor_property("override_auto_exposure_method", True)
            pps.set_editor_property("auto_exposure_method", unreal.AutoExposureMethod.AEM_MANUAL)
            pps.set_editor_property("override_auto_exposure_apply_physical_camera_exposure", True)
            pps.set_editor_property("auto_exposure_apply_physical_camera_exposure", False)
            cc.set_editor_property("post_process_settings", pps)

            render_normal = {}
            for name, off in (("on", False), ("off", True)):
                t.set_editor_property("LightColor", default_color)
                t.set_editor_property("LightOff", off)
                cc.capture_scene()
                render_normal[name] = _measure_rt_255(world, rt)
                if capture_dir:
                    RL.export_render_target(world, rt, capture_dir, f"{capture_prefix}_{name}.png")
            out["render_normal_255"] = render_normal

            if test_colors:
                render_colors = {}
                if mpc:
                    ML.set_scalar_parameter_value(world, mpc, "Emissive_Global", 0.003)
                for name, col, off in (
                    ("default", default_color, False),
                    ("red", unreal.LinearColor(1.0, 0.0, 0.0, 1.0), False),
                    ("blue", unreal.LinearColor(0.1, 0.4, 1.0, 1.0), False),
                    ("green", unreal.LinearColor(0.0, 1.0, 0.0, 1.0), False),
                    ("off", default_color, True),
                ):
                    t.set_editor_property("LightColor", col)
                    t.set_editor_property("LightOff", off)
                    cc.capture_scene()
                    render_colors[name] = _measure_rt_255(world, rt)
                    if capture_dir:
                        RL.export_render_target(world, rt, capture_dir, f"{capture_prefix}_c_{name}.png")
                out["render_colors_003_255"] = render_colors

        out["ok"] = True
    except Exception as ex:
        out["error"] = f"{type(ex).__name__}: {ex}"
    finally:
        if mpc and orig_emissive_global is not None:
            ML.set_scalar_parameter_value(world, mpc, "Emissive_Global", orig_emissive_global)
            out["restored_emissive_global"] = float(ML.get_scalar_parameter_value(world, mpc, "Emissive_Global"))
        for a in tmp:
            eas.destroy_actor(a)
        out["leftover_tmp"] = [a.get_actor_label() for a in eas.get_all_level_actors() if a.get_actor_label().startswith("__wb_tmp")]
        out["dirty_maps"] = [p.get_name() for p in unreal.EditorLoadingAndSavingUtils.get_dirty_map_packages()]
        out["dirty_content"] = [p.get_name() for p in unreal.EditorLoadingAndSavingUtils.get_dirty_content_packages()]

    if result_file:
        with open(result_file, "w", encoding="utf-8") as f:
            json.dump(out, f, indent=2, default=str)
    return out
