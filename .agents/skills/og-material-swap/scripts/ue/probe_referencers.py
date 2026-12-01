"""[runs INSIDE Unreal] Read-only: full hard-referencer list for given MIs, with class
and on-disk file (uasset/umap) for every referencing package."""
import json
import os
import unreal


def run(result_file=None, mis=None, **_):
    ar = unreal.AssetRegistryHelpers.get_asset_registry()
    hard = unreal.AssetRegistryDependencyOptions(
        include_soft_package_references=False, include_hard_package_references=True,
        include_searchable_names=False, include_soft_management_references=False,
        include_hard_management_references=False)
    content = unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_content_dir())
    out = {"ok": True, "lines": [], "items": {}}
    for mi in mis or []:
        rows = []
        for r in ar.get_referencers(mi, hard) or []:
            r = str(r)
            ads = ar.get_assets_by_package_name(r)
            cls = str(ads[0].asset_class_path.asset_name) if ads else "<none>"
            if r.startswith("/Game/"):
                base = os.path.join(content, *r[len("/Game/"):].split("/"))
                disk = base + (".umap" if os.path.exists(base + ".umap") else ".uasset")
            else:
                disk = None
            rows.append({"pkg": r, "cls": cls, "disk": os.path.normpath(disk) if disk else None})
        out["items"][mi] = rows
    if result_file:
        json.dump(out, open(result_file, "w", encoding="utf-8"), default=str)
    return out
