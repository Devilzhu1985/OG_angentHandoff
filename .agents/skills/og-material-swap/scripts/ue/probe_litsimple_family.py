"""[runs INSIDE Unreal] Read-only: every MI parented (directly) to M_Emissive_Lit_Simple
in the project, with its own overrides, plus how many packages reference it."""
import json
import unreal

MASTER = "/Game/OG2/IMMOArts/Materials/02_MasterMaterials/M_Emissive_Lit_Simple"


def _s(v):
    if isinstance(v, unreal.LinearColor):
        return [round(v.r, 5), round(v.g, 5), round(v.b, 5), round(v.a, 5)]
    return v.get_path_name() if hasattr(v, "get_path_name") else v


def run(result_file=None, skip_prefix="/Game/Developers/hongczhu/EmissiveSwap_Atrium/", **_):
    ar = unreal.AssetRegistryHelpers.get_asset_registry()
    hard = unreal.AssetRegistryDependencyOptions(
        include_soft_package_references=False, include_hard_package_references=True,
        include_searchable_names=False, include_soft_management_references=False,
        include_hard_management_references=False)
    out = {"ok": True, "lines": [], "mis": {}}
    todo = [str(p) for p in (ar.get_referencers(MASTER, hard) or [])]
    seen = set()
    while todo:
        p = todo.pop()
        if p in seen or p.startswith(skip_prefix):
            continue
        seen.add(p)
        ads = ar.get_assets_by_package_name(p)
        if not ads or "MaterialInstance" not in str(ads[0].asset_class_path.asset_name):
            continue
        a = unreal.EditorAssetLibrary.load_asset(p)
        if not isinstance(a, unreal.MaterialInstanceConstant):
            continue
        par = a.get_editor_property("parent")
        refs = [str(r) for r in (ar.get_referencers(p, hard) or [])]
        out["mis"][p] = {
            "parent": par.get_path_name() if par else None,
            "scalars": {str(x.parameter_info.name): x.parameter_value for x in a.get_editor_property("scalar_parameter_values")},
            "vectors": {str(x.parameter_info.name): _s(x.parameter_value) for x in a.get_editor_property("vector_parameter_values")},
            "textures": {str(x.parameter_info.name): _s(x.parameter_value) for x in a.get_editor_property("texture_parameter_values")},
            "n_refs": len(refs),
            "child_mis": [r for r in refs if "MaterialInstance" in str((ar.get_assets_by_package_name(r) or [None])[0].asset_class_path.asset_name if ar.get_assets_by_package_name(r) else "")],
        }
        # chains: children of this MI are also Lit_Simple family
        for r in refs:
            if r not in seen:
                todo.append(r)
    out["lines"].append("%d MIs in the M_Emissive_Lit_Simple family" % len(out["mis"]))
    if result_file:
        json.dump(out, open(result_file, "w", encoding="utf-8"), default=str)
    return {"ok": True, "lines": out["lines"]}
