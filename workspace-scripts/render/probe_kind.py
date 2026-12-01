import json, unreal
def run(result_file=None, seq="", **_):
    s=unreal.EditorAssetLibrary.load_asset(seq); out={"ok":True,"lines":[]}
    E=unreal.MovieSceneSequenceExtensions
    try: out["spawnables"]=[str(x.get_display_name()) for x in E.get_spawnables(s)]
    except Exception as e: out["sp_err"]=str(e)
    try: out["possessables"]=[str(x.get_display_name()) for x in E.get_possessables(s)]
    except Exception as e: out["po_err"]=str(e)
    w=unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    try:
        for x in s.get_bindings():
            if str(x.get_display_name())=="BP_Whole_001_test":
                r=s.locate_bound_objects(x, w) if hasattr(s,'locate_bound_objects') else None
                out["locate"]=[o.get_path_name() for o in r] if r else r
    except Exception as e: out["loc_err"]=str(e)
    json.dump(out,open(result_file,"w"),indent=1,default=str); return out
