"""[runs INSIDE Unreal] Read-only: compare StaticMesh revisions (copies under a scratch folder): Nanite settings,
LOD0 tris/verts, source model reduction settings, bounds. params: folder, meshes=[paths]"""
import json
import unreal


def _s(v):
    if hasattr(v, "get_path_name"):
        return v.get_path_name()
    return v if isinstance(v, (int, float, bool, str)) or v is None else str(v)


def run(result_file=None, folder="", meshes=None, **_):
    if folder:
        unreal.AssetRegistryHelpers.get_asset_registry().scan_paths_synchronous([folder], True)
    out = {"ok": True, "lines": [], "meshes": {}}
    sml = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)
    for m in meshes or []:
        sm = unreal.EditorAssetLibrary.load_asset(m)
        if not sm:
            out["meshes"][m] = "not loadable"
            continue
        d = {"lods": sm.get_num_lods(), "tris": [sm.get_num_triangles(i) for i in range(sm.get_num_lods())],
             "verts": [sm.get_num_vertices(i) for i in range(sm.get_num_lods())]}
        b = sm.get_bounds()
        d["size_cm"] = [round(b.box_extent.x * 2, 1), round(b.box_extent.y * 2, 1), round(b.box_extent.z * 2, 1)]
        ns = sm.get_editor_property("nanite_settings")
        d["nanite"] = {}
        for k in ("enabled", "keep_percent_triangles", "trim_relative_error", "fallback_percent_triangles",
                  "fallback_relative_error", "fallback_target", "position_precision", "preserve_area",
                  "explicit_tangents", "lerp_u_vs", "max_edge_length_factor", "generate_fallback"):
            try:
                d["nanite"][k] = _s(ns.get_editor_property(k))
            except Exception:
                pass
        try:
            rs = sml.get_lod_reduction_settings(sm, 0)
            d["lod0_reduction"] = {k: _s(rs.get_editor_property(k)) for k in
                                   ("percent_triangles", "percent_vertices", "max_deviation", "termination_criterion")}
        except Exception as e:
            d["lod0_reduction"] = "err %s" % e
        try:
            d["hires_tris"] = sm.get_editor_property("hi_res_source_model")  # may not be exposed
        except Exception:
            pass
        out["meshes"][m] = d
    if result_file:
        json.dump(out, open(result_file, "w", encoding="utf-8"), default=str)
    return out
