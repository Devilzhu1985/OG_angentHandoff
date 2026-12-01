import json, unreal
def run(result_file=None, **_):
    s=unreal.get_editor_subsystem(unreal.LevelSequenceEditorSubsystem)
    out={"ok":True,"lines":[],"lses":[m for m in dir(s) if not m.startswith('_') and m not in dir(unreal.Object)],
         "lselib":[m for m in dir(unreal.LevelSequenceEditorBlueprintLibrary) if not m.startswith('_')][:80],
         "ccm":[m for m in dir(unreal.ChaosCacheManager) if not m.startswith('_') and m not in dir(unreal.Actor)],
         "ccsec":[m for m in dir(unreal.MovieSceneChaosCacheSection) if not m.startswith('_') and m not in dir(unreal.MovieSceneSection)],
         "params":[m for m in dir(unreal.MovieSceneChaosCacheParams) if not m.startswith('_')][:40],
         "open_seq": str(unreal.LevelSequenceEditorBlueprintLibrary.get_current_level_sequence())}
    json.dump(out,open(result_file,"w"),indent=1,default=str); return out
