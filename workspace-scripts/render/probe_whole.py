import json, unreal
def run(result_file=None, **_):
    w=unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world(); out={"ok":True,"lines":[]}
    for a in unreal.GameplayStatics.get_all_actors_of_class(w, unreal.Actor):
        if a.get_actor_label().startswith("BP_Whole") or a.get_actor_label().startswith("BP_Cutscene_Character"):
            d={"name":a.get_name(),"flags_transient":a.get_package().get_name().startswith('/Temp') , "is_editor_only":a.is_editor_only_actor() if hasattr(a,'is_editor_only_actor') else None}
            try: d["tags"]=[str(t) for t in a.tags]
            except Exception: pass
            for k in ("is_spatially_loaded","b_is_spatially_loaded"):
                try: d[k]=a.get_editor_property(k)
                except Exception: pass
            try: d["hidden_ed"]=a.is_hidden_ed()
            except Exception: pass
            try: d["transient"]=unreal.SystemLibrary.is_valid(a) and ('Transient' in str(a.get_outer().get_path_name()))
            except Exception: pass
            out[a.get_actor_label()]=d
    json.dump(out,open(result_file,"w"),indent=1,default=str); return out
