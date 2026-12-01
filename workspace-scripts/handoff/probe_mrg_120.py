"""[runs INSIDE Unreal, headless commandlet] Read-only probe of MRG assets/classes
on THIS machine, before rebuilding the 120fps graph. Writes a JSON report.
"""
import json
import unreal

CAND = [
    "output_directory", "override_output_directory", "output_frame_rate", "override_output_frame_rate",
    "output_resolution", "override_output_resolution", "file_name_format", "override_file_name_format",
    "temporal_sample_count", "override_temporal_sample_count",
    "spatial_sample_count", "override_spatial_sample_count",
    "num_warm_up_frames", "override_num_warm_up_frames", "warm_up_frame_count", "override_warm_up_frame_count",
    "anti_aliasing_method", "override_anti_aliasing_method",
    "shutter_timing", "override_shutter_timing",
    "scalability_quality_level", "override_scalability_quality_level",
    "cvar_name", "cvar_value", "override_cvar",
    "use_custom_playback_range", "custom_playback_range", "custom_start_frame", "custom_end_frame",
    "handle_frames", "override_handle_frames",
    "frame_rate", "resolution", "output_format",
    "label", "node_name", "is_enabled",
]


def sv(v):
    if isinstance(v, (int, float, bool, str)) or v is None:
        return v
    if hasattr(v, "get_path_name"):
        return v.get_path_name()
    return str(v)


def props(o):
    d = {}
    for k in CAND:
        try:
            d[k] = sv(o.get_editor_property(k))
        except Exception:
            pass
    return d


def nodes(g):
    out = []
    for b in g.get_branch_names():
        for n in g.get_nodes_for_branch(unreal.MovieGraphNode, str(b)):
            out.append({"branch": str(b), "cls": n.get_class().get_name(),
                        "path": n.get_path_name(), "props": props(n),
                        "dir_props": [x for x in dir(n) if not x.startswith("_")
                                      and not callable(getattr(n, x, None))
                                      and any(y in x for y in
                                              ("sample", "warm", "output", "cvar", "rate", "range",
                                               "anti", "shutter", "resolution", "label", "frame"))]})
    return out


def run(result_file=None, **_):
    out = {"ok": False}
    try:
        out["moviegraph_classes"] = sorted([x for x in dir(unreal) if "MovieGraph" in x])
        out["has_mrq"] = hasattr(unreal, "MoviePipelineQueueSubsystem")
        eal = unreal.EditorAssetLibrary
        assets = [
            "/Game/Developers/hongczhu/Cinematic_Temp/DemoGarage_Fight_RenderGraph",
            "/Game/Developers/hongczhu/Cinematic_Temp/Garage_raw_root_RenderGraph_T1",
            "/Game/Developers/hongczhu/Cinematic_Temp/Garage_raw_root_RenderQueue_MRG",
        ]
        out["assets"] = {}
        for a in assets:
            o = eal.load_asset(a)
            if not o:
                out["assets"][a] = "missing"
                continue
            e = {"class": o.get_class().get_name(), "path": o.get_path_name()}
            if hasattr(o, "get_branch_names"):
                e["branches"] = [str(b) for b in o.get_branch_names()]
                e["nodes"] = nodes(o)
                e["has_insert_before"] = hasattr(o, "insert_before")
            if hasattr(o, "get_jobs"):
                e["jobs"] = []
                for j in o.get_jobs():
                    jd = props(j)
                    for k in ("job_name", "sequence", "map", "console_variable_overrides", "is_enabled",
                              "user_data", "shot_count"):
                        try:
                            jd[k] = sv(j.get_editor_property(k))
                        except Exception:
                            pass
                    try:
                        jd["graph"] = sv(j.get_graph_preset())
                    except Exception:
                        pass
                    jd["dir_props"] = [x for x in dir(j) if not x.startswith("_")
                                       and any(y in x for y in ("cvar", "range", "frame", "graph", "enable"))]
                    e["jobs"].append(jd)
            out["assets"][a] = e
        try:
            out["setcvar_class"] = str(unreal.MovieGraphSetCVarValueNode)
            out["setcvar_props"] = sorted([x for x in dir(unreal.MovieGraphSetCVarValueNode)
                                           if not x.startswith("_")])
        except Exception as ex:
            out["setcvar_class"] = "n/a: %s" % ex
        out["ok"] = True
    except Exception as ex:
        out["error"] = "%s: %s" % (type(ex).__name__, ex)
    if result_file:
        json.dump(out, open(result_file, "w", encoding="utf-8"), default=str, indent=1)
    return out
