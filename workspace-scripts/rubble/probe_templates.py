"""[runs INSIDE Unreal] Read-only: every MI under a folder -> root master, blend mode, overridden
switches / textures / vectors / scalars. Plus root master summary (blend, switches, POM-ish params)."""
import json
import unreal


def _s(v):
    if isinstance(v, unreal.LinearColor):
        return [round(v.r, 4), round(v.g, 4), round(v.b, 4), round(v.a, 4)]
    if hasattr(v, "get_path_name"):
        return v.get_path_name()
    return v if isinstance(v, (int, float, bool, str)) or v is None else str(v)


def run(result_file=None, folder="", masters=None, **_):
    ar = unreal.AssetRegistryHelpers.get_asset_registry()
    mel = unreal.MaterialEditingLibrary
    out = {"ok": True, "lines": [], "mis": {}, "roots": {}}
    f = unreal.ARFilter(class_paths=[unreal.TopLevelAssetPath("/Script/Engine", "MaterialInstanceConstant")],
                        package_paths=[folder], recursive_paths=True)
    roots = set(masters or [])
    for ad in ar.get_assets(f):
        mi = ad.get_asset()
        chain, cur = [], mi
        while isinstance(cur, unreal.MaterialInstance):
            p = cur.get_editor_property("parent")
            if not p:
                break
            chain.append(p.get_path_name())
            cur = p
        root = chain[-1] if chain else None
        roots.add(root)
        d = {"root": root, "parent": chain[0] if chain else None}
        d["tex"] = {str(p.parameter_info.name): _s(p.parameter_value)
                    for p in mi.get_editor_property("texture_parameter_values")}
        d["vec"] = {str(p.parameter_info.name): _s(p.parameter_value)
                    for p in mi.get_editor_property("vector_parameter_values")}
        d["sc"] = {str(p.parameter_info.name): round(p.parameter_value, 4)
                   for p in mi.get_editor_property("scalar_parameter_values")}
        try:
            d["sw"] = {str(n): mel.get_material_instance_static_switch_parameter_value(mi, n)
                       for n in mel.get_static_switch_parameter_names(mi)}
        except Exception as e:
            d["sw_err"] = str(e)[:80]
        out["mis"][str(ad.package_name)] = d
    for r in roots:
        if not r:
            continue
        m = unreal.EditorAssetLibrary.load_asset(r)
        if not isinstance(m, unreal.Material):
            continue
        d = {}
        for k in ("blend_mode", "shading_model", "two_sided", "used_with_nanite", "enable_tessellation"):
            try:
                d[k] = _s(m.get_editor_property(k))
            except Exception:
                pass
        d["switches"] = {str(n): mel.get_material_default_static_switch_parameter_value(m, n)
                         for n in mel.get_static_switch_parameter_names(m)}
        d["tex_names"] = [str(n) for n in mel.get_texture_parameter_names(m)]
        d["vec_names"] = [str(n) for n in mel.get_vector_parameter_names(m)]
        d["sc_names"] = [str(n) for n in mel.get_scalar_parameter_names(m)]
        try:
            st = mel.get_statistics(m)
            d["ps"] = st.num_pixel_shader_instructions
            d["samplers"] = st.num_samplers
            d["px_tex"] = st.num_pixel_texture_samples
        except Exception as e:
            d["stats_err"] = str(e)[:80]
        out["roots"][r] = d
    if result_file:
        json.dump(out, open(result_file, "w", encoding="utf-8"), default=str)
    return out
