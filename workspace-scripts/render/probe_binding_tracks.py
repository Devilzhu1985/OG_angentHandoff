"""[runs INSIDE Unreal] Inspect the tracks/sections of a binding (and its child bindings) in detail so they can be
copied to a new possessable. Read-only. params: seq, binding_name"""
import json
import unreal


def _sec(s):
    d = {"cls": s.get_class().get_name()}
    try:
        d["range"] = [s.get_start_frame() if s.has_start_frame() else None, s.get_end_frame() if s.has_end_frame() else None]
    except Exception:
        pass
    try:
        d["active"] = s.is_active()
    except Exception:
        pass
    for k in ("params", "constraint_binding_id", "attach_socket_name", "attach_component_name", "attach_rule",
              "detach_rule", "row_index", "pre_roll_frames", "post_roll_frames", "blend_type"):
        try:
            v = s.get_editor_property(k)
            if k == "params":
                p = {}
                for kk in ("animation", "start_frame_offset", "end_frame_offset", "play_rate", "reverse", "slot_name",
                           "weight", "first_loop_start_frame_offset", "skip_anim_notifiers", "force_custom_mode",
                           "linear_blend_weight"):
                    try:
                        vv = v.get_editor_property(kk)
                        p[kk] = vv.get_path_name() if hasattr(vv, "get_path_name") else str(vv)
                    except Exception:
                        pass
                d["params"] = p
            else:
                d[k] = str(v)
        except Exception:
            pass
    try:
        chans = s.get_all_channels()
        d["channels"] = [(str(c.get_name()), len(c.get_keys())) for c in chans][:12]
    except Exception:
        pass
    return d


def run(result_file=None, seq="", binding_name="", **_):
    s = unreal.EditorAssetLibrary.load_asset(seq)
    out = {"ok": True, "lines": [], "bindings": {}}
    parent = next(b for b in s.get_bindings() if str(b.get_display_name()) == binding_name)
    todo = [parent] + list(parent.get_child_possessables())
    for b in todo:
        out["bindings"][str(b.get_display_name())] = [
            {"track": t.get_class().get_name(), "name": str(t.get_display_name()), "sections": [_sec(x) for x in t.get_sections()]}
            for t in b.get_tracks()]
    # child possessables may not be linked via get_child_possessables; also scan by parent id
    pid = parent.get_id()
    for b in s.get_bindings():
        try:
            if b.get_parent().get_id() == pid and str(b.get_display_name()) not in out["bindings"]:
                out["bindings"][str(b.get_display_name()) + " (child)"] = [
                    {"track": t.get_class().get_name(), "name": str(t.get_display_name()),
                     "sections": [_sec(x) for x in t.get_sections()]} for t in b.get_tracks()]
        except Exception:
            pass
    try:
        out["package_read_only"] = not unreal.EditorAssetLibrary.checkout_loaded_asset if False else None
    except Exception:
        pass
    json.dump(out, open(result_file, "w", encoding="utf-8"), default=str, indent=1)
    return out
