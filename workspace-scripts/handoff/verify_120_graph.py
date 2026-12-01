"""[runs INSIDE Unreal, headless] Read back and verify the rebuilt 120fps graph/queue."""
import json
import unreal

F = "/Game/Developers/hongczhu/Cinematic_Temp/"
GRAPH = F + "Garage_D_120_Full_RenderGraph"
QUEUE = F + "Garage_D_120_Full_RenderQueue_MRG"


def sv(v):
    if isinstance(v, (int, float, bool, str)) or v is None:
        return v
    if hasattr(v, "get_path_name"):
        return v.get_path_name()
    return str(v)


def softpath(v):
    for attr in ("export_text", "get_soft_object_path_name", "get_asset_path",
                 "asset_path", "get_long_package_name", "get_asset_name", "to_string"):
        try:
            r = getattr(v, attr)
            r = r() if callable(r) else r
            if r is not None and str(r) not in ("", "None"):
                return str(r)
        except Exception:
            pass
    return str(v)


def run(result_file=None, **_):
    out = {"ok": False}
    try:
        eal = unreal.EditorAssetLibrary
        g = eal.load_asset(GRAPH)
        q = eal.load_asset(QUEUE)
        if not g or not q:
            raise RuntimeError("asset(s) missing")
        out["graph"] = {}
        for n in g.get_nodes_for_branch(unreal.MovieGraphGlobalOutputSettingNode, "Globals"):
            out["graph"]["output"] = {
                "dir": sv(n.get_editor_property("output_directory")),
                "fps": sv(n.get_editor_property("output_frame_rate")),
                "resolution": sv(n.get_editor_property("output_resolution")),
                "override_fps": n.get_editor_property("override_output_frame_rate"),
                "custom_range_overrides": [n.get_editor_property(k) for k in
                                           ("override_custom_playback_range_start",
                                            "override_custom_playback_range_end",
                                            "override_custom_playback_range_start_frame",
                                            "override_custom_playback_range_end_frame")],
            }
        for n in g.get_nodes_for_branch(unreal.MovieGraphWarmUpSettingNode, "Globals"):
            out["graph"]["warm_up_frames"] = n.get_editor_property("num_warm_up_frames")
            out["graph"]["override_warm_up"] = n.get_editor_property("override_num_warm_up_frames")
        for n in g.get_nodes_for_branch(unreal.MovieGraphSamplingMethodNode, "Globals"):
            out["graph"]["temporal"] = n.get_editor_property("temporal_sample_count")
        out["graph"]["deferred"] = []
        for b in g.get_branch_names():
            for n in g.get_nodes_for_branch(unreal.MovieGraphDeferredRenderPassNode, str(b)):
                out["graph"]["deferred"].append({
                    "branch": str(b),
                    "spatial": n.get_editor_property("spatial_sample_count"),
                    "aa": sv(n.get_editor_property("anti_aliasing_method")),
                    "override_aa": n.get_editor_property("override_anti_aliasing_method")})
        out["graph"]["cvar_nodes"] = [
            {"name": str(n.get_editor_property("name")),
             "value": n.get_editor_property("value"),
             "override_name": n.get_editor_property("override_name"),
             "override_value": n.get_editor_property("override_value")}
            for n in g.get_nodes_for_branch(unreal.MovieGraphSetCVarValueNode, "Globals")]
        j = q.get_jobs()[0]
        out["job"] = {
            "job_name": j.job_name,
            "sequence": softpath(j.get_editor_property("sequence")),
            "map": softpath(j.get_editor_property("map")),
            "graph": sv(j.get_graph_preset()),
            "enabled": j.is_enabled(),
            "using_graph_config": j.is_using_graph_configuration(),
            "cvar_overrides": [
                {"name": str(x.get_editor_property("name")),
                 "value": x.get_editor_property("value"),
                 "enabled": x.get_editor_property("is_enabled")}
                for x in j.get_editor_property("console_variable_overrides")],
        }
        g0 = out["graph"]
        out["checks"] = {
            "fps_120": "120" in str(g0["output"]["fps"]),
            "warmup_128": g0["warm_up_frames"] == 128,
            "temporal_1": g0["temporal"] == 1,
            "spatial_1": all(d["spatial"] == 1 for d in g0["deferred"]),
            "tsr": all("TSR" in str(d["aa"]) for d in g0["deferred"]),
            "custom_range_off": not any(g0["output"]["custom_range_overrides"]),
            "three_d3d12_nodes": len(g0["cvar_nodes"]) == 3 and all(
                c["name"].startswith("d3d12.") and c["override_name"] and c["override_value"]
                for c in g0["cvar_nodes"]),
            "ten_cvar_overrides": len(out["job"]["cvar_overrides"]) == 10 and all(
                c["enabled"] for c in out["job"]["cvar_overrides"]),
            "mb_zeroed": all(c["value"] == 0.0 for c in out["job"]["cvar_overrides"]
                             if c["name"].startswith("r.")),
            "graph_link": GRAPH in out["job"]["graph"],
            "sequence": "Demo_garage_seq_raw" in out["job"]["sequence"],
            "map": "Combet_Fight_CarRepairShops_LDtest_01_a" in out["job"]["map"],
        }
        out["ok"] = all(out["checks"].values())
    except Exception as ex:
        out["error"] = "%s: %s" % (type(ex).__name__, ex)
    if result_file:
        json.dump(out, open(result_file, "w", encoding="utf-8"), default=str, indent=1)
    return out
