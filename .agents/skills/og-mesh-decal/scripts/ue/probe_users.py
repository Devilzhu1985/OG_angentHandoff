"""[runs INSIDE Unreal] READ-ONLY (asset registry only): who references each asset in `assets`.
Groups referencers by kind: external-actor packages (-> owning map / level instance), maps, blueprints,
static meshes, MIs, other. params: req_file -> {"assets": [pkg], "out_path": "<json>"}"""
import json

import unreal


def run(result_file=None, req_file="", **_):
    q = json.load(open(req_file, encoding="utf-8"))
    ar = unreal.AssetRegistryHelpers.get_asset_registry()
    hard = unreal.AssetRegistryDependencyOptions(False, True, False, False, False)
    soft = unreal.AssetRegistryDependencyOptions(True, False, False, False, False)
    cls_cache = {}

    def cls(p):
        if p not in cls_cache:
            ads = ar.get_assets_by_package_name(p) or []
            cls_cache[p] = str(ads[0].asset_class_path.asset_name) if ads else "<none>"
        return cls_cache[p]

    out = {}
    for a in q["assets"]:
        refs = set(str(r) for r in (ar.get_referencers(a, hard) or []))
        refs |= set(str(r) for r in (ar.get_referencers(a, soft) or []))
        d = {"actors_by_map": {}, "maps": [], "bps": [], "meshes": [], "mis": [], "other": []}
        for r in sorted(refs):
            if r.startswith("/Script/"):
                continue
            if "/__ExternalActors__/" in r:
                m = r.split("/__ExternalActors__")[1].rsplit("/", 3)[0]
                d["actors_by_map"][m] = d["actors_by_map"].get(m, 0) + 1
                continue
            c = cls(r)
            key = {"World": "maps", "Blueprint": "bps", "StaticMesh": "meshes",
                   "MaterialInstanceConstant": "mis"}.get(c, "other")
            d[key].append(r if key != "other" else "%s (%s)" % (r, c))
        out[a] = d
    json.dump(out, open(q["out_path"], "w", encoding="utf-8"), indent=1)
    res = {"ok": True, "lines": ["%d assets" % len(out)]}
    json.dump(res, open(result_file, "w"))
    return res
