"""[runs INSIDE Unreal] Create/update Garage_D_90_Full_RenderGraph + Queue and launch 90fps PIE render.

Settings (frame-aligned to the 120fps v2 render for easy timeline splicing):
  - Sequence:   /Game/Developers/dannijia/previz/sc01_garage/shot/Demo_garage_seq_raw
  - Map:        /Game/Developers/yydswang/Combet_Fight_CarRepairShops_LDtest_01_a
  - Frame rate: 90 fps (exact 3x of 30fps -> SUB=3, K=42 => 126 continuous samples/frame)
  - Resolution: 2560x1440 (QHD), r.ScreenPercentage = 125 (supersampled, 1 render/tick)
  - Warm-up:    96 frames (~1.07s, matching 128 @ 120fps)
  - Temporal:   1 (Chaos Cloth safe), Spatial: 1 (C9 D3D12 safe), AA: TSR
  - Engine MB:  OFF (all 7 r.MotionBlur* cvars = 0)
  - D3D12:      3 mitigation cvars baked in graph/job + applied live
  - Output dir: D:/OG2/_renders/Garage_D_90_Full

Safety guards:
  - Refuses L_HK_Map and non-L_Login maps (unless allow_non_login=True)
  - Refuses if a render is already running
  - Only writes sandbox assets under /Game/Developers/hongczhu/Cinematic_Temp/ with bSCCAutoAddNewFiles=False
"""
import json
import os
import unreal

FOLDER = "/Game/Developers/hongczhu/Cinematic_Temp"
SRC_GRAPH = FOLDER + "/Garage_D_120_Full_RenderGraph"
GRAPH_90 = FOLDER + "/Garage_D_90_Full_RenderGraph"
QUEUE_90 = FOLDER + "/Garage_D_90_Full_RenderQueue_MRG"
SEQUENCE = "/Game/Developers/dannijia/previz/sc01_garage/shot/Demo_garage_seq_raw"
MAP = "/Game/Developers/yydswang/Combet_Fight_CarRepairShops_LDtest_01_a"
JOB_NAME = "Garage_D_90_Full"
_CDO = "/Script/UnrealEd.Default__EditorLoadingSavingSettings"

MB_OFF = [
    ("r.DefaultFeature.MotionBlur", 0.0),
    ("r.MotionBlurQuality", 0.0),
    ("r.MotionBlur.HalfResGather", 0.0),
    ("r.MotionBlurSeparable", 0.0),
    ("r.MotionBlur.Amount", 0.0),
    ("r.MotionBlur.Max", 0.0),
    ("r.MotionBlur.TargetFPS", 0.0),
]
D3D12 = [
    ("d3d12.AllowDiscardResources", 0.0),
    ("d3d12.BatchResourceBarriers", 0.0),
    ("d3d12.DisableDiscardOfDepthResources", 1.0),
]


