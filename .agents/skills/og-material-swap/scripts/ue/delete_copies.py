"""[runs INSIDE Unreal] Delete specific copies, ONLY under
/Game/Developers/hongczhu/EmissiveSwap_Atrium/Copies/ (refuses anything else).
params: assets=[...]"""
import json
import unreal

DEFAULT_ROOT = "/Game/Developers/hongczhu/EmissiveSwap_Atrium/Copies/"


def run(result_file=None, assets=None, copy_root="", **_):
    ROOT = (copy_root.rstrip("/") + "/") if copy_root else DEFAULT_ROOT
    if not ROOT.startswith("/Game/Developers/hongczhu/"):
        raise RuntimeError("copy_root must be in the sandbox")
    out = {"ok": True, "lines": [], "deleted": [], "refused": [], "missing": []}
    eal = unreal.EditorAssetLibrary
    for a in assets or []:
        p = a.split(".")[0]
        if not p.startswith(ROOT):
            out["refused"].append(p)
            continue
        if not eal.does_asset_exist(p):
            out["missing"].append(p)
            continue
        if eal.delete_asset(p):
            out["deleted"].append(p)
        else:
            out["lines"].append("could not delete %s" % p)
            out["ok"] = False
    if result_file:
        json.dump(out, open(result_file, "w", encoding="utf-8"), default=str)
    return out
