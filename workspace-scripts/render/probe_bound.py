import json, unreal
def run(result_file=None, root="", seq="", names=None, **_):
    w=unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    s=unreal.EditorAssetLibrary.load_asset(seq); out={"ok":True,"lines":[],"rows":{}}
    lses=unreal.get_editor_subsystem(unreal.LevelSequenceEditorSubsystem)
    for b in s.get_bindings():
        n=str(b.get_display_name())
        if n not in (names or []): continue
        d={}
        try: d["custom"]=str(lses.get_custom_binding_type(b))
        except Exception as e: d["custom_err"]=str(e)[:100]
        try:
            r=unreal.SequencerTools.get_bound_objects(w, s, [b], s.get_playback_range())
            d["bound"]=[[o.get_path_name() for o in x.bound_objects] for x in r]
        except Exception as e: d["bound_err"]=str(e)[:150]
        try:
            d["spawn_sections"]=[(x.get_start_frame(),x.get_end_frame()) for t in b.get_tracks() if t.get_class().get_name()=='MovieSceneSpawnTrack' for x in t.get_sections()]
        except Exception as e: d["sp_err"]=str(e)
        out["rows"][n]=d
    lvl=[(a.get_actor_label(),a.get_package().get_name(),a.get_actor_location().to_tuple()) for a in unreal.GameplayStatics.get_all_actors_of_class(w, unreal.Actor) if a.get_actor_label().startswith("BP_Whole") or a.get_actor_label().startswith("BP_Cutscene_Character")]
    out["level"]=lvl
    json.dump(out,open(result_file,"w"),indent=1,default=str); return out
