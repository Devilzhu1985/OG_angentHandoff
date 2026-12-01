"""[runs INSIDE Unreal, headless] Find the console_variable_overrides format and
verify graph cvar node creation on an in-memory graph copy (no asset saved).
"""
import json
import unreal


def run(result_file=None, **_):
    out = {"ok": False}
    try:
        eal = unreal.EditorAssetLibrary
        q = eal.load_asset("/Game/Developers/hongczhu/Cinematic_Temp/Garage_raw_root_RenderQueue_MRG")
        j = q.get_jobs()[0]
        cv = j.get_editor_property("console_variable_overrides")
        out["cvar_type"] = str(type(cv))
        out["cvar_len"] = len(cv)
        doc = unreal.MoviePipelineExecutorJob.__doc__ or ""
        i = doc.find("console_variable_overrides")
        out["job_doc_cvar"] = doc[max(0, i - 300):i + 500]
        out["classes_with_console"] = [x for x in dir(unreal) if "ConsoleVariable" in x
                                       or "CVar" in x][:40]
        # Try candidate value formats on a detached in-memory job (no save).
        try:
            tmp = unreal.new_object(unreal.MoviePipelineExecutorJob)
            out["tmp_job"] = str(tmp)
            for cand in (["r.Test 1"], ["r.Test=1"], [("r.Test", 1)],
                         [{"name": "r.Test", "value": 1.0}]):
                try:
                    tmp.set_editor_property("console_variable_overrides", cand)
                    out["accepted_%s" % str(cand)[:24]] = str(
                        tmp.get_editor_property("console_variable_overrides"))[:200]
                except Exception as ex:
                    out["reject_%s" % str(cand)[:24]] = str(ex)[:180]
        except Exception as ex:
            out["new_object_error"] = str(ex)[:300]
        # insert_before on a duplicated graph in memory: use duplicate_asset to a
        # sandbox name then delete it, so nothing persists.
        tmp_path = "/Game/Developers/hongczhu/Cinematic_Temp/_mrg_probe_tmp"
        if eal.does_asset_exist(tmp_path):
            eal.delete_asset(tmp_path)
        g = eal.duplicate_asset(
            "/Game/Developers/hongczhu/Cinematic_Temp/DemoGarage_Fight_RenderGraph", tmp_path)
        out["dup_ok"] = bool(g)
        if g:
            out["cvar_nodes_before"] = len(g.get_nodes_for_branch(
                unreal.MovieGraphSetCVarValueNode, "Globals"))
            target = g.get_nodes_for_branch(unreal.MovieGraphGlobalOutputSettingNode, "Globals")[0]
            n = g.insert_before(target, unreal.MovieGraphSetCVarValueNode)
            out["insert_ok"] = bool(n)
            if n:
                n.set_editor_property("override_name", True)
                n.set_editor_property("name", "r.MotionBlur.Amount")
                n.set_editor_property("override_value", True)
                n.set_editor_property("value", 0.0)
                out["new_node"] = {"name": str(n.get_editor_property("name")),
                                   "value": n.get_editor_property("value")}
            out["cvar_nodes_after"] = len(g.get_nodes_for_branch(
                unreal.MovieGraphSetCVarValueNode, "Globals"))
        eal.delete_asset(tmp_path)
        out["tmp_deleted"] = not eal.does_asset_exist(tmp_path)
        out["ok"] = True
    except Exception as ex:
        out["error"] = "%s: %s" % (type(ex).__name__, ex)
    if result_file:
        json.dump(out, open(result_file, "w", encoding="utf-8"), default=str, indent=1)
    return out
