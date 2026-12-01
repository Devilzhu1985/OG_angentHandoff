import json, unreal
def run(result_file=None, seq="", name="", active=True, frame=300, **_):
    s=unreal.EditorAssetLibrary.load_asset(seq); out={"ok":True,"lines":[]}
    b=[x for x in s.get_bindings() if str(x.get_display_name())==name][0]
    for t in b.get_tracks():
        if t.get_class().get_name()=="MovieSceneSpawnTrack":
            for sec in t.get_sections(): sec.set_is_active(bool(active))
    lib=unreal.LevelSequenceEditorBlueprintLibrary; lib.set_current_time(frame); lib.refresh_current_level_sequence()
    w=unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    rows=[]
    for a in unreal.GameplayStatics.get_all_actors_of_class(w,unreal.Actor):
        if a.get_actor_label().startswith("BP_Cutscene_Character"):
            cm=a.get_component_by_class(unreal.SkeletalMeshComponent)
            rows.append({"label":a.get_actor_label(),"name":a.get_name(),"loc":[round(v) for v in a.get_actor_location().to_tuple()],
                         "registered":[ (c.get_name(), c.is_registered() if hasattr(c,'is_registered') else None) for c in a.get_components_by_class(unreal.SkinnedMeshComponent)][:6]})
    out["actors"]=rows
    json.dump(out,open(result_file,"w"),indent=1,default=str); return out
