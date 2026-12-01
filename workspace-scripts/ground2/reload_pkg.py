import json, unreal
def run(result_file=None, package="", **_):
    out={"ok":False,"lines":[]}
    obj=unreal.find_object(None, package+"."+package.rsplit("/",1)[-1])
    if not obj:
        out["lines"].append("not in memory"); json.dump(out,open(result_file,"w")); return out
    mode=None
    for n in ("ASSUME_POSITIVE","AssumePositive"):
        mode=getattr(unreal.ReloadPackagesInteractionMode,n,None) if hasattr(unreal,"ReloadPackagesInteractionMode") else None
        if mode is not None: break
    try:
        r=unreal.EditorLoadingAndSavingUtils.reload_packages([obj.get_package()], mode) if mode is not None else unreal.EditorLoadingAndSavingUtils.reload_packages([obj.get_package()])
        out["lines"].append("reload -> %s" % (r,))
    except Exception as e:
        out["lines"].append("reload err %s" % e)
    sm=unreal.EditorAssetLibrary.load_asset(package)
    out["tris"]=sm.get_num_triangles(0); out["keep_percent"]=sm.get_editor_property("nanite_settings").get_editor_property("keep_percent_triangles")
    out["ok"]=True; json.dump(out,open(result_file,"w"),default=str); return out
