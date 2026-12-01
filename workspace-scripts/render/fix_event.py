import json, unreal
def run(result_file=None, seq="", new_parent="", old_parent="", **_):
    s=unreal.EditorAssetLibrary.load_asset(seq); out={"ok":False,"lines":[]}
    def child(pname):
        for b in s.get_bindings():
            p=b.get_parent()
            if p and str(p.get_display_name())==pname and str(b.get_display_name())=="CharacterMesh0": return b
    ob, nb = child(old_parent), child(new_parent)
    ot=[t for t in ob.get_tracks() if t.get_class().get_name()=="MovieSceneEventTrack"][0]
    for t in [t for t in nb.get_tracks() if t.get_class().get_name()=="MovieSceneEventTrack"]:
        nb.remove_track(t)
    nt=nb.add_track(unreal.MovieSceneEventTrack)
    for k in ("event_position","fire_events_when_forwards","fire_events_when_backwards"):
        try: nt.set_editor_property(k, ot.get_editor_property(k))
        except Exception: pass
    for sec in ot.get_sections():
        if sec.get_class().get_name()=="MovieSceneEventRepeaterSection":
            ns=nt.add_event_repeater_section()
        else:
            ns=nt.add_event_trigger_section()
        ns.set_range(sec.get_start_frame(), sec.get_end_frame())
        try: ns.set_editor_property("event", sec.get_editor_property("event"))
        except Exception as e: out["lines"].append("event copy: %s"%e)
        out["lines"].append("%s -> %s %s"%(sec.get_class().get_name(), ns.get_class().get_name(), str(ns.get_editor_property("event").export_text())[:160] if sec.get_class().get_name()=="MovieSceneEventRepeaterSection" else ""))
    lib=unreal.LevelSequenceEditorBlueprintLibrary
    lib.set_current_time(300); lib.refresh_current_level_sequence()
    w=unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    out["actors"]=[(a.get_actor_label(),[round(x) for x in a.get_actor_location().to_tuple()]) for a in unreal.GameplayStatics.get_all_actors_of_class(w,unreal.Actor) if a.get_actor_label().startswith("BP_Cutscene_Character")]
    out["focused"]=lib.get_focused_level_sequence().get_name()
    out["ok"]=True
    json.dump(out,open(result_file,"w"),indent=1,default=str); return out
