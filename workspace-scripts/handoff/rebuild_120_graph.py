"""[runs INSIDE Unreal, headless commandlet] Rebuild the missing 120fps full-cut
Movie Render Graph + Queue pair from the handoff (OG2_Handoff_2026-11-30 §6/§7).

Creates ONLY these two sandbox assets (never touches P4-tracked assets):
  /Game/Developers/hongczhu/Cinematic_Temp/Garage_D_120_Full_RenderGraph
  /Game/Developers/hongczhu/Cinematic_Temp/Garage_D_120_Full_RenderQueue_MRG

Settings, matching the source machine's Garage_D_120_Full configuration:
  full cut, 120 fps, warm-up 128, temporal 1, spatial 1, TSR,
  engine motion blur OFF (7 cvars zeroed), custom playback range OFF,
  output D:/WorkFiles/OG/Renders/Garage_D_120_Full.
Job carries 10 console variable overrides (7 MB zeros + 3 D3D12 mitigations).
The master graph already contains the 3 D3D12 Set-CVar nodes; they are preserved.

params: force=False (allow replacing the two sandbox assets), output_dir=None
"""
import json
import os
import unreal

FOLDER = "/Game/Developers/hongczhu/Cinematic_Temp"
SRC = FOLDER + "/DemoGarage_Fight_RenderGraph"
GRAPH = FOLDER + "/Garage_D_120_Full_RenderGraph"
QUEUE = FOLDER + "/Garage_D_120_Full_RenderQueue_MRG"
SEQUENCE = "/Game/Developers/dannijia/previz/sc01_garage/shot/Demo_garage_seq_raw"
MAP = "/Game/Developers/yydswang/Combet_Fight_CarRepairShops_LDtest_01_a"
JOB_NAME = "Garage_D_120_Full"
DEFAULT_OUTPUT = "D:/WorkFiles/OG/Renders/Garage_D_120_Full"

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
ALL_CVARS = MB_OFF + D3D12
_CDO = "/Script/UnrealEd.Default__EditorLoadingSavingSettings"


def sv(v):
    if isinstance(v, (int, float, bool, str)) or v is None:
        return v
    if hasattr(v, "get_path_name"):
        return v.get_path_name()
    return str(v)


def disk(path):
    content = unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_content_dir())
    return os.path.normpath(os.path.join(
        content, *path.split(".")[0][len("/Game/"):].split("/")) + ".uasset")


def nodes_of(g, cls, branch="Globals"):
    return list(g.get_nodes_for_branch(cls, branch))


