"""[runs INSIDE Unreal] Make a level-placed (possessable) copy of a spawnable character binding in a sub-sequence,
copy its Transform track + child CharacterMesh0 tracks (skeletal animation, events), and deactivate the old binding's
spawn section. Does NOT save (caller verifies, then saves). params: root, shot_seq, sub_seq, binding_name, new_label,
dry_run"""
import json
import unreal


def _sections(seq):
    for t in seq.get_tracks():
        for s in t.get_sections():
            if hasattr(s, "get_sequence") and s.get_sequence():
                yield s


def _copy_range(src, dst):
    if src.has_start_frame():
        dst.set_start_frame(src.get_start_frame())
    else:
        dst.set_start_frame_bounded(False)
    if src.has_end_frame():
        dst.set_end_frame(src.get_end_frame())
    else:
        dst.set_end_frame_bounded(False)


def _copy_channels(src, dst, log):
    sc, dc = src.get_all_channels(), dst.get_all_channels()
    n = 0
    for a, b in zip(sc, dc):
        for k in list(b.get_keys()):
            b.remove_key(k)
        try:
            if hasattr(a, "get_default") and a.has_default():
                b.set_default(a.get_default())
        except Exception:
            pass
        for k in a.get_keys():
            t = k.get_time()
            try:
                nk = b.add_key(t.frame_number, k.get_value(), t.sub_frame)
            except TypeError:
                nk = b.add_key(t, k.get_value())
            for g, s_ in (("get_interpolation_mode", "set_interpolation_mode"), ("get_tangent_mode", "set_tangent_mode"),
                          ("get_arrive_tangent", "set_arrive_tangent"), ("get_leave_tangent", "set_leave_tangent"),
                          ("get_arrive_tangent_weight", "set_arrive_tangent_weight"),
                          ("get_leave_tangent_weight", "set_leave_tangent_weight"),
                          ("get_tangent_weight_mode", "set_tangent_weight_mode")):
                if hasattr(k, g) and hasattr(nk, s_):
                    try:
                        getattr(nk, s_)(getattr(k, g)())
                    except Exception:
                        pass
            n += 1
    return n


def _copy_track(src_track, dst_binding, log):
    t = dst_binding.add_track(src_track.get_class())
    try:
        t.set_display_name(src_track.get_display_name())
    except Exception:
        pass
    for s in src_track.get_sections():
        ns = t.add_section()
        _copy_range(s, ns)
        for k in ("params", "blend_type", "row_index", "pre_roll_frames", "post_roll_frames", "completion_mode"):
            try:
                ns.set_editor_property(k, s.get_editor_property(k))
            except Exception:
                pass
        try:
            ns.set_is_active(s.is_active())
        except Exception:
            pass
        nk = _copy_channels(s, ns, log)
        log("copied %s section %s keys=%d" % (src_track.get_class().get_name(), s.get_class().get_name(), nk))
    return t


def run(result_file=None, root="", shot_seq="", sub_seq="", binding_name="", new_label="", dry_run=True, **_):
    out = {"ok": False, "lines": []}
    log = out["lines"].append
    lib = unreal.LevelSequenceEditorBlueprintLibrary
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    w = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    root_seq = unreal.EditorAssetLibrary.load_asset(root)
    shot = next(s for s in _sections(root_seq) if s.get_sequence().get_name() == shot_seq)
    sub = next(s for s in _sections(shot.get_sequence()) if s.get_sequence().get_name() == sub_seq)
    anim = sub.get_sequence()
    old = next(b for b in anim.get_bindings() if str(b.get_display_name()) == binding_name)
    oid = old.get_id()
    kids = []
    for b in anim.get_bindings():
        try:
            p = b.get_parent()
            if p and str(p.get_display_name()) == binding_name and str(b.get_display_name()) != binding_name:
                kids.append(b)
        except Exception:
            pass
    out["old_children"] = [str(k.get_display_name()) for k in kids]
    lib.focus_level_sequence(shot)
    lib.focus_level_sequence(sub)
    lib.set_current_time(100)
    lib.refresh_current_level_sequence()
    bound = unreal.SequencerTools.get_bound_objects(w, anim, [old], anim.get_playback_range())
    inst = bound[0].bound_objects[0] if bound and bound[0].bound_objects else None
    out["spawned_instance"] = inst.get_path_name() if inst else None
    if dry_run or not inst:
        out["ok"] = bool(inst)
        json.dump(out, open(result_file, "w"), default=str, indent=1)
        return out
    # 1. level copy of the spawned instance
    new = eas.duplicate_actor(inst, w)
    new.set_actor_label(new_label)
    out["new_actor"] = {"path": new.get_path_name(), "package": new.get_package().get_name(),
                        "class": new.get_class().get_name()}
    # 2. possessable binding + child component binding
    nb = anim.add_possessable(new)
    nb.set_display_name(new_label)
    out["new_binding_ok"] = bool(nb.get_id() != oid)
    for t in old.get_tracks():
        if t.get_class().get_name() == "MovieSceneSpawnTrack":
            continue
        _copy_track(t, nb, log)
    for k in kids:
        comp_name = str(k.get_display_name())
        comp = next((c for c in new.get_components_by_class(unreal.ActorComponent) if c.get_name() == comp_name), None)
        if not comp:
            log("no component %s on copy" % comp_name)
            continue
        cb = anim.add_possessable(comp)
        for t in k.get_tracks():
            _copy_track(t, cb, log)
        log("child %s copied (%d tracks)" % (comp_name, len(k.get_tracks())))
    # 3. disable the old spawnable (section inactive, data kept)
    for t in old.get_tracks():
        if t.get_class().get_name() == "MovieSceneSpawnTrack":
            for s in t.get_sections():
                s.set_is_active(False)
            log("old spawn section deactivated")
    lib.refresh_current_level_sequence()
    out["new_tracks"] = [t.get_class().get_name() for t in nb.get_tracks()]
    out["anim_dirty"] = anim.get_package().is_dirty() if hasattr(anim.get_package(), "is_dirty") else "?"
    out["ok"] = True
    json.dump(out, open(result_file, "w", encoding="utf-8"), default=str, indent=1)
    return out
