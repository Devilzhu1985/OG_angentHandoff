"""[runs INSIDE Unreal] Read-only: Nanite keep %, Nanite tris, fallback tris, source tris (keep 100% estimate not built),
collision (simple shapes count, collision trace flag), bounds of meshes. params: folder (rescan), meshes=[paths]"""
import json
import unreal


def _s(v):
    return v if isinstance(v, (int, float, bool, str)) or v is None else str(v)


def run(result_file=None, folder="", meshes=None, **_):
    if folder:
        unreal.AssetRegistryHelpers.get_asset_registry().scan_paths_synchronous([folder], True)
    out = {"ok": True, "lines": [], "meshes": {}}
    for m in meshes or []:
        sm = unreal.EditorAssetLibrary.load_asset(m)
        if not sm:
            out["meshes"][m] = "not loadable"
            continue
        ns = sm.get_editor_property("nanite_settings")
        b = sm.get_bounds()
        d = {"keep": round(ns.get_editor_property("keep_percent_triangles"), 5),
             "fallback_pct": round(ns.get_editor_property("fallback_percent_triangles"), 5),
             "trim_err": ns.get_editor_property("trim_relative_error"),
             "nanite_tris": sm.get_num_nanite_triangles(), "fallback_tris": sm.get_num_triangles(0),
             "size_cm": [round(b.box_extent.x * 2), round(b.box_extent.y * 2), round(b.box_extent.z * 2)]}
        try:
            bs = sm.get_editor_property("body_setup")
            ag = bs.get_editor_property("agg_geom")
            d["collision"] = {"boxes": len(ag.get_editor_property("box_elems")),
                              "convex": len(ag.get_editor_property("convex_elems")),
                              "spheres": len(ag.get_editor_property("sphere_elems")),
                              "capsules": len(ag.get_editor_property("sphyl_elems")),
                              "trace": _s(bs.get_editor_property("collision_trace_flag"))}
            d["collision_profile"] = _s(bs.get_editor_property("default_instance").get_editor_property("collision_profile_name"))
        except Exception as e:
            d["collision_err"] = str(e)[:120]
        out["meshes"][m] = d
    if result_file:
        json.dump(out, open(result_file, "w", encoding="utf-8"), default=str)
    return out
