"""[runs INSIDE Unreal] Set up a Movie Render Queue job for a LevelSequence in the editor's MRQ queue (the one the
Movie Render Queue window shows), optionally save it as a queue asset in the sandbox, optionally start a local render.

Config source (pick one):
  source_queue = queue asset path -> copy the configuration of its first job (e.g. dannijia's Garage_RenderQueue_2k_30FPS)
  source_preset = MoviePipelinePrimaryConfig asset path -> used as preset origin (copied)
  source_graph  = MovieGraphConfig asset path -> Movie Render Graph job (UE5.4+)
Overrides (classic config only): output_dir, resolution [w, h], fps, file_name_format.
Never edits the source assets; never touches other jobs except earlier jobs with the same job_name (replaced).

params: sequence, map, job_name, source_queue|source_preset|source_graph, output_dir, resolution, fps,
        file_name_format="{sequence_name}.{frame_number}", save_queue_to="" (/Game/Developers/hongczhu/...),
        start=False, dry_run=False
"""
import json
import unreal


def _s(v):
    if isinstance(v, (int, float, bool, str)) or v is None:
        return v
    if hasattr(v, "get_path_name"):
        return v.get_path_name()
    return str(v)


def describe(cfg):
    out = []
    for st in cfg.get_all_settings():
        d = {"cls": st.get_class().get_name()}
        for k in ("output_directory", "file_name_format", "output_resolution", "output_frame_rate", "use_custom_frame_rate",
                  "spatial_sample_count", "temporal_sample_count", "anti_aliasing_method", "override_anti_aliasing",
                  "engine_warm_up_count", "render_warm_up_count", "use_camera_cut_for_warm_up", "render_warm_up_frames",
                  "use_custom_playback_range", "custom_start_frame", "custom_end_frame", "override_existing_output",
                  "zero_pad_frame_numbers", "handle_frame_count"):
            try:
                d[k] = _s(st.get_editor_property(k))
            except Exception:
                pass
        try:
            d["cvars"] = [(str(e.get_editor_property("name")), e.get_editor_property("value"))
                          for e in st.get_editor_property("cvars")]
        except Exception:
            pass
        out.append(d)
    return out


def run(result_file=None, sequence="", map="", job_name="", source_queue="", source_preset="", source_graph="",
        output_dir="", resolution=None, fps=None, file_name_format="{sequence_name}.{frame_number}",
        save_queue_to="", start=False, dry_run=False, **_):
    out = {"ok": False, "lines": []}
    log = out["lines"].append
    if not hasattr(unreal, "MoviePipelineQueueSubsystem"):
        log("Movie Render Queue plugin not loaded - enable MovieRenderPipeline and restart the editor")
        json.dump(out, open(result_file, "w"), default=str)
        return out
    sub = unreal.get_editor_subsystem(unreal.MoviePipelineQueueSubsystem)
    if sub.is_rendering():
        log("a render is already running")
        json.dump(out, open(result_file, "w"), default=str)
        return out
    queue = sub.get_queue()
    seq = unreal.EditorAssetLibrary.load_asset(sequence)
    if not seq:
        log("sequence not loadable")
        json.dump(out, open(result_file, "w"), default=str)
        return out
    out["existing_jobs"] = [(j.job_name, _s(j.sequence)) for j in queue.get_jobs()]
    if dry_run:
        if source_queue:
            q = unreal.EditorAssetLibrary.load_asset(source_queue)
            out["source_jobs"] = [{"name": j.job_name, "seq": _s(j.sequence), "map": _s(j.map),
                                   "preset": _s(j.get_preset_origin()), "settings": describe(j.get_configuration())}
                                  for j in q.get_jobs()]
        if source_preset:
            out["source_preset"] = describe(unreal.EditorAssetLibrary.load_asset(source_preset))
        out["ok"] = True
        json.dump(out, open(result_file, "w", encoding="utf-8"), default=str, indent=1)
        return out
    for j in list(queue.get_jobs()):
        if j.job_name == job_name:
            queue.delete_job(j)
            log("replaced earlier job %s" % job_name)
    job = queue.allocate_new_job(unreal.MoviePipelineExecutorJob)
    job.job_name = job_name or seq.get_name()
    job.sequence = unreal.SoftObjectPath(seq.get_path_name())
    job.map = unreal.SoftObjectPath(map if "." in map else "%s.%s" % (map, map.rsplit("/", 1)[-1]))
    if source_graph:
        job.set_graph_preset(unreal.EditorAssetLibrary.load_asset(source_graph))
        log("graph preset %s" % source_graph)
    else:
        if source_queue:
            q = unreal.EditorAssetLibrary.load_asset(source_queue)
            job.set_configuration(q.get_jobs()[0].get_configuration())
            log("config copied from first job of %s" % source_queue)
        elif source_preset:
            job.set_configuration(unreal.EditorAssetLibrary.load_asset(source_preset))
            log("config copied from preset %s" % source_preset)
        cfg = job.get_configuration()
        o = cfg.find_or_add_setting_by_class(unreal.MoviePipelineOutputSetting)
        if output_dir:
            o.set_editor_property("output_directory", unreal.DirectoryPath(output_dir))
        if resolution:
            o.set_editor_property("output_resolution", unreal.IntPoint(int(resolution[0]), int(resolution[1])))
        if fps:
            o.set_editor_property("use_custom_frame_rate", True)
            o.set_editor_property("output_frame_rate", unreal.FrameRate(int(fps), 1))
        if file_name_format:
            o.set_editor_property("file_name_format", file_name_format)
        o.set_editor_property("use_custom_playback_range", False)   # source job may carry another sequence's range
        o.set_editor_property("override_existing_output", False)
        if not cfg.find_setting_by_class(unreal.MoviePipelineDeferredPassBase):
            cfg.find_or_add_setting_by_class(unreal.MoviePipelineDeferredPassBase)
            log("added deferred render pass")
        outs = [s for s in cfg.get_all_settings() if "Output_" in s.get_class().get_name() or "Encoder" in s.get_class().get_name()]
        if not outs:
            cfg.find_or_add_setting_by_class(unreal.MoviePipelineImageSequenceOutput_PNG)
            log("added PNG output")
        out["job_settings"] = describe(cfg)
    out["job"] = {"name": job.job_name, "seq": _s(job.sequence), "map": _s(job.map)}
    if save_queue_to:
        if not save_queue_to.startswith("/Game/Developers/hongczhu/"):
            log("refused save outside sandbox")
        else:
            try:
                folder, name = save_queue_to.rsplit("/", 1)
                at = unreal.AssetToolsHelpers.get_asset_tools()
                existing = unreal.EditorAssetLibrary.load_asset(save_queue_to) if unreal.EditorAssetLibrary.does_asset_exist(save_queue_to) else None
                qa = existing or at.create_asset(name, folder, unreal.MoviePipelineQueue, None)
                qa.copy_from(queue)
                for jj in list(qa.get_jobs()):
                    if jj.job_name != job.job_name:
                        qa.delete_job(jj)
                out["saved_queue"] = bool(unreal.EditorAssetLibrary.save_loaded_asset(qa, False))
            except Exception as e:
                log("save queue failed: %s" % e)
    if start:
        sub.render_queue_with_executor(unreal.MoviePipelinePIEExecutor)
        log("render started (PIE executor)")
    out["ok"] = True
    if result_file:
        json.dump(out, open(result_file, "w", encoding="utf-8"), default=str, indent=1)
    return out
