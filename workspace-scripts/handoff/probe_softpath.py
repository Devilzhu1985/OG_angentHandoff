"""[runs INSIDE Unreal, headless] Inspect SoftObjectPath values on the rebuilt job."""
import json
import unreal

Q = "/Game/Developers/hongczhu/Cinematic_Temp/Garage_D_120_Full_RenderQueue_MRG"


def inspect(v):
    d = {"type": str(type(v)), "str": str(v)[:200]}
    for k in ("asset_path", "sub_path_string", "package_name", "asset_name",
              "get_asset_path", "get_long_package_name", "get_asset_name",
              "get_sub_path_string", "to_string", "export_text"):
        try:
            x = getattr(v, k)
            x = x() if callable(x) else x
            d[k] = str(x)[:300]
        except Exception as ex:
            d[k] = "ERR %s" % str(ex)[:80]
    d["dir"] = [x for x in dir(v) if not x.startswith("_")][:60]
    return d


def run(result_file=None, **_):
    out = {"ok": False}
    try:
        q = unreal.EditorAssetLibrary.load_asset(Q)
        j = q.get_jobs()[0]
        out["sequence"] = inspect(j.get_editor_property("sequence"))
        out["map"] = inspect(j.get_editor_property("map"))
        fresh = unreal.SoftObjectPath(
            "/Game/Developers/dannijia/previz/sc01_garage/shot/Demo_garage_seq_raw.Demo_garage_seq_raw")
        out["fresh"] = inspect(fresh)
        try:
            out["doc"] = (unreal.SoftObjectPath.__doc__ or "")[:1200]
        except Exception as ex:
            out["doc"] = str(ex)
        out["ok"] = True
    except Exception as ex:
        out["error"] = "%s: %s" % (type(ex).__name__, ex)
    if result_file:
        json.dump(out, open(result_file, "w", encoding="utf-8"), default=str, indent=1)
    return out
