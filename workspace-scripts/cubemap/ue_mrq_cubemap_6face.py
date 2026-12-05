"""[runs INSIDE offscreen UnrealEditor.exe] Build a temporary 6-frame CineCamera
LevelSequence at the target world location, render all 6 orthogonal 90x90 deg
faces via MRQ PIE (Spatial=1, Temporal=1, TSR, D3D12 guards, DLSS off, locked
exposure, zero vignette/bloom/CA/MB) to EXR or PNG, write render_status.json,
and quit the offscreen Editor automatically.

Config is passed via environment variable OG_CUBEMAP_JOB_JSON -> path to JSON:
{
  "map": "/Game/OG2/IMMOArts/Maps/World_Map/L_HK_Map",
  "location": [17753.567546, -196299.633015, 2574.277348],
  "res": 1024,
  "format": "exr",            // "exr" (true float HDR) or "png"
  "warmup": 32,
  "ev_lock": null,            // optional float EV100 lock (e.g. 0.5)
  "ev_bias": null,            // optional float EV bias (e.g. 3.2)
  "faces_dir": "C:/.../faces",
  "status_file": "C:/.../render_status.json"
}
"""
from __future__ import annotations

import json
import os
import traceback
import unreal

SANDBOX_DIR = "/Game/Developers/hongczhu/Cinematic_Temp"
SEQ_NAME = "LS_Cubemap_6Face_TMP"
SEQ_PATH = f"{SANDBOX_DIR}/{SEQ_NAME}"
_CDO_SAVING = "/Script/UnrealEd.Default__EditorLoadingSavingSettings"

FACES = [
    ("px",   0.0,    0.0, 0.0),
    ("py",   0.0,   90.0, 0.0),
    ("nx",   0.0,  180.0, 0.0),
    ("ny",   0.0,  -90.0, 0.0),
    ("pz",  90.0,    0.0, 0.0),
    ("nz", -90.0,    0.0, 0.0),
]

CVARS = [
    ("d3d12.AllowDiscardResources", 0.0),
    ("d3d12.BatchResourceBarriers", 0.0),
    ("d3d12.DisableDiscardOfDepthResources", 1.0),
    ("r.NGX.DLSS.Enable", 0.0),
    ("r.DefaultFeature.MotionBlur", 0.0),
    ("r.MotionBlurQuality", 0.0),
    ("r.MotionBlur.HalfResGather", 0.0),
    ("r.MotionBlurSeparable", 0.0),
    ("r.MotionBlur.Amount", 0.0),
    ("r.MotionBlur.Max", 0.0),
    ("r.MotionBlur.TargetFPS", 0.0),
]

_GLOBAL_REFS = {}


def _write_status(status_file: str, payload: dict) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(status_file)), exist_ok=True)
    with open(status_file, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, default=str)


def _quit_editor() -> None:
    try:
        unreal.SystemLibrary.quit_editor()
    except Exception:
        unreal.SystemLibrary.execute_console_command(None, "QUIT_EDITOR")


