"""[runs INSIDE Unreal] Read-only: tessellation / displacement state of root materials and a mesh."""
import json
import unreal


def _s(v):
    if hasattr(v, "get_path_name"):
        return v.get_path_name()
    return v if isinstance(v, (int, float, bool, str)) or v is None else str(v)


def run(result_file=None, materials=None, mesh="", **_):
    out = {"ok": True, "lines": [], "mats": {}, "mesh": {}}
    for p in materials or []:
        m = unreal.EditorAssetLibrary.load_asset(p)
        d = {}
        for k in ("enable_tessellation", "displacement_scaling", "blend_mode", "used_with_nanite",
                  "two_sided", "is_thin_surface", "max_world_position_offset_displacement"):
            try:
                d[k] = _s(m.get_editor_property(k))
            except Exception as e:
                d[k] = "n/a"
        out["mats"][p] = d
    sm = unreal.EditorAssetLibrary.load_asset(mesh) if mesh else None
    if sm:
        ns = sm.get_editor_property("nanite_settings")
        for k in ("enabled", "displacement_maps", "displacement_uv_channel", "trim_relative_error",
                  "fallback_percent_triangles", "preserve_area"):
            try:
                out["mesh"][k] = _s(ns.get_editor_property(k))
            except Exception:
                out["mesh"][k] = "n/a"
        out["mesh"]["lods"] = sm.get_num_lods()
        out["mesh"]["tris_lod0"] = sm.get_num_triangles(0)
    if result_file:
        json.dump(out, open(result_file, "w", encoding="utf-8"), default=str)
    return out