def run(result_file=None, force=False, output_dir=None, **_):
    out = {"ok": False, "lines": [], "created": [], "audit": {}}
    log = out["lines"].append
    output_dir = output_dir or DEFAULT_OUTPUT
    eal = unreal.EditorAssetLibrary

    if not eal.does_asset_exist(SRC):
        log("source graph missing: %s" % SRC)
        json.dump(out, open(result_file, "w"), default=str)
        return out
    for p in (GRAPH, QUEUE):
        if eal.does_asset_exist(p) and not force:
            log("refused: %s already exists (pass force=True to replace)" % p)
            json.dump(out, open(result_file, "w"), default=str)
            return out

    cdo = unreal.find_object(None, _CDO)
    prev = bool(cdo.get_editor_property("bSCCAutoAddNewFiles")) if cdo else False
    if cdo:
        cdo.set_editor_property("bSCCAutoAddNewFiles", False)
    try:
        for p in (GRAPH, QUEUE):
            if eal.does_asset_exist(p):
                eal.delete_asset(p)
                log("removed old sandbox asset %s" % p)

        # ---- graph -------------------------------------------------------
        g = eal.duplicate_asset(SRC, GRAPH)
        if not g:
            raise RuntimeError("duplicate_asset failed for %s" % GRAPH)
        changed = {}
        for n in nodes_of(g, unreal.MovieGraphGlobalOutputSettingNode):
            n.set_editor_property("override_output_directory", True)
            n.set_editor_property("output_directory", unreal.DirectoryPath(output_dir))
            n.set_editor_property("override_output_frame_rate", True)
            n.set_editor_property("output_frame_rate", unreal.FrameRate(120, 1))
            for k in ("override_custom_playback_range_start", "override_custom_playback_range_end",
                      "override_custom_playback_range_start_frame",
                      "override_custom_playback_range_end_frame"):
                n.set_editor_property(k, False)
            changed["output"] = {
                "dir": sv(n.get_editor_property("output_directory")),
                "fps": sv(n.get_editor_property("output_frame_rate")),
                "resolution": sv(n.get_editor_property("output_resolution")),
                "custom_range_overrides": [n.get_editor_property(k) for k in
                                           ("override_custom_playback_range_start",
                                            "override_custom_playback_range_end",
                                            "override_custom_playback_range_start_frame",
                                            "override_custom_playback_range_end_frame")],
            }
        for n in nodes_of(g, unreal.MovieGraphWarmUpSettingNode):
            n.set_editor_property("override_num_warm_up_frames", True)
            n.set_editor_property("num_warm_up_frames", 128)
            changed["warmup"] = n.get_editor_property("num_warm_up_frames")
        for n in nodes_of(g, unreal.MovieGraphSamplingMethodNode):
            n.set_editor_property("override_temporal_sample_count", True)
            n.set_editor_property("temporal_sample_count", 1)
            changed["temporal"] = n.get_editor_property("temporal_sample_count")
        for b in g.get_branch_names():
            for n in g.get_nodes_for_branch(unreal.MovieGraphDeferredRenderPassNode, str(b)):
                n.set_editor_property("override_spatial_sample_count", True)
                n.set_editor_property("spatial_sample_count", 1)
                n.set_editor_property("override_anti_aliasing_method", True)
                n.set_editor_property("anti_aliasing_method", unreal.AntiAliasingMethod.AAM_TSR)
                changed["deferred_%s" % b] = {
                    "spatial": n.get_editor_property("spatial_sample_count"),
                    "aa": sv(n.get_editor_property("anti_aliasing_method")),
                }
        existing_cvars = []
        for n in nodes_of(g, unreal.MovieGraphSetCVarValueNode):
            existing_cvars.append((str(n.get_editor_property("name")),
                                   n.get_editor_property("value"),
                                   bool(n.get_editor_property("override_name")),
                                   bool(n.get_editor_property("override_value"))))
        changed["graph_cvar_nodes"] = existing_cvars
        if not eal.save_loaded_asset(g, False):
            raise RuntimeError("save graph failed")
        out["created"].append(disk(GRAPH))
        log("graph saved")

        # ---- queue -------------------------------------------------------
        tools = unreal.AssetToolsHelpers.get_asset_tools()
        qa = tools.create_asset(QUEUE.rsplit("/", 1)[-1], FOLDER,
                                unreal.MoviePipelineQueue, None)
        if not qa:
            raise RuntimeError("create_asset(MoviePipelineQueue) failed")
        job = qa.allocate_new_job(unreal.MoviePipelineExecutorJob)
        job.job_name = JOB_NAME
        seq = eal.load_asset(SEQUENCE)
        if not seq:
            raise RuntimeError("sequence missing: %s" % SEQUENCE)
        job.sequence = unreal.SoftObjectPath(seq.get_path_name())
        job.map = unreal.SoftObjectPath("%s.%s" % (MAP, MAP.rsplit("/", 1)[-1]))
        job.set_graph_preset(g)
        job.set_is_enabled(True)
        job.set_editor_property("console_variable_overrides", ALL_CVARS)
        if not eal.save_loaded_asset(qa, False):
            raise RuntimeError("save queue failed")
        out["created"].append(disk(QUEUE))
        log("queue saved")

        # ---- self-audit --------------------------------------------------
        gg = eal.load_asset(GRAPH)
        qq = eal.load_asset(QUEUE)
        j = qq.get_jobs()[0]
        cv = j.get_editor_property("console_variable_overrides")
        out["audit"] = {
            "graph_branches": [str(b) for b in gg.get_branch_names()],
            "graph_node_classes": [n.get_class().get_name() for b in gg.get_branch_names()
                                   for n in gg.get_nodes_for_branch(unreal.MovieGraphNode, str(b))],
            "graph_cvar_count": len(nodes_of(gg, unreal.MovieGraphSetCVarValueNode)),
            "job_name": j.job_name,
            "job_sequence": sv(j.sequence),
            "job_map": sv(j.map),
            "job_graph": sv(j.get_graph_preset()),
            "job_enabled": j.is_enabled(),
            "job_cvar_overrides": [str(x) for x in cv],
            "output_dir": output_dir,
        }
        out["ok"] = (out["audit"]["job_cvar_overrides"].__len__() == 10
                     and out["audit"]["graph_cvar_count"] == 3
                     and "120" in str(changed["output"]["fps"]))
    except Exception as ex:
        out["error"] = "%s: %s" % (type(ex).__name__, ex)
        log(out["error"])
    finally:
        if cdo:
            cdo.set_editor_property("bSCCAutoAddNewFiles", prev)
    if result_file:
        json.dump(out, open(result_file, "w", encoding="utf-8"), default=str, indent=1)
    return out
