"""[runs INSIDE Unreal] Sandbox-only: duplicate a StaticMesh into `dst_folder` once per Nanite Keep Triangle Percent
and rebuild with that setting. Reports fallback LOD0 tris and Nanite tris (if exposed). One variant per call is safest.
params: src, dst_folder (under /Game/Developers/hongczhu/), percents=[25, 15, 5], suffix_fmt="_Keep%d" """
import json
import os
import unreal

_CDO = "/Script/UnrealEd.Default__EditorLoadingSavingSettings"
eal = unreal.EditorAssetLibrary


def _disk(path):
    content = unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_content_dir())
    return os.path.normpath(os.path.join(content, *path.split(".")[0][len("/Game/"):].split("/")) + ".uasset")


def _stats(sm):
    d = {"fallback_tris": sm.get_num_triangles(0),
         "keep": sm.get_editor_property("nanite_settings").get_editor_property("keep_percent_triangles")}
    for fn in ("get_num_nanite_triangles",):
        if hasattr(sm, fn):
            try:
                d["nanite_tris"] = getattr(sm, fn)()
            except Exception as e:
                d["nanite_tris"] = "err %s" % e
    return d


def run(result_file=None, src="", dst_folder="", percents=None, suffix_fmt="_Keep%d", **_):
    out = {"ok": True, "lines": [], "variants": {}, "unexpected_add": [], "src": None}
    if not dst_folder.startswith("/Game/Developers/hongczhu/"):
        out["ok"] = False
        out["lines"].append("REFUSED: dst outside sandbox")
        json.dump(out, open(result_file, "w"), default=str)
        return out
    sms = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)
    cdo = unreal.find_object(None, _CDO)
    prev = bool(cdo.get_editor_property("bSCCAutoAddNewFiles"))
    cdo.set_editor_property("bSCCAutoAddNewFiles", False)
    try:
        base = eal.load_asset(src)
        out["src"] = _stats(base)
        name = src.rsplit("/", 1)[-1].split(".")[0]
        for pct in percents or []:
            dst = "%s/%s%s" % (dst_folder.rstrip("/"), name, suffix_fmt % int(pct))
            sm = eal.load_asset(dst) if eal.does_asset_exist(dst) else eal.duplicate_asset(src, dst)
            ns = sm.get_editor_property("nanite_settings")
            ns.set_editor_property("keep_percent_triangles", float(pct) / 100.0)
            try:
                sms.set_nanite_settings(sm, ns, True)
            except Exception as e:
                out["lines"].append("set_nanite_settings: %s -> property fallback" % e)
                sm.set_editor_property("nanite_settings", ns)
                sm.post_edit_change()
            eal.save_loaded_asset(sm, False)
            out["variants"][dst] = _stats(sm)
            out["unexpected_add"].append(_disk(dst))
    finally:
        cdo.set_editor_property("bSCCAutoAddNewFiles", prev)
    if result_file:
        json.dump(out, open(result_file, "w", encoding="utf-8"), default=str)
    return out
