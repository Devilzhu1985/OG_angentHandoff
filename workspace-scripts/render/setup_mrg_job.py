"""[runs INSIDE Unreal] Movie Render GRAPH job for a LevelSequence in the editor's Movie Render Queue.

mode="inspect": list the nodes of `graph` (class, overridden output dir / resolution / fps / file name / samples) and
                the editor queue's current jobs. Changes nothing.
mode="setup":   duplicate `graph` -> `graph_copy` (sandbox, only if it doesn't exist), set the copy's Global Output
                Settings output directory (+ optional fps), add/replace a job `job_name` (sequence + map, graph preset
                = the copy) in the editor queue, optionally save a queue asset `save_queue_to` (sandbox). Never renders.
The source graph is never modified.
params: mode, graph, graph_copy, sequence, map, job_name, output_dir, fps=None, save_queue_to=""
"""
import json
import os
import unreal

SANDBOX = "/Game/Developers/hongczhu/"
_CDO = "/Script/UnrealEd.Default__EditorLoadingSavingSettings"


def _s(v):
    if isinstance(v, (int, float, bool, str)) or v is None:
        return v
    if hasattr(v, "get_path_name"):
        return v.get_path_name()
    return str(v)


def _disk(path):
    content = unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_content_dir())
    return os.path.normpath(os.path.join(content, *path.split(".")[0][len("/Game/"):].split("/")) + ".uasset")


def _nodes(g):
    out = []
    nodes = []
    for b in g.get_branch_names():
        nodes += list(g.get_nodes_for_branch(unreal.MovieGraphNode, str(b)))
    for n in nodes:
        d = {"cls": n.get_class().get_name()}
        for k in ("output_directory", "output_resolution", "output_frame_rate", "file_name_format", "temporal_sample_count",
                  "spatial_sample_count", "num_warm_up_frames", "layer_name", "anti_aliasing_method", "shutter_timing",
                  "scalability_quality_level"):
            try:
                v = n.get_editor_property(k)
                if not (k + "_ok") in d:
                    d[k] = _s(v)
                try:
                    d["ov_" + k] = bool(n.get_editor_property("override_" + k))
                except Exception:
                    pass
            except Exception:
                pass
        try:
            d["label"] = str(n.get_editor_property("label"))
        except Exception:
            pass
        out.append(d)
    return out


def run(result_file=None, mode="inspect", graph="", graph_copy="", sequence="", map="", job_name="", output_dir="",
        fps=None, save_queue_to="", **_):
    out = {"ok": False, "lines": []}
    log = out["lines"].append
    if not hasattr(unreal, "MoviePipelineQueueSubsystem"):
        log("Movie Render Queue plugin not loaded")
        json.dump(out, open(result_file, "w"), default=str)
        return out
    sub = unreal.get_editor_subsystem(unreal.MoviePipelineQueueSubsystem)
    queue = sub.get_queue()
    out["queue_jobs"] = [(j.job_name, _s(j.sequence)) for j in queue.get_jobs()]
    out["world"] = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world().get_path_name()
    eal = unreal.EditorAssetLibrary
    src = eal.load_asset(graph)
    out["graph_nodes"] = _nodes(src) if src else "graph not loadable"
    if mode == "inspect":
        out["ok"] = bool(src)
        json.dump(out, open(result_file, "w", encoding="utf-8"), default=str, indent=1)
        return out
    if sub.is_rendering():
        log("a render is running - refused")
        json.dump(out, open(result_file, "w"), default=str)
        return out
    for p in (graph_copy, save_queue_to):
        if p and not p.startswith(SANDBOX):
            log("refused: %s outside sandbox" % p)
            json.dump(out, open(result_file, "w"), default=str)
            return out
    cdo = unreal.find_object(None, _CDO)
    prev = bool(cdo.get_editor_property("bSCCAutoAddNewFiles"))
    cdo.set_editor_property("bSCCAutoAddNewFiles", False)
    out["unexpected_add"] = []
    try:
        g = eal.load_asset(graph_copy) if eal.does_asset_exist(graph_copy) else eal.duplicate_asset(graph, graph_copy)
        n_set = 0
        for n in g.get_nodes_for_branch(unreal.MovieGraphGlobalOutputSettingNode, "Globals"):
            if True:
                if output_dir:
                    n.set_editor_property("override_output_directory", True)
                    n.set_editor_property("output_directory", unreal.DirectoryPath(output_dir))
                if fps:
                    n.set_editor_property("override_output_frame_rate", True)
                    n.set_editor_property("output_frame_rate", unreal.FrameRate(int(fps), 1))
                n_set += 1
        log("global output nodes updated: %d" % n_set)
        eal.save_loaded_asset(g, False)
        out["unexpected_add"].append(_disk(graph_copy))
        out["copy_nodes"] = _nodes(g)
        for j in list(queue.get_jobs()):
            if j.job_name == job_name:
                queue.delete_job(j)
                log("replaced earlier job %s" % job_name)
        job = queue.allocate_new_job(unreal.MoviePipelineExecutorJob)
        job.job_name = job_name
        seq = eal.load_asset(sequence)
        job.sequence = unreal.SoftObjectPath(seq.get_path_name())
        job.map = unreal.SoftObjectPath(map if "." in map else "%s.%s" % (map, map.rsplit("/", 1)[-1]))
        job.set_graph_preset(g)
        out["job"] = {"name": job.job_name, "seq": _s(job.sequence), "map": _s(job.map), "graph": _s(job.get_graph_preset())}
        if save_queue_to:
            folder, name = save_queue_to.rsplit("/", 1)
            qa = eal.load_asset(save_queue_to) if eal.does_asset_exist(save_queue_to) else \
                unreal.AssetToolsHelpers.get_asset_tools().create_asset(name, folder, unreal.MoviePipelineQueue, None)
            qa.copy_from(queue)
            for jj in list(qa.get_jobs()):
                if jj.job_name != job_name:
                    qa.delete_job(jj)
            out["saved_queue"] = bool(eal.save_loaded_asset(qa, False))
            out["unexpected_add"].append(_disk(save_queue_to))
        out["ok"] = True
    finally:
        cdo.set_editor_property("bSCCAutoAddNewFiles", prev)
    out["queue_jobs_after"] = [(j.job_name, _s(j.sequence)) for j in queue.get_jobs()]
    if result_file:
        json.dump(out, open(result_file, "w", encoding="utf-8"), default=str, indent=1)
    return out
