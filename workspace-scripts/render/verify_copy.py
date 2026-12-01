import json, unreal
def secinfo(s):
    d={"cls":s.get_class().get_name(),"active":s.is_active()}
    try: d["range"]=[s.get_start_frame() if s.has_start_frame() else None, s.get_end_frame() if s.has_end_frame() else None]
    except Exception: pass
    try:
        p=s.get_editor_property("params"); d["anim"]=p.get_editor_property("animation").get_path_name() if p.get_editor_property("animation") else None
        for k in ("play_rate","first_loop_start_frame_offset","end_frame_offset","slot_name"): 
            try: d[k]=str(p.get_editor_property(k))
            except Exception: pass
    except Exception: pass
    try:
        e=s.get_editor_property("event"); d["event"]=str(e.export_text())[:300]
    except Exception as ex: pass
    return d
def run(result_file=None, seq="", names=None, **_):
    s=unreal.EditorAssetLibrary.load_asset(seq); out={"ok":True,"lines":[],"b":[]}
    for b in s.get_bindings():
        n=str(b.get_display_name()); p=b.get_parent()
        pn=str(p.get_display_name()) if p else ""
        if n in names or pn in names:
            out["b"].append({"name":n,"parent":pn,"tracks":[[t.get_class().get_name(),[secinfo(x) for x in t.get_sections()]] for t in b.get_tracks()]})
    w=unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    out["actors"]=[(a.get_actor_label(),a.get_actor_location().to_tuple()) for a in unreal.GameplayStatics.get_all_actors_of_class(w,unreal.Actor) if a.get_actor_label().startswith("BP_Cutscene_Character")]
    json.dump(out,open(result_file,"w"),indent=1,default=str); return out
