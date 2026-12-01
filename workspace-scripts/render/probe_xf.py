import json, unreal
def run(result_file=None, seq="", names=None, **_):
    s=unreal.EditorAssetLibrary.load_asset(seq); out={"ok":True,"lines":[]}
    w=unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    for b in s.get_bindings():
        n=str(b.get_display_name())
        if n not in names: continue
        d={}
        try:
            r=unreal.SequencerTools.get_bound_objects(w, s, [b], s.get_playback_range()); d["bound"]=[[o.get_path_name()[-60:] for o in x.bound_objects] for x in r]
        except Exception as e: d["bound_err"]=str(e)[:100]
        for t in b.get_tracks():
            if 'Transform' in t.get_class().get_name():
                sec=t.get_sections()[0]
                d["ch"]={str(c.get_name()):[(k.get_time().frame_number.value, round(k.get_value(),1)) for k in c.get_keys()][:3] for c in sec.get_all_channels()[:3]}
                try: d["defaults"]=[ (str(c.get_name()), c.get_default() if c.has_default() else None) for c in sec.get_all_channels()[:3]]
                except Exception as e: d["def_err"]=str(e)
        out[n]=d
    json.dump(out,open(result_file,"w"),indent=1,default=str); return out
