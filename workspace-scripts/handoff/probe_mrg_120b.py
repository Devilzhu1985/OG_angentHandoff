"""[runs INSIDE Unreal, headless] Detailed read-only probe of MRG node APIs
and job overrides, to build the 120fps graph correctly.
"""
import json
import unreal

SKIP = ("get_", "set_", "call", "static", "cast", "rename", "get_class", "get_fname",
        "get_full_name", "get_name", "get_path_name", "get_editor_property", "set_editor_property",
        "get_overrideable", "get_property_value", "get_custom", "get_world", "get_outer",
        "get_outermost", "get_package", "get_flags", "get_typed_outer", "modify", "post_",
        "pre_", "is_", "to_", "has_", "find_", "make_", "copy_", "reset_", "clear_",
        "add_", "remove_", "insert_", "delete_", "allocate_", "duplicate_", "save_", "load_",
        "create_", "destroy_", "begin_", "end_", "tick", "serialize", "export", "import",
        "does_", "can_", "should_", "on_", "handle_", "apply_", "build_", "init", "update",
        "register", "unregister", "construct", "destruct", "execute", "visit", "traverse",
        "iterate", "gather", "collect", "resolve", "validate", "check", "refresh")


def dump(o, limit=200):
    d = {}
    for k in dir(o):
        if k.startswith("_") or k.lower().startswith(SKIP):
            continue
        try:
            v = getattr(o, k)
        except Exception:
            continue
        if callable(v):
            continue
        if isinstance(v, (str, int, float, bool, type(None))):
            d[k] = v
        else:
            d[k] = str(v)[:180]
        if len(d) >= limit:
            break
    return d


def run(result_file=None, **_):
    out = {"ok": False}
    try:
        eal = unreal.EditorAssetLibrary
        g = eal.load_asset("/Game/Developers/hongczhu/Cinematic_Temp/DemoGarage_Fight_RenderGraph")
        out["graph_methods"] = [x for x in dir(g) if not x.startswith("_")
                                and any(y in x.lower() for y in ("insert", "add", "node", "branch", "remove"))]
        try:
            out["insert_before_doc"] = (g.insert_before.__doc__ or "")[:1500]
        except Exception as ex:
            out["insert_before_doc"] = "n/a %s" % ex
        out["setcvar_class_doc"] = (unreal.MovieGraphSetCVarValueNode.__doc__ or "")[:800]
        out["nodes"] = []
        for b in g.get_branch_names():
            for n in g.get_nodes_for_branch(unreal.MovieGraphNode, str(b)):
                e = {"branch": str(b), "cls": n.get_class().get_name(),
                     "path": n.get_path_name(), "dump": dump(n)}
                out["nodes"].append(e)
        q = eal.load_asset("/Game/Developers/hongczhu/Cinematic_Temp/Garage_raw_root_RenderQueue_MRG")
        j = q.get_jobs()[0]
        out["job_dump"] = dump(j)
        out["job_methods"] = [x for x in dir(j) if not x.startswith("_")
                              and any(y in x.lower() for y in ("cvar", "range", "graph", "enable", "sequence", "map"))]
        try:
            out["cvar_item_class"] = str(unreal.MoviePipelineConsoleVariableOverride)
        except Exception as ex:
            out["cvar_item_class"] = "n/a %s" % ex
        out["mrg_config_methods"] = [x for x in dir(unreal.MovieGraphConfig)
                                     if not x.startswith("_") and any(y in x.lower()
                                     for y in ("insert", "add", "node", "branch", "remove", "create"))]
        out["ok"] = True
    except Exception as ex:
        out["error"] = "%s: %s" % (type(ex).__name__, ex)
    if result_file:
        json.dump(out, open(result_file, "w", encoding="utf-8"), default=str, indent=1)
    return out
