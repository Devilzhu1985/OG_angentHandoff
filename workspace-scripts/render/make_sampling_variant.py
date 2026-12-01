"""[runs INSIDE Unreal] Make a sampling variant of a Movie Render Graph (sandbox copy) and add a queue job for it.
params: graph (source), graph_copy, temporal, spatial, output_dir, sequence, map, job_name"""
import json
import os
import unreal

_CDO = "/Script/UnrealEd.Default__EditorLoadingSavingSettings"


def _disk(path):
    content = unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_content_dir())
    return os.path.normpath(os.path.join(content, *path.split(".")[0][len("/Game/"):].split("/")) + ".uasset")


def run(result_file=None, graph="", graph_copy="", temporal=1, spatial=1, output_dir="", sequence="", map="",
        job_name="", **_):
    out = {"ok": False, "lines": [], "unexpected_add": []}
    log = out["lines"].append
    if not graph_copy.startswith("/Game/Developers/hongczhu/"):
        log("refused: copy outside sandbox")
        json.dump(out, open(result_file, "w"))
        return out
    eal = unreal.EditorAssetLibrary
    cdo = unreal.find_object(None, _CDO)
    prev = bool(cdo.get_editor_property("bSCCAutoAddNewFiles"))
    cdo.set_editor_property("bSCCAutoAddNewFiles", False)
    try:
        g = eal.load_asset(graph_copy) if eal.does_asset_exist(graph_copy) else eal.duplicate_asset(graph, graph_copy)
        for n in g.get_nodes_for_branch(unreal.MovieGraphSamplingMethodNode, "Globals"):
            n.set_editor_property("override_temporal_sample_count", True)
            n.set_editor_property("temporal_sample_count", int(temporal))
            log("temporal -> %d" % int(temporal))
        for b in g.get_branch_names():
            for n in g.get_nodes_for_branch(unreal.MovieGraphDeferredRenderPassNode, str(b)):
                try:
                    n.set_editor_property("override_spatial_sample_count", True)
                except Exception:
                    pass
                n.set_editor_property("spatial_sample_count", int(spatial))
                log("spatial -> %d (%s)" % (int(spatial), b))
        for n in g.get_nodes_for_branch(unreal.MovieGraphGlobalOutputSettingNode, "Globals"):
            n.set_editor_property("override_output_directory", True)
            n.set_editor_property("output_directory", unreal.DirectoryPath(output_dir))
        eal.save_loaded_asset(g, False)
        out["unexpected_add"].append(_disk(graph_copy))
        q = unreal.get_editor_subsystem(unreal.MoviePipelineQueueSubsystem).get_queue()
        for j in list(q.get_jobs()):
            if j.job_name == job_name:
                q.delete_job(j)
        job = q.allocate_new_job(unreal.MoviePipelineExecutorJob)
        job.job_name = job_name
        job.sequence = unreal.SoftObjectPath(sequence + "." + sequence.rsplit("/", 1)[-1])
        job.map = unreal.SoftObjectPath(map + "." + map.rsplit("/", 1)[-1])
        job.set_graph_preset(g)
        job.set_is_enabled(False)          # Hong enables the one he wants
        out["jobs"] = [(j.job_name, j.is_enabled(), j.get_graph_preset().get_name() if j.get_graph_preset() else None)
                       for j in q.get_jobs()]
        out["ok"] = True
    finally:
        cdo.set_editor_property("bSCCAutoAddNewFiles", prev)
    json.dump(out, open(result_file, "w", encoding="utf-8"), default=str, indent=1)
    return out
