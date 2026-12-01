"""[runs INSIDE Unreal] Read-only: parameter catalogue (name, default, group-less)
of root materials, plus what graph helpers exist."""
import json
import unreal


def _s(v):
    if isinstance(v, unreal.LinearColor):
        return [round(v.r, 5), round(v.g, 5), round(v.b, 5), round(v.a, 5)]
    if hasattr(v, "get_path_name"):
        return v.get_path_name()
    return v if isinstance(v, (int, float, bool, str)) or v is None else str(v)


def run(result_file=None, materials=None, **_):
    mel = unreal.MaterialEditingLibrary
    out = {"ok": True, "lines": [], "mats": {}}
    for p in materials or []:
        m = unreal.EditorAssetLibrary.load_asset(p)
        d = {"class": m.get_class().get_name() if m else None}
        if m:
            d["scalars"] = {str(n): mel.get_material_default_scalar_parameter_value(m, n)
                            for n in mel.get_scalar_parameter_names(m)}
            d["vectors"] = {str(n): _s(mel.get_material_default_vector_parameter_value(m, n))
                            for n in mel.get_vector_parameter_names(m)}
            d["textures"] = {str(n): _s(mel.get_material_default_texture_parameter_value(m, n))
                             for n in mel.get_texture_parameter_names(m)}
            d["switches"] = {str(n): mel.get_material_default_static_switch_parameter_value(m, n)
                             for n in mel.get_static_switch_parameter_names(m)}
            try:
                d["n_expr"] = mel.get_num_material_expressions(m)
            except Exception as e:
                d["n_expr"] = str(e)
            try:
                d["stats"] = str(mel.get_statistics(m))
            except Exception:
                pass
        out["mats"][p] = d
    out["igm"] = [x for x in dir(unreal) if "Maestro" in x or "IGM" in x]
    for c in out["igm"]:
        out[c] = [x for x in dir(getattr(unreal, c)) if not x.startswith("_")][:200]
    if result_file:
        with open(result_file, "w", encoding="utf-8") as f:
            json.dump(out, f, default=str)
    return out
