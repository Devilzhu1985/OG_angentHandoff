import json, unreal
def run(result_file=None, label="", **_):
    w=unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world(); out={"ok":True,"lines":[]}
    a=[x for x in unreal.GameplayStatics.get_all_actors_of_class(w,unreal.Actor) if x.get_actor_label()==label]
    if not a: out["lines"].append("not found"); json.dump(out,open(result_file,"w")); return out
    a=a[0]
    o,e=a.get_actor_bounds(False)
    out["actor"]={"loc":[round(v) for v in a.get_actor_location().to_tuple()],"bounds_ext":[round(v) for v in e.to_tuple()],"hidden_ed":a.is_hidden_ed(),"hidden_game":a.get_editor_property("hidden"),"temp_hidden":a.is_temporarily_hidden_in_editor() if hasattr(a,'is_temporarily_hidden_in_editor') else None,"attached_to":a.get_attach_parent_actor().get_actor_label() if a.get_attach_parent_actor() else None}
    comps=[]
    for c in a.get_components_by_class(unreal.PrimitiveComponent):
        d={"name":c.get_name(),"cls":c.get_class().get_name(),"visible":c.is_visible(),"hidden_in_game":c.get_editor_property("hidden_in_game")}
        if isinstance(c,unreal.SkinnedMeshComponent):
            try: m=c.get_skinned_asset(); d["mesh"]=m.get_path_name() if m else None
            except Exception:
                try: m=c.get_editor_property("skeletal_mesh"); d["mesh"]=m.get_path_name() if m else None
                except Exception as ex: d["mesh_err"]=str(ex)[:80]
            try: d["leader"]=c.get_editor_property("leader_pose_component").get_name() if c.get_editor_property("leader_pose_component") else None
            except Exception: pass
        if 'Cloth' in d["cls"]:
            try: d["asset"]=str(c.get_editor_property("asset"))
            except Exception: pass
        comps.append(d)
    out["comps"]=comps
    json.dump(out,open(result_file,"w"),indent=1,default=str); return out
