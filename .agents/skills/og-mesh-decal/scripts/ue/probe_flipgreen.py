"""[runs INSIDE Unreal] READ-ONLY: flip_green_channel / compression / sRGB of a list of textures (registry tags first,
loads the asset only if the tag is missing). params: req_file -> {"textures": [pkg], "out_path"}"""
import json

import unreal


def run(result_file=None, req_file="", **_):
    q = json.load(open(req_file, encoding="utf-8"))
    ar = unreal.AssetRegistryHelpers.get_asset_registry()
    out = {}
    for t in q["textures"]:
        ads = ar.get_assets_by_package_name(t) or []
        d = {}
        if ads:
            r = unreal.AssetRegistryHelpers.get_tag_value(ads[0], "bFlipGreenChannel")
            ok, v = r if isinstance(r, tuple) else (bool(r), r)
            if ok and v not in (None, ""):
                d["flip_green"] = str(v) in ("True", "1", "true")
                d["src"] = "tag"
        if "flip_green" not in d:
            a = unreal.EditorAssetLibrary.load_asset(t)
            d["flip_green"] = bool(a.get_editor_property("flip_green_channel")) if a else None
            d["src"] = "loaded"
        out[t] = d
    json.dump(out, open(q["out_path"], "w"), indent=1)
    res = {"ok": True, "lines": ["%d textures, %d flipped" % (len(out), sum(1 for v in out.values() if v["flip_green"]))]}
    json.dump(res, open(result_file, "w"))
    return res
