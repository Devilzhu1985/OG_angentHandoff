import json, unreal
def run(result_file=None, **_):
    w=unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world(); out={"ok":True,"lines":[],"rows":[]}
    for a in unreal.GameplayStatics.get_all_actors_of_class(w, unreal.Actor):
        cl=[c for c in a.get_components_by_class(unreal.ActorComponent) if 'Cloth' in c.get_class().get_name()]
        if not cl: continue
        r={"actor":a.get_actor_label(),"cls":a.get_class().get_name(),"pkg":a.get_package().get_name(),"comps":[]}
        for c in cl:
            d={"name":c.get_name(),"cls":c.get_class().get_name()}
            for k in ("asset","cloth_asset","visible","hidden_in_game","b_hidden_in_game"):
                try: v=c.get_editor_property(k); d[k]=v.get_path_name() if hasattr(v,'get_path_name') else str(v)
                except Exception: pass
            try: d["sim_enabled"]=str(c.is_simulation_enabled())
            except Exception: pass
            try: d["attach_parent"]=c.get_attach_parent().get_name() if c.get_attach_parent() else None
            except Exception: pass
            r["comps"].append(d)
        out["rows"].append(r)
    json.dump(out,open(result_file,"w"),indent=1,default=str); return out
