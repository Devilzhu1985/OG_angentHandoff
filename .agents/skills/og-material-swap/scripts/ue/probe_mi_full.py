"""[runs INSIDE Unreal] Read-only: full state of MIs (parent, every override incl.
static switches, base property overrides) + the root material's properties.
params: assets=[...], folder="" (rescanned first, for p4-printed old revisions)"""
import json
import unreal

BPO = ("override_blend_mode", "blend_mode", "override_shading_model", "shading_model",
       "override_two_sided", "two_sided", "override_opacity_mask_clip_value",
       "opacity_mask_clip_value", "override_dithered_lod_transition", "dithered_lod_transition",
       "override_cast_dynamic_shadow_as_masked", "cast_dynamic_shadow_as_masked",
       "override_output_translucent_velocity", "override_displacement_scaling")
MAT_PROPS = ("blend_mode", "shading_model", "two_sided", "material_domain",
             "use_emissive_for_dynamic_area_lighting", "used_with_nanite",
             "used_with_instanced_static_meshes", "translucency_lighting_mode")


def _s(v):
    try:
        if isinstance(v, unreal.LinearColor):
            return [round(v.r, 5), round(v.g, 5), round(v.b, 5), round(v.a, 5)]
    except Exception:
        pass
    if hasattr(v, "get_path_name"):
        return v.get_path_name()
    return v if isinstance(v, (int, float, bool, str)) or v is None else str(v)


def mi_state(a):
    d = {"class": a.get_class().get_name()}
    if isinstance(a, unreal.MaterialInstance):
        par = a.get_editor_property("parent")
        d["parent"] = par.get_path_name() if par else None
        d["scalars"] = {str(p.parameter_info.name): p.parameter_value
                        for p in a.get_editor_property("scalar_parameter_values")}
        d["vectors"] = {str(p.parameter_info.name): _s(p.parameter_value)
                        for p in a.get_editor_property("vector_parameter_values")}
        d["textures"] = {str(p.parameter_info.name): _s(p.parameter_value)
                         for p in a.get_editor_property("texture_parameter_values")}
        mel = unreal.MaterialEditingLibrary
        try:
            d["static_switches"] = {str(n): mel.get_material_instance_static_switch_parameter_value(a, n)
                                    for n in mel.get_static_switch_parameter_names(a)}
        except Exception as e:
            d["static_switches"] = "err %s" % e
        try:
            bpo = a.get_editor_property("base_property_overrides")
            d["base_property_overrides"] = {k: _s(bpo.get_editor_property(k)) for k in BPO
                                            if _try(bpo, k)}
        except Exception as e:
            d["base_property_overrides"] = "err %s" % e
        try:
            d["phys_mat"] = _s(a.get_editor_property("phys_material"))
        except Exception:
            pass
        root = a
        chain = []
        while isinstance(root, unreal.MaterialInstance) and root.get_editor_property("parent"):
            root = root.get_editor_property("parent")
            chain.append(root.get_path_name())
        d["chain"] = chain
        if isinstance(root, unreal.Material):
            d["root_props"] = {k: _s(root.get_editor_property(k)) for k in MAT_PROPS if _try(root, k)}
    return d


def _try(o, k):
    try:
        o.get_editor_property(k)
        return True
    except Exception:
        return False


def run(result_file=None, assets=None, folder="", **_):
    out = {"ok": True, "lines": [], "assets": [], "unexpected_add": [], "items": {}}
    eal = unreal.EditorAssetLibrary
    names = list(assets or [])
    if folder:
        unreal.AssetRegistryHelpers.get_asset_registry().scan_paths_synchronous([folder], True)
        names += sorted(eal.list_assets(folder, True, False))
    for n in names:
        a = eal.load_asset(n)
        out["items"][n] = mi_state(a) if a else {"loaded": False}
    if result_file:
        with open(result_file, "w", encoding="utf-8") as f:
            json.dump(out, f, default=str)
    return out
