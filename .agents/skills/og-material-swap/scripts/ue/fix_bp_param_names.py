"""[runs INSIDE Unreal] Fix Blueprints that set material parameters by OLD master names
after an MI was reparented to a new master. Per BP (checked out in the editor's P4
session, then compiled + saved):
  rename : ParameterName pin  old -> new                 (e.g. EmissiveColor -> Emissive Color)
  scale  : ParameterName old -> new AND insert value / divisor between the existing value source
           and the Value pin (e.g. EmissiveBrightness -> EmissiveSwitch, / 25)
Only real graphs are edited (names ending in _MERGED are compiler copies).
params: plan=[{bp, rules:[{old, new, divide_by?}]}], dry_run=True
"""
import json
import unreal

api = unreal.IGMaestroGraphAPI
FUNCS = ("SetScalarParameterValue", "SetVectorParameterValue", "SetScalarParameterValueOnMaterials",
         "SetVectorParameterValueOnMaterials", "SetTextureParameterValue")


def graphs_of(bp):
    res = []
    for g in unreal.ObjectIterator(unreal.EdGraph):
        try:
            o = g.get_outer()
            while o is not None and o != bp and not isinstance(o, unreal.Package):
                o = o.get_outer()
            if o == bp and not g.get_name().endswith("_MERGED"):
                res.append(g)
        except Exception:
            pass
    return res


def _guid(res):
    for k in ("node_guid", "guid", "NodeGuid"):
        try:
            v = res.get_editor_property(k) if hasattr(res, "get_editor_property") else getattr(res, k)
            if v:
                return str(v)
        except Exception:
            pass
    try:
        return str(getattr(res, "node_guid"))
    except Exception:
        return None


def _ok(res):
    for k in ("success", "b_success", "bSuccess"):
        try:
            return bool(res.get_editor_property(k))
        except Exception:
            pass
    return None


def _disk(path):
    import os
    content = unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_content_dir())
    return os.path.normpath(os.path.join(content, *path[len("/Game/"):].split("/")) + ".uasset")


def run(result_file=None, plan=None, dry_run=True, **_):
    out = {"ok": True, "lines": [], "bps": []}
    for item in plan or []:
        bp_path = item["bp"]
        rules = {r["old"]: r for r in item["rules"]}
        rec = {"bp": bp_path, "edits": [], "errors": [], "compile": None, "saved": None}
        bp = unreal.EditorAssetLibrary.load_asset(bp_path)
        if bp is None:
            rec["errors"].append("not loadable")
            out["bps"].append(rec)
            continue
        disk = _disk(bp_path)
        if not dry_run:
            st = unreal.SourceControl.query_file_state(disk)
            if st.get_editor_property("is_checked_out_other") or not st.get_editor_property("is_current"):
                rec["errors"].append("checked out by other / not current")
                out["bps"].append(rec)
                continue
            if not st.get_editor_property("is_checked_out") and not unreal.SourceControl.check_out_file(disk):
                rec["errors"].append("checkout failed: %s" % unreal.SourceControl.last_error_msg())
                out["bps"].append(rec)
                continue
        for g in graphs_of(bp):
            desc = json.loads(api.get_graph_description_as_json(g))
            nodes = desc.get("nodes") or []
            by = {n["guid"]: n for n in nodes}
            for n in nodes:
                fr = (n.get("function_ref") or {}).get("member_name", "")
                if fr not in FUNCS:
                    continue
                pins = {p["name"]: p for p in n["pins"]}
                pn = (pins.get("ParameterName") or {}).get("default")
                r = rules.get(pn)
                if not r:
                    continue
                vname = "Value" if "Value" in pins else "ParameterValue"
                e = {"graph": g.get_name(), "node": n["guid"], "func": fr, "old": pn, "new": r["new"]}
                if r.get("divide_by"):
                    links = pins[vname].get("links") or []
                    e["value_source"] = [(l["node"], l["pin"]) for l in links]
                    e["divide_by"] = r["divide_by"]
                if dry_run:
                    rec["edits"].append(e)
                    continue
                res = api.set_pin_default_value(g, n["guid"], "ParameterName", r["new"])
                e["rename_ok"] = _ok(res)
                if r.get("divide_by"):
                    links = pins[vname].get("links") or []
                    div = api.create_function_call_node(g, "/Script/Engine.KismetMathLibrary:Divide_DoubleDouble",
                                                        int(n.get("pos_x", 0)) - 220, int(n.get("pos_y", 0)) + 160)
                    dg = _guid(div)
                    e["divide_node"] = dg
                    if not dg:
                        rec["errors"].append("could not create divide node in %s" % g.get_name())
                        continue
                    api.disconnect_pin(g, n["guid"], vname)
                    if links:
                        src_node, src_pin = links[0]["node"], links[0]["pin"]
                        e["c1"] = _ok(api.connect_pins(g, src_node, src_pin, dg, "A"))
                    else:
                        api.set_pin_default_value(g, dg, "A", str(pins[vname].get("default") or "0"))
                    e["c2"] = _ok(api.set_pin_default_value(g, dg, "B", str(float(r["divide_by"]))))
                    e["c3"] = _ok(api.connect_pins(g, dg, "ReturnValue", n["guid"], vname))
                rec["edits"].append(e)
        if not dry_run and rec["edits"]:
            try:
                api.mark_blueprint_modified(bp)
            except Exception:
                pass
            rec["compile"] = json.loads(api.compile_blueprint_with_results(bp))
            if rec["compile"].get("success"):
                rec["saved"] = bool(unreal.EditorAssetLibrary.save_loaded_asset(bp, False))
            else:
                rec["errors"].append("compile failed - NOT saved")
        out["bps"].append(rec)
    out["ok"] = not any(b["errors"] for b in out["bps"])
    out["lines"].append("%s: %d BPs, %d edits, errors %d" % ("DRY" if dry_run else "WRITE", len(out["bps"]),
                                                              sum(len(b["edits"]) for b in out["bps"]),
                                                              sum(len(b["errors"]) for b in out["bps"])))
    if result_file:
        json.dump(out, open(result_file, "w", encoding="utf-8"), default=str)
    return out
