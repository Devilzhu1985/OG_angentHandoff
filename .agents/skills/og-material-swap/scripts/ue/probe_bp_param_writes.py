"""[runs INSIDE Unreal] Read-only: find material-parameter writes in Blueprint graphs.
For each BP: collect its EdGraphs (ObjectIterator, outer == BP), dump each with
IGMaestroGraphAPI.get_graph_description_as_json, then report nodes that touch
material parameters (Set*ParameterValue*, CreateDynamicMaterialInstance, ...) with
their ParameterName pin values.
params: bps=[...], dump_dir="" (optional: write each graph json there)"""
import json
import os
import re
import unreal

PAT = re.compile(r"ParameterValue|DynamicMaterial|CustomPrimitiveData|ParameterName|MaterialInstance", re.I)


def graphs_of(bp):
    res = []
    for g in unreal.ObjectIterator(unreal.EdGraph):
        try:
            o = g.get_outer()
            while o is not None and o != bp and not isinstance(o, unreal.Package):
                o = o.get_outer()
            if o == bp:
                res.append(g)
        except Exception:
            pass
    return res


def walk(x, hits, path=""):
    if isinstance(x, dict):
        s = json.dumps(x, default=str)
        if ("title" in x or "node_title" in x or "class" in x or "node_class" in x) and PAT.search(s) and len(s) < 6000:
            hits.append(x)
            return
        for k, v in x.items():
            walk(v, hits, path + "/" + str(k))
    elif isinstance(x, list):
        for v in x:
            walk(v, hits, path)


def run(result_file=None, bps=None, dump_dir="", **_):
    api = unreal.IGMaestroGraphAPI
    out = {"ok": True, "lines": [], "bps": {}}
    for bp in bps or []:
        rec = {"graphs": {}, "hits": [], "err": None}
        try:
            bpo = unreal.EditorAssetLibrary.load_asset(bp)
            for g in graphs_of(bpo):
                try:
                    desc = api.get_graph_description_as_json(g)
                except Exception as e:
                    rec["graphs"][g.get_name()] = "err %s" % e
                    continue
                rec["graphs"][g.get_name()] = len(desc or "")
                if dump_dir and desc:
                    os.makedirs(dump_dir, exist_ok=True)
                    open(os.path.join(dump_dir, "%s__%s.json" % (bp.rsplit("/", 1)[-1], g.get_name())), "w",
                         encoding="utf-8").write(desc)
                try:
                    d = json.loads(desc)
                except Exception:
                    d = None
                if d is not None:
                    h = []
                    walk(d, h)
                    for x in h:
                        rec["hits"].append({"graph": g.get_name(), "node": x})
                elif desc and PAT.search(desc):
                    rec["hits"].append({"graph": g.get_name(), "raw_match": True})
        except Exception as e:
            rec["err"] = str(e)
        out["bps"][bp] = rec
    if result_file:
        json.dump(out, open(result_file, "w", encoding="utf-8"), default=str)
    return {"ok": True, "lines": ["%d bps" % len(out["bps"])],
            "summary": {k: {"graphs": v["graphs"], "n_hits": len(v["hits"]), "err": v["err"]} for k, v in out["bps"].items()}}
