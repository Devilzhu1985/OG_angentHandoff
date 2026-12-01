import json, unreal
def run(result_file=None, assets=None, **_):
    ar=unreal.AssetRegistryHelpers.get_asset_registry()
    out={"ok":True,"lines":[],"assets":{}}
    for a in assets or []:
        ads=ar.get_assets_by_package_name(a)
        out["assets"][a]=[str(x.asset_class_path) for x in ads]
    out["has"]={k:hasattr(unreal,k) for k in ("MoviePipelineQueueSubsystem","MoviePipelinePrimaryConfig","MoviePipelineMasterConfig","MoviePipelineQueue","MoviePipelinePIEExecutor","MoviePipelineDeferredPassBase","MoviePipelineImageSequenceOutput_PNG","MoviePipelineAppleProResOutput","MoviePipelineCommandLineEncoder")}
    out["mp_names"]=sorted(n for n in dir(unreal) if 'oviePipeline' in n or 'MovieGraph' in n)[:300]
    try:
        out["plugins"]=[p for p in unreal.PluginBlueprintLibrary.get_enabled_plugin_names() if 'ovie' in p or 'Render' in p or 'Sequencer' in p]
    except Exception as e: out["plugins_err"]=str(e)
    json.dump(out,open(result_file,"w"),indent=1); return out
