import json, unreal
def run(result_file=None, **_):
    out={"ok":True,"lines":[],"elsu":[m for m in dir(unreal.EditorLoadingAndSavingUtils) if not m.startswith('_')],
         "sc":[m for m in dir(unreal.SourceControl) if not m.startswith('_')]}
    w=unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    n=0
    for a in unreal.GameplayStatics.get_all_actors_of_class(w, unreal.StaticMeshActor):
        sm=a.static_mesh_component.static_mesh
        if sm and 'GroundPebble' in sm.get_path_name(): n+=1
    out["pebble_actors_in_world"]=n
    out["mesh_in_memory"]=bool(unreal.find_object(None,"/Game/PW/Art/Env/ThirdParty/Ground/GroundPebbleA/SM_GroundPebble_A.SM_GroundPebble_A"))
    json.dump(out,open(result_file,"w")); return out
