import json, unreal
KEYS=("constraint_binding_id","attach_socket_name","attach_component_name","attachment_location_rule","attachment_rotation_rule","attachment_scale_rule","detachment_location_rule","detachment_rotation_rule","detachment_scale_rule","full_restore_state")
def run(result_file=None, seq="", old="", new="", **_):
    s=unreal.EditorAssetLibrary.load_asset(seq); out={"ok":False,"lines":[]}
    b={str(x.get_display_name()):x for x in s.get_bindings() if str(x.get_display_name()) in (old,new)}
    os_=[t for t in b[old].get_tracks() if t.get_class().get_name()=="MovieScene3DAttachTrack"][0].get_sections()[0]
    ns=[t for t in b[new].get_tracks() if t.get_class().get_name()=="MovieScene3DAttachTrack"][0].get_sections()[0]
    for k in KEYS:
        try:
            v=os_.get_editor_property(k); ns.set_editor_property(k,v)
            out["lines"].append("%s = %s"%(k, v.export_text() if hasattr(v,'export_text') else str(v)))
        except Exception as e: out["lines"].append("%s: %s"%(k,str(e)[:80]))
    try:
        gid=os_.get_editor_property("constraint_binding_id")
        out["attach_target_guid"]=str(gid.get_editor_property("guid")) if hasattr(gid,'get_editor_property') else None
        for x in s.get_bindings():
            if str(x.get_id())==out["attach_target_guid"]: out["attach_target"]=str(x.get_display_name())
    except Exception as e: out["gid_err"]=str(e)
    lib=unreal.LevelSequenceEditorBlueprintLibrary
    lib.set_current_time(300); lib.refresh_current_level_sequence()
    w=unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    out["actors"]=[(a.get_actor_label(),[round(x) for x in a.get_actor_location().to_tuple()], a.get_attach_parent_actor().get_actor_label() if a.get_attach_parent_actor() else None) for a in unreal.GameplayStatics.get_all_actors_of_class(w,unreal.Actor) if a.get_actor_label().startswith("BP_Cutscene_Character")]
    out["ok"]=True
    json.dump(out,open(result_file,"w"),indent=1,default=str); return out
