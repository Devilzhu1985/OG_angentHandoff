"""[runs INSIDE Unreal] Read-only: material dependencies of a package (BP / mesh / actor),
plus the BP's component override materials and construction-script MID sources if loadable.
params: pkg="/Game/..." """
import json
import unreal


def run(result_file=None, pkg="", **_):
    ar = unreal.AssetRegistryHelpers.get_asset_registry()
    hard = unreal.AssetRegistryDependencyOptions(
        include_soft_package_references=False, include_hard_package_references=True,
        include_searchable_names=False, include_soft_management_references=False,
        include_hard_management_references=False)
    out = {"ok": True, "lines": [], "deps": []}
    for d in ar.get_dependencies(pkg, hard) or []:
        d = str(d)
        ads = ar.get_assets_by_package_name(d)
        c = str(ads[0].asset_class_path.asset_name) if ads else "?"
        if "Material" in c or c in ("StaticMesh", "SkeletalMesh"):
            row = {"pkg": d, "cls": c}
            if "MaterialInstance" in c:
                a = unreal.EditorAssetLibrary.load_asset(d)
                p = a.get_editor_property("parent") if a else None
                row["parent"] = p.get_path_name() if p else None
            if c == "StaticMesh":
                sm = unreal.EditorAssetLibrary.load_asset(d)
                row["slots"] = [m.get_path_name() if m else None for m in
                                [sm.get_material(i) for i in range(len(sm.static_materials))]] if sm else []
            out["deps"].append(row)
    if result_file:
        json.dump(out, open(result_file, "w", encoding="utf-8"), default=str)
    return out