def _build_6face_sequence(cfg: dict) -> str:
    eal = unreal.EditorAssetLibrary
    cdo = unreal.find_object(None, _CDO_SAVING)
    prev_auto = bool(cdo.get_editor_property("bSCCAutoAddNewFiles")) if cdo else False
    if cdo:
        cdo.set_editor_property("bSCCAutoAddNewFiles", False)

    try:
        if not eal.does_directory_exist(SANDBOX_DIR):
            eal.make_directory(SANDBOX_DIR)
        if eal.does_asset_exist(SEQ_PATH):
            eal.delete_asset(SEQ_PATH)

        tools = unreal.AssetToolsHelpers.get_asset_tools()
        seq = tools.create_asset(
            SEQ_NAME, SANDBOX_DIR, unreal.LevelSequence, unreal.LevelSequenceFactoryNew()
        )
        if not seq:
            raise RuntimeError(f"Could not create LevelSequence {SEQ_PATH}")

        hold = max(1, int(cfg.get("hold_frames", 4)))
        total_frames = len(FACES) * hold

        seq.set_display_rate(unreal.FrameRate(30, 1))
        seq.set_playback_start(0)
        seq.set_playback_end(total_frames)

        # Spawn temporary CineCameraActor in L_Login, configure all lens/PP settings,
        # convert into a self-contained spawnable in the LevelSequence, then destroy temp actor.
        eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
        loc = cfg["location"]
        tmp_cam = eas.spawn_actor_from_class(
            unreal.CineCameraActor,
            unreal.Vector(float(loc[0]), float(loc[1]), float(loc[2])),
            unreal.Rotator(pitch=0.0, yaw=0.0, roll=0.0),
        )
        if not tmp_cam:
            raise RuntimeError("Failed to spawn temporary CineCameraActor")
        try:
            cc = tmp_cam.get_cine_camera_component() or tmp_cam.get_editor_property("camera_component")

            # Exact 90x90 deg square lens (24x24mm @ 12mm focal length, infinite DOF)
            fb = cc.get_editor_property("filmback")
            fb.set_editor_property("sensor_width", 24.0)
            fb.set_editor_property("sensor_height", 24.0)
            cc.set_editor_property("filmback", fb)

            ls = cc.get_editor_property("lens_settings")
            ls.set_editor_property("min_focal_length", 4.0)
            ls.set_editor_property("max_focal_length", 100.0)
            ls.set_editor_property("max_f_stop", 32.0)
            cc.set_editor_property("lens_settings", ls)
            cc.set_editor_property("current_focal_length", 12.0)
            cc.set_editor_property("current_aperture", 32.0)

            fs = cc.get_editor_property("focus_settings")
            fs.set_editor_property("focus_method", unreal.CameraFocusMethod.DISABLE)
            cc.set_editor_property("focus_settings", fs)

            # Seamless 360 PP overrides: zero vignette/bloom/CA/flare/MB
            pps = cc.get_editor_property("post_process_settings")
            pp_pairs = [
                ("override_vignette_intensity", "vignette_intensity", 0.0),
                ("override_chromatic_aberration_intensity", "chromatic_aberration_intensity", 0.0),
                ("override_lens_flare_intensity", "lens_flare_intensity", 0.0),
                ("override_motion_blur_amount", "motion_blur_amount", 0.0),
                ("override_bloom_intensity", "bloom_intensity", 0.0),
            ]
            ev_lock = cfg.get("ev_lock")
            ev_bias = cfg.get("ev_bias")
            if ev_lock is not None:
                pp_pairs.extend([
                    ("override_auto_exposure_method", "auto_exposure_method", unreal.AutoExposureMethod.AEM_HISTOGRAM),
                    ("override_auto_exposure_min_brightness", "auto_exposure_min_brightness", float(ev_lock)),
                    ("override_auto_exposure_max_brightness", "auto_exposure_max_brightness", float(ev_lock)),
                ])
            if ev_bias is not None:
                pp_pairs.append(("override_auto_exposure_bias", "auto_exposure_bias", float(ev_bias)))

            for ov, prop, val in pp_pairs:
                try:
                    pps.set_editor_property(ov, True)
                    pps.set_editor_property(prop, val)
                except Exception:
                    pass
            cc.set_editor_property("post_process_settings", pps)
            cc.set_editor_property("post_process_blend_weight", 1.0)

            binding = seq.add_spawnable_from_instance(tmp_cam)
        finally:
            eas.destroy_actor(tmp_cam)

        # Transform track with CONSTANT keys spaced by `hold` frames per face
        # so every face gets (hold-1) frames of Lumen GI + TSR convergence and avoids 1-frame cut lag!
        xform_track = binding.add_track(unreal.MovieScene3DTransformTrack)
        xform_sec = xform_track.add_section()
        xform_sec.set_range(0, total_frames)
        channels = xform_sec.get_all_channels()
        # Channel order: 0:LocX, 1:LocY, 2:LocZ, 3:RotX(Roll), 4:RotY(Pitch), 5:RotZ(Yaw), 6..8:Scale
        for fi, (_fname, pitch, yaw, roll) in enumerate(FACES):
            fn = unreal.FrameNumber(fi * hold)
            vals = [float(loc[0]), float(loc[1]), float(loc[2]), float(roll), float(pitch), float(yaw)]
            for ci, val in enumerate(vals):
                k = channels[ci].add_key(fn, val)
                k.set_interpolation_mode(unreal.RichCurveInterpMode.RCIM_CONSTANT)

        # Camera cut track spanning frames 0..total_frames
        cut_track = seq.add_track(unreal.MovieSceneCameraCutTrack)
        cut_sec = cut_track.add_section()
        cut_sec.set_range(0, total_frames)
        cut_sec.set_camera_binding_id(seq.get_binding_id(binding))

        eal.save_loaded_asset(seq, only_if_is_dirty=False)
        return seq.get_path_name()
    finally:
        if cdo:
            cdo.set_editor_property("bSCCAutoAddNewFiles", prev_auto)


