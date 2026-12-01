"""[runs INSIDE Unreal] Read-only: LevelSequence summary (range, rates, camera cuts, sub/shot tracks, bound
possessables) + MRQ preset/queue assets in a folder (settings + key properties)."""
import json
import unreal


def _s(v):
    if isinstance(v, (int, float, bool, str)) or v is None:
        return v
    if hasattr(v, "get_path_name"):
        return v.get_path_name()
    return str(v)


def _seq(seq, depth=0, out=None):
    d = {"path": seq.get_path_name()}
    try:
        d["display_rate"] = _s(seq.get_display_rate())
        d["tick_rate"] = _s(seq.get_tick_resolution())
        d["start"] = seq.get_playback_start()
        d["end"] = seq.get_playback_end()
    except Exception as e:
        d["range_err"] = str(e)
    d["tracks"] = []
    for t in seq.get_tracks():
        td = {"cls": t.get_class().get_name(), "name": str(t.get_display_name())}
        secs = []
        for s in t.get_sections():
            sd = {"cls": s.get_class().get_name()}
            try:
                sd["start"] = s.get_start_frame()
                sd["end"] = s.get_end_frame()
            except Exception:
                pass
            if hasattr(s, "get_sequence"):
                sub = s.get_sequence()
                sd["sub"] = sub.get_path_name() if sub else None
                if sub and depth < 2:
                    sd["sub_info"] = _seq(sub, depth + 1)
            if s.get_class().get_name() == "MovieSceneCameraCutSection":
                try:
                    b = s.get_camera_binding_id()
                    sd["camera_guid"] = str(b.get_editor_property("guid"))
                except Exception:
                    pass
            secs.append(sd)
        td["sections"] = secs
        d["tracks"].append(td)
    d["bindings"] = []
    for b in seq.get_bindings():
        try:
            d["bindings"].append({"name": str(b.get_display_name()), "cls": _s(b.get_possessed_object_class()),
                                  "tracks": [t.get_class().get_name() for t in b.get_tracks()]})
        except Exception:
            d["bindings"].append({"name": str(b.get_display_name())})
    return d


def _cfg(obj):
    d = {"class": obj.get_class().get_name()}
    if isinstance(obj, unreal.MoviePipelineConfigBase):
        st = []
        for s in obj.get_all_settings():
            sd = {"cls": s.get_class().get_name(), "enabled": s.is_enabled() if hasattr(s, "is_enabled") else None}
            for k in ("output_directory", "file_name_format", "output_resolution", "output_frame_rate",
                      "use_custom_frame_rate", "spatial_sample_count", "temporal_sample_count", "anti_aliasing_method",
                      "engine_warm_up_count", "render_warm_up_count", "use_camera_cut_for_warm_up",
                      "console_variables", "start_console_commands", "zero_pad_frame_numbers", "override_existing_output",
                      "custom_playback_range_start", "custom_playback_range_end", "use_custom_playback_range",
                      "quality", "encode_settings", "ffmpeg_executable_path"):
                try:
                    sd[k] = _s(s.get_editor_property(k))
                except Exception:
                    pass
            st.append(sd)
        d["settings"] = st
    if isinstance(obj, unreal.MoviePipelineQueue):
        d["jobs"] = []
        for j in obj.get_jobs():
            d["jobs"].append({"name": j.job_name, "sequence": _s(j.sequence), "map": _s(j.map),
                              "preset": _s(j.get_preset_origin()), "settings": _cfg(j.get_configuration())})
    return d


def run(result_file=None, sequence="", folder_assets=None, **_):
    out = {"ok": True, "lines": []}
    w = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    out["world"] = w.get_path_name()
    seq = unreal.EditorAssetLibrary.load_asset(sequence)
    out["seq"] = _seq(seq)
    out["assets"] = {}
    for a in folder_assets or []:
        o = unreal.EditorAssetLibrary.load_asset(a)
        out["assets"][a] = _cfg(o) if o else "not loadable"
    try:
        out["mrq_classes"] = [c for c in dir(unreal) if c.startswith("MoviePipeline")][:200]
    except Exception:
        pass
    if result_file:
        json.dump(out, open(result_file, "w", encoding="utf-8"), default=str, indent=1)
    return out
