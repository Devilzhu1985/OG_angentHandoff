import json, unreal
def run(result_file=None, **_):
    names=[n for n in dir(unreal) if ('ChaosCache' in n or 'CacheManager' in n or 'CacheCollection' in n) ]
    out={"ok":True,"lines":[],"cache_types":names,
         "maestro":[n for n in dir(unreal) if 'Maestro' in n][:10],
         "ecache_mode":[m for m in dir(unreal.CacheMode) if m.isupper()] if hasattr(unreal,'CacheMode') else None,
         "start_mode":[m for m in dir(unreal.StartMode) if m.isupper()] if hasattr(unreal,'StartMode') else None}
    try:
        cc=unreal.load_class(None,"/Script/ChaosClothAssetEngine.ChaosClothComponent"); out["cloth_comp_class"]=bool(cc)
    except Exception as e: out["cloth_comp_err"]=str(e)
    try:
        bp=unreal.load_class(None,"/Game/OG2/Gameplay/Sequence/BP_Cutscene_Character.BP_Cutscene_Character_C")
        cdo=unreal.get_default_object(bp)
        out["char_components"]=[(c.get_name(),c.get_class().get_name()) for c in cdo.get_components_by_class(unreal.ActorComponent)][:30]
    except Exception as e: out["char_err"]=str(e)
    json.dump(out,open(result_file,"w"),indent=1,default=str); return out
