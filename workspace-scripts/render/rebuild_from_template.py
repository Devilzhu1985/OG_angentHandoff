"""[runs INSIDE Unreal] Replace the possessable copy's actor with a clean actor built from the spawnable's object
TEMPLATE (what Convert to Possessable does), keeping the existing possessable binding + tracks: rebind the binding to
the new actor and its CharacterMesh0 child, delete the old duplicated actor. Saves nothing.
params: seq, old_spawnable, copy_label, dry_run"""
import json
import unreal


def run(result_file=None, seq="", old_spawnable="", copy_label="", dry_run=True, **_):
    out = {"ok": False, "lines": []}
    log = out["lines"].append
    s = unreal.EditorAssetLibrary.load_asset(seq)
    w = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    lses = unreal.get_editor_subsystem(unreal.LevelSequenceEditorSubsystem)
    ob = next(b for b in s.get_bindings() if str(b.get_display_name()) == old_spawnable)
    nb = next(b for b in s.get_bindings() if str(b.get_display_name()) == copy_label)
    tmpl = None
    for fn in ("get_object_template",):
        if hasattr(ob, fn):
            try:
                tmpl = getattr(ob, fn)()
            except Exception as e:
                log("%s: %s" % (fn, e))
    if tmpl is None:
        try:
            tmpl = unreal.MovieSceneBindingExtensions.get_object_template(ob)
        except Exception as e:
            log("ext get_object_template: %s" % e)
    out["template"] = tmpl.get_path_name() if tmpl else None
    if tmpl:
        out["template_meshes"] = [(c.get_name(), c.get_class().get_name()) for c in
                                  tmpl.get_components_by_class(unreal.SkinnedMeshComponent)][:30]
    old_copy = [a for a in unreal.GameplayStatics.get_all_actors_of_class(w, unreal.Actor) if a.get_actor_label() == copy_label]
    out["old_copy_meshes"] = [(c.get_name(), c.get_class().get_name()) for c in
                              old_copy[0].get_components_by_class(unreal.SkinnedMeshComponent)][:30] if old_copy else None
    if dry_run or not tmpl:
        out["ok"] = bool(tmpl)
        json.dump(out, open(result_file, "w"), default=str, indent=1)
        return out
    xf = old_copy[0].get_actor_transform() if old_copy else unreal.Transform()
    new = eas.duplicate_actor(tmpl, w)
    new.set_actor_transform(xf, False, True)
    new.set_actor_label(copy_label + "_tmp")
    # rebind possessable + child component
    lses.replace_binding_with_actors([new], nb)
    kid = next((b for b in s.get_bindings() if b.get_parent() and str(b.get_parent().get_display_name()) == copy_label
                and str(b.get_display_name()) == "CharacterMesh0"), None)
    if kid:
        comp = next((c for c in new.get_components_by_class(unreal.ActorComponent) if c.get_name() == "CharacterMesh0"), None)
        try:
            lses.rebind_component([kid], unreal.Name("CharacterMesh0"))
            log("rebind_component CharacterMesh0")
        except Exception as e:
            log("rebind_component: %s" % e)
    for a in old_copy:
        eas.destroy_actor(a)
    new.set_actor_label(copy_label)
    lib = unreal.LevelSequenceEditorBlueprintLibrary
    lib.set_current_time(300)
    lib.refresh_current_level_sequence()
    r = unreal.SequencerTools.get_bound_objects(w, s, [nb], s.get_playback_range())
    out["bound_now"] = [[o.get_path_name()[-70:] for o in x.bound_objects] for x in r]
    if kid:
        r2 = unreal.SequencerTools.get_bound_objects(w, s, [kid], s.get_playback_range())
        out["kid_bound"] = [[o.get_path_name()[-70:] for o in x.bound_objects] for x in r2]
    out["new_loc"] = [round(v) for v in new.get_actor_location().to_tuple()]
    out["new_package"] = new.get_package().get_name()
    out["ok"] = True
    json.dump(out, open(result_file, "w", encoding="utf-8"), default=str, indent=1)
    return out
