import json, unreal
def sp(v):
    try: return str(v.export_text())
    except Exception:
        try: return str(unreal.SystemLibrary.conv_soft_obj_path_to_soft_obj_ref(v))
        except Exception as e: return "?%s"%e
def run(result_file=None, queue_asset="", **_):
    out={"ok":True,"lines":[]}
    q=unreal.get_editor_subsystem(unreal.MoviePipelineQueueSubsystem).get_queue()
    def jobs(qq): return [{"name":j.job_name,"seq":sp(j.sequence),"map":sp(j.map),"graph":j.get_graph_preset().get_path_name() if j.get_graph_preset() else None,"enabled":j.is_enabled()} for j in qq.get_jobs()]
    out["editor_queue"]=jobs(q)
    a=unreal.EditorAssetLibrary.load_asset(queue_asset)
    out["saved_queue"]=jobs(a) if a else None
    json.dump(out,open(result_file,"w"),indent=1,default=str); return out
