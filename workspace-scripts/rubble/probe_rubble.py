"""[runs INSIDE Unreal] Read-only probe for the SM_RubbleA swap:
textures, mesh bounds/nanite, new master root props, precedent MIs on M_Masked_Simple_POM
whose Opacity Map is a _D texture, and SM referencers."""
import json
import unreal

NEW = "/Game/OG2/IMMOArts/Materials/02_MasterMaterials/M_Masked_Simple_POM"


def _s(v):
    if isinstance(v, unreal.LinearColor):
        return [round(v.r, 4), round(v.g, 4), round(v.b, 4), round(v.a, 4)]
    if hasattr(v, "get_path_name"):
        return v.get_path_name()
    return v if isinstance(v, (int, float, bool, str)) or v is None else str(v)


def run(result_file=None, textures=None, mesh="", **_):
    out = {"ok": True, "lines": [], "tex": {}, "precedent": [], "mesh": {}, "new_root": {}}
    for t in textures or []:
        a = unreal.EditorAssetLibrary.load_asset(t)
        d = {}
        for k in ("compression_settings", "srgb", "compression_no_alpha", "lod_group",
                  "virtual_texture_streaming"):
            try:
                d[k] = _s(a.get_editor_property(k))
            except Exception as e:
                d[k] = "err"
        try:
            d["size"] = [a.blueprint_get_size_x(), a.blueprint_get_size_y()]
        except Exception:
            pass
        try:
            src = a.get_editor_property("source")
            d["src_format"] = str(src.get_format())
        except Exception:
            pass
        out["tex"][t] = d
    m = unreal.EditorAssetLibrary.load_asset(NEW)
    for k in ("blend_mode", "shading_model", "two_sided", "opacity_mask_clip_value",
              "used_with_nanite", "dithered_lod_transition"):
        try:
            out["new_root"][k] = _s(m.get_editor_property(k))
        except Exception:
            pass
    sm = unreal.EditorAssetLibrary.load_asset(mesh)
    if sm:
        b = sm.get_bounds()
        out["mesh"]["box_extent_cm"] = [round(b.box_extent.x * 2, 1), round(b.box_extent.y * 2, 1),
                                        round(b.box_extent.z * 2, 1)]
        out["mesh"]["slots"] = [(str(s.material_slot_name),
                                 s.material_interface.get_path_name() if s.material_interface else None)
                                for s in sm.static_materials]
        try:
            out["mesh"]["nanite"] = sm.get_editor_property("nanite_settings").enabled
        except Exception:
            pass
    ar = unreal.AssetRegistryHelpers.get_asset_registry()
    hard = unreal.AssetRegistryDependencyOptions(
        include_soft_package_references=False, include_hard_package_references=True,
        include_searchable_names=False, include_soft_management_references=False,
        include_hard_management_references=False)
    refs = [str(r) for r in (ar.get_referencers(mesh.split(".")[0], hard) or [])]
    out["mesh"]["n_referencers"] = len(refs)
    out["mesh"]["referencer_sample"] = refs[:30]
    # precedent: children of the new master with an Opacity Map override
    f = unreal.ARFilter(class_paths=[unreal.TopLevelAssetPath("/Script/Engine", "MaterialInstanceConstant")],
                        package_paths=["/Game/OG2"], recursive_paths=True)
    n = 0
    for ad in ar.get_assets(f):
        par = unreal.AssetRegistryHelpers.get_tag_value(ad, "Parent") or ""
        if "M_Masked_Simple_POM" not in str(par):
            continue
        n += 1
        if len(out["precedent"]) >= 25:
            continue
        mi = ad.get_asset()
        tx = {str(p.parameter_info.name): _s(p.parameter_value)
              for p in mi.get_editor_property("texture_parameter_values")}
        if "Opacity Map" not in tx:
            continue
        vec = {str(p.parameter_info.name): _s(p.parameter_value)
               for p in mi.get_editor_property("vector_parameter_values")}
        sc = {str(p.parameter_info.name): p.parameter_value
              for p in mi.get_editor_property("scalar_parameter_values")}
        out["precedent"].append({"mi": str(ad.package_name), "tex": tx, "vec": vec, "sc": sc})
    out["n_children_new_master"] = n
    if result_file:
        json.dump(out, open(result_file, "w", encoding="utf-8"), default=str)
    return out
