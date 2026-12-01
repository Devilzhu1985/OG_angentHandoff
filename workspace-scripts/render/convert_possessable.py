"""[runs INSIDE Unreal] Convert a spawnable binding inside a sub-sequence of the open root sequence to a possessable.
Focuses root -> shot section -> sub section (by sequence name), converts the binding (by display name), reports.
Saves nothing (caller saves after checking). params: root, shot_seq, sub_seq, binding_name, dry_run"""
import json
import unreal


def _sections(seq):
    for t in seq.get_tracks():
        for s in t.get_sections():
            if hasattr(s, "get_sequence") and s.get_sequence():
                yield s


def run(result_file=None, root="", shot_seq="", sub_seq="", binding_name="", dry_run=True, **_):
    out = {"ok": False, "lines": []}
    log = out["lines"].append
    lib = unreal.LevelSequenceEditorBlueprintLibrary
    lses = unreal.get_editor_subsystem(unreal.LevelSequenceEditorSubsystem)
    root_seq = unreal.EditorAssetLibrary.load_asset(root)
    if lib.get_current_level_sequence() != root_seq:
        lib.open_level_sequence(root_seq)
        log("opened root in sequencer")
    shot = next((s for s in _sections(root_seq) if s.get_sequence().get_name() == shot_seq), None)
    sub = next((s for s in _sections(shot.get_sequence()) if s.get_sequence().get_name() == sub_seq), None) if shot else None
    if not sub:
        log("sub section not found")
        json.dump(out, open(result_file, "w"))
        return out
    anim = sub.get_sequence()
    b = next((x for x in anim.get_bindings() if str(x.get_display_name()) == binding_name), None)
    if not b:
        log("binding not found")
        json.dump(out, open(result_file, "w"))
        return out
    out["before"] = {"tracks": [t.get_class().get_name() for t in b.get_tracks()],
                     "children": [str(c.get_display_name()) for c in b.get_child_possessables()]}
    try:
        out["before"]["custom_type"] = str(lses.get_custom_binding_type(b))
    except Exception:
        pass
    lib.focus_level_sequence(shot)
    lib.focus_level_sequence(sub)
    lib.set_current_time(100)
    lib.refresh_current_level_sequence()
    w0 = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    try:
        r = unreal.SequencerTools.get_bound_objects(w0, anim, [b], anim.get_playback_range())
        out["bound_before"] = [[o.get_path_name() for o in x.bound_objects] for x in r]
    except Exception as e:
        out["bound_before_err"] = str(e)[:150]
    out["focused"] = lib.get_focused_level_sequence().get_name()
    if dry_run:
        out["ok"] = True
        json.dump(out, open(result_file, "w"), default=str, indent=1)
        return out
    lib.select_bindings([b])
    out["selected"] = [str(x.get_display_name()) for x in lib.get_selected_bindings()]
    nb = lses.convert_to_possessable(b)
    b2 = next((x for x in anim.get_bindings() if str(x.get_display_name()) == binding_name), None)
    out["after"] = {"tracks": [t.get_class().get_name() for t in b2.get_tracks()] if b2 else None,
                    "children": [str(c.get_display_name()) for c in b2.get_child_possessables()] if b2 else None,
                    "returned": str(nb)}
    w = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    try:
        objs = unreal.SequencerTools.get_bound_objects(w, anim, [b2], anim.get_playback_range()) if b2 else []
        out["bound"] = [[o.get_path_name() for o in r.bound_objects] for r in objs]
    except Exception as e:
        out["bound_err"] = str(e)
    acts = [a for a in unreal.GameplayStatics.get_all_actors_of_class(w, unreal.Actor)
            if a.get_actor_label().startswith(binding_name.rsplit("_", 1)[0])]
    out["level_actors"] = [(a.get_actor_label(), a.get_package().get_name()) for a in acts][:10]
    out["dirty"] = [p.get_name() for p in (unreal.EditorLoadingAndSavingUtils.get_dirty_content_packages() or [])] + \
                   [p.get_name() for p in (unreal.EditorLoadingAndSavingUtils.get_dirty_map_packages() or [])]
    out["ok"] = True
    json.dump(out, open(result_file, "w", encoding="utf-8"), default=str, indent=1)
    return out