def main() -> None:
    job_json = os.environ.get("OG_CUBEMAP_JOB_JSON", "")
    if not job_json or not os.path.isfile(job_json):
        raise RuntimeError(f"OG_CUBEMAP_JOB_JSON missing or not found: {job_json}")

    with open(job_json, "r", encoding="utf-8") as f:
        cfg = json.load(f)

    status_file = cfg["status_file"]
    faces_dir = cfg["faces_dir"]
    os.makedirs(faces_dir, exist_ok=True)

    try:
        if not hasattr(unreal, "MoviePipelineQueueSubsystem"):
            raise RuntimeError("MovieRenderPipeline plugin is not enabled in this Editor session")

        seq_path = _build_6face_sequence(cfg)

        mpq = unreal.get_editor_subsystem(unreal.MoviePipelineQueueSubsystem)
        q = mpq.get_queue()
        q.delete_all_jobs()

        job = q.allocate_new_job(unreal.MoviePipelineExecutorJob)
        job.job_name = "Headless_CineCubemap_6Face"
        job.sequence = unreal.SoftObjectPath(seq_path)
        map_path = cfg["map"]
        job.map = unreal.SoftObjectPath(
            map_path if "." in map_path else f"{map_path}.{map_path.rsplit('/', 1)[-1]}"
        )

        pcfg = job.get_configuration()
        # Deferred pass (full Lumen GI + Reflections)
        pcfg.find_or_add_setting_by_class(unreal.MoviePipelineDeferredPassBase)

        # Output image format: EXR (true unclamped linear HDR) or PNG
        fmt = str(cfg.get("format", "exr")).lower()
        hold = max(1, int(cfg.get("hold_frames", 4)))
        total_frames = len(FACES) * hold
        if fmt == "exr":
            exr_set = pcfg.find_or_add_setting_by_class(unreal.MoviePipelineImageSequenceOutput_EXR)
            try:
                exr_set.set_editor_property("compression", unreal.EXRCompressionFormat.PIZ)
            except Exception:
                pass
            # Disable ACES tone curve so EXRs hold true unclamped linear HDR radiance!
            try:
                col_set = pcfg.find_or_add_setting_by_class(unreal.MoviePipelineColorSetting)
                col_set.set_editor_property("disable_tone_curve", True)
            except Exception:
                pass
        else:
            pcfg.find_or_add_setting_by_class(unreal.MoviePipelineImageSequenceOutput_PNG)

        # Output resolution & frame naming
        res = int(cfg.get("res", 1024))
        out_set = pcfg.find_or_add_setting_by_class(unreal.MoviePipelineOutputSetting)
        out_set.set_editor_property("output_directory", unreal.DirectoryPath(faces_dir))
        out_set.set_editor_property("file_name_format", "face_{frame_number}")
        out_set.set_editor_property("output_resolution", unreal.IntPoint(res, res))
        out_set.set_editor_property("use_custom_playback_range", True)
        out_set.set_editor_property("custom_start_frame", 0)
        out_set.set_editor_property("custom_end_frame", total_frames)
        out_set.set_editor_property("override_existing_output", True)
        out_set.set_editor_property("zero_pad_frame_numbers", 4)

        # Write face_map.json pointing each face to the LAST settled frame of its hold
        face_map = {
            fname: f"face_{(fi * hold + hold - 1):04d}.{fmt}"
            for fi, (fname, _p, _y, _r) in enumerate(FACES)
        }
        with open(os.path.join(faces_dir, "face_map.json"), "w", encoding="utf-8") as fmf:
            json.dump(face_map, fmf, indent=2)

        # Anti-aliasing & warm-up (Spatial=1, Temporal=1 -> C9 D3D12 safe!)
        aa = pcfg.find_or_add_setting_by_class(unreal.MoviePipelineAntiAliasingSetting)
        aa.set_editor_property("spatial_sample_count", 1)
        aa.set_editor_property("temporal_sample_count", 1)
        aa.set_editor_property("override_anti_aliasing", True)
        aa.set_editor_property("anti_aliasing_method", unreal.AntiAliasingMethod.AAM_TSR)
        warmup = int(cfg.get("warmup", 32))
        aa.set_editor_property("render_warm_up_count", warmup)
        aa.set_editor_property("engine_warm_up_count", 32)
        aa.set_editor_property("use_camera_cut_for_warm_up", False)
        aa.set_editor_property("render_warm_up_frames", True)

        # Override GameMode -> MoviePipelineGameMode so L_HK_Map skips Puerts/Login/QuitMenu
        # and flushes World Partition streaming around the CineCamera cleanly!
        gov = pcfg.find_or_add_setting_by_class(unreal.MoviePipelineGameOverrideSetting)
        try:
            gov.set_editor_property("game_mode_override", unreal.MoviePipelineGameMode)
        except Exception:
            pass
        for k, v in (
            ("cinematic_quality_settings", True),
            ("texture_streaming", unreal.MoviePipelineTextureStreamingMethod.FULLY_LOAD),
            ("flush_streaming_managers", True),
            ("flush_grass_streaming", True),
        ):
            try:
                gov.set_editor_property(k, v)
            except Exception:
                pass

        # Console variables (D3D12 guards + MB off + DLSS off)
        cvar_set = pcfg.find_or_add_setting_by_class(unreal.MoviePipelineConsoleVariableSetting)
        cvar_dict = {k: float(v) for k, v in CVARS}
        try:
            cvar_set.set_editor_property("console_variables", cvar_dict)
        except Exception:
            for k, v in CVARS:
                cvar_set.add_or_update_console_variable(k, float(v))

        # Apply D3D12 cvars live right now as well
        for k, v in CVARS:
            unreal.SystemLibrary.execute_console_command(None, f"{k} {v:g}")

        executor = unreal.MoviePipelinePIEExecutor()

        def _on_finished(exec_obj, success):
            files = sorted(os.listdir(faces_dir)) if os.path.isdir(faces_dir) else []
            _write_status(
                status_file,
                {"ok": bool(success), "files": files, "faces_dir": faces_dir, "seq": seq_path},
            )
            _quit_editor()

        def _on_errored(exec_obj, pipeline_with_error, is_fatal, error_text):
            _write_status(
                status_file,
                {
                    "ok": False,
                    "fatal": bool(is_fatal),
                    "error": str(error_text),
                    "faces_dir": faces_dir,
                },
            )
            if is_fatal:
                _quit_editor()

        executor.on_executor_finished_delegate.add_callable(_on_finished)
        executor.on_executor_errored_delegate.add_callable(_on_errored)
        _GLOBAL_REFS["executor"] = executor
        _GLOBAL_REFS["on_finished"] = _on_finished
        _GLOBAL_REFS["on_errored"] = _on_errored

        # Defer MRQ PIE launch by 5 Slate ticks so Editor world & Slate are fully initialized
        _tick_state = {"n": 0, "cb": None}

        def _deferred_start(_dt):
            _tick_state["n"] += 1
            if _tick_state["n"] < 5:
                return
            if _tick_state["cb"] is not None:
                unreal.unregister_slate_post_tick_callback(_tick_state["cb"])
                _tick_state["cb"] = None
            try:
                mpq.render_queue_with_executor_instance(executor)
            except Exception as exc:
                _write_status(
                    status_file,
                    {"ok": False, "error": f"Deferred start failed: {type(exc).__name__}: {exc}", "trace": traceback.format_exc()},
                )
                _quit_editor()

        _tick_state["cb"] = unreal.register_slate_post_tick_callback(_deferred_start)
        _GLOBAL_REFS["tick_state"] = _tick_state
    except Exception as ex:
        _write_status(
            status_file,
            {"ok": False, "error": f"{type(ex).__name__}: {ex}", "trace": traceback.format_exc()},
        )
        _quit_editor()


if __name__ == "__main__":
    main()