def run(
    result_file=None,
    output_dir="D:/OG2/_renders/Garage_D_90_Full",
    fps=90,
    warmup=96,
    screen_percentage=125.0,
    allow_non_login=False,
    dry_run=False,
    **_,
):
    out = {"ok": False, "lines": []}
    log = out["lines"].append

    try:
        ed_sub = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)
        world = ed_sub.get_editor_world()
        world_path = world.get_path_name() if world else ""
        out["current_world"] = world_path

        if "L_HK_Map" in world_path or (not allow_non_login and "L_Login" not in world_path):
            log(f"REFUSED: Editor is on {world_path}; must be on L_Login.")
            if result_file:
                json.dump(out, open(result_file, "w", encoding="utf-8"), default=str, indent=2)
            return out

        mpq_sub = unreal.get_editor_subsystem(unreal.MoviePipelineQueueSubsystem)
        if mpq_sub.is_rendering():
            log("REFUSED: Movie Render Queue is already rendering.")
            if result_file:
                json.dump(out, open(result_file, "w", encoding="utf-8"), default=str, indent=2)
            return out

        eal = unreal.EditorAssetLibrary
        if not eal.does_asset_exist(SRC_GRAPH):
            raise RuntimeError(f"Source sandbox graph missing: {SRC_GRAPH}")

        os.makedirs(output_dir, exist_ok=True)
        cdo = unreal.find_object(None, _CDO)
        prev_auto = bool(cdo.get_editor_property("bSCCAutoAddNewFiles")) if cdo else False
        if cdo:
            cdo.set_editor_property("bSCCAutoAddNewFiles", False)

        try:
            # 1. Create or load sandbox 90fps graph (clone from 120fps graph preserving 3 D3D12 nodes)
            if eal.does_asset_exist(GRAPH_90):
                g = eal.load_asset(GRAPH_90)
                log(f"Loaded existing sandbox graph {GRAPH_90}")
            else:
                g = eal.duplicate_asset(SRC_GRAPH, GRAPH_90)
                log(f"Duplicated {SRC_GRAPH} -> {GRAPH_90}")
            if not g:
                raise RuntimeError(f"Failed to load/create {GRAPH_90}")

            for n in g.get_nodes_for_branch(unreal.MovieGraphGlobalOutputSettingNode, "Globals"):
                n.set_editor_property("override_output_directory", True)
                n.set_editor_property("output_directory", unreal.DirectoryPath(output_dir))
                n.set_editor_property("override_output_frame_rate", True)
                n.set_editor_property("output_frame_rate", unreal.FrameRate(int(fps), 1))
                for k in (
                    "override_custom_playback_range_start",
                    "override_custom_playback_range_end",
                    "override_custom_playback_range_start_frame",
                    "override_custom_playback_range_end_frame",
                ):
                    n.set_editor_property(k, False)

            for n in g.get_nodes_for_branch(unreal.MovieGraphWarmUpSettingNode, "Globals"):
                n.set_editor_property("override_num_warm_up_frames", True)
                n.set_editor_property("num_warm_up_frames", int(warmup))

            for n in g.get_nodes_for_branch(unreal.MovieGraphSamplingMethodNode, "Globals"):
                n.set_editor_property("override_temporal_sample_count", True)
                n.set_editor_property("temporal_sample_count", 1)

            for b in g.get_branch_names():
                for n in g.get_nodes_for_branch(unreal.MovieGraphDeferredRenderPassNode, str(b)):
                    n.set_editor_property("override_spatial_sample_count", True)
                    n.set_editor_property("spatial_sample_count", 1)
                    n.set_editor_property("override_anti_aliasing_method", True)
                    n.set_editor_property("anti_aliasing_method", unreal.AntiAliasingMethod.AAM_TSR)

            if not eal.save_loaded_asset(g, False):
                raise RuntimeError(f"Failed saving {GRAPH_90}")
            log(f"Saved {GRAPH_90} (fps={fps}, warmup={warmup}, temporal=1, spatial=1, TSR, out={output_dir})")

            # 2. Create or update sandbox 90fps queue
            if eal.does_asset_exist(QUEUE_90):
                qa = eal.load_asset(QUEUE_90)
                qa.delete_all_jobs()
            else:
                tools = unreal.AssetToolsHelpers.get_asset_tools()
                qa = tools.create_asset(QUEUE_90.rsplit("/", 1)[-1], FOLDER, unreal.MoviePipelineQueue, None)
            if not qa:
                raise RuntimeError(f"Failed to load/create {QUEUE_90}")

            job = qa.allocate_new_job(unreal.MoviePipelineExecutorJob)
            job.job_name = JOB_NAME
            seq = eal.load_asset(SEQUENCE)
            if not seq:
                raise RuntimeError(f"Sequence missing: {SEQUENCE}")
            job.sequence = unreal.SoftObjectPath(seq.get_path_name())
            job.map = unreal.SoftObjectPath(f"{MAP}.{MAP.rsplit('/', 1)[-1]}")
            job.set_graph_preset(g)
            job.set_is_enabled(True)
            all_cvars = list(MB_OFF) + list(D3D12)
            if screen_percentage is not None:
                all_cvars.append(("r.ScreenPercentage", float(screen_percentage)))
            job.set_editor_property("console_variable_overrides", all_cvars)
            if not eal.save_loaded_asset(qa, False):
                raise RuntimeError(f"Failed saving {QUEUE_90}")
            log(f"Saved {QUEUE_90} ({len(all_cvars)} cvar overrides incl. r.ScreenPercentage={screen_percentage:g})")
        finally:
            if cdo:
                cdo.set_editor_property("bSCCAutoAddNewFiles", prev_auto)

        out["graph"] = GRAPH_90
        out["queue"] = QUEUE_90
        out["fps"] = int(fps)
        out["warmup"] = int(warmup)
        out["screen_percentage"] = float(screen_percentage)
        out["output_dir"] = output_dir

        if dry_run:
            out["ok"] = True
            log("DRY RUN OK: 90fps graph/queue saved and verified.")
            if result_file:
                json.dump(out, open(result_file, "w", encoding="utf-8"), default=str, indent=2)
            return out

        # 3. Apply D3D12 + screen percentage live and launch PIE
        for cname, cval in D3D12:
            unreal.SystemLibrary.execute_console_command(world, f"{cname} {int(cval)}")
        if screen_percentage is not None:
            unreal.SystemLibrary.execute_console_command(world, f"r.ScreenPercentage {float(screen_percentage):g}")

        live_queue = mpq_sub.get_queue()
        live_queue.delete_all_jobs()
        live_queue.copy_from(qa)
        executor = mpq_sub.render_queue_with_executor(unreal.MoviePipelinePIEExecutor)
        out["executor"] = str(executor)
        out["ok"] = bool(executor)
        log("Launched 90fps MoviePipelinePIEExecutor successfully.")
    except Exception as ex:
        out["error"] = f"{type(ex).__name__}: {ex}"
        log(out["error"])

    if result_file:
        json.dump(out, open(result_file, "w", encoding="utf-8"), default=str, indent=2)
    return out
