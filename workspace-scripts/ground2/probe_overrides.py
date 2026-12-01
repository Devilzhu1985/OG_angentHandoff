"""[runs INSIDE Unreal] Read-only: for each mesh, its placed-actor packages and which MIs those actor
packages reference (= per-actor material overrides, since actors only reference MIs they override)."""
import json
import unreal


def run(result_file=None, meshes=None, **_):
    ar = unreal.AssetRegistryHelpers.get_asset_registry()
    hard = unreal.AssetRegistryDependencyOptions(
        include_soft_package_references=False, include_hard_package_references=True,
        include_searchable_names=False, include_soft_management_references=False,
        include_hard_management_references=False)
    out = {"ok": True, "lines": [], "meshes": {}}
    for m in meshes or []:
        combos = {}
        for r in ar.get_referencers(m, hard) or []:
            r = str(r)
            if "__ExternalActors__" not in r:
                continue
            mats = []
            for d in ar.get_dependencies(r, hard) or []:
                d = str(d)
                ads = ar.get_assets_by_package_name(d)
                if ads and "Material" in str(ads[0].asset_class_path.asset_name):
                    mats.append(d)
            key = " + ".join(sorted(mats)) or "(mesh default)"
            lvl = r.split("__ExternalActors__")[1].rsplit("/", 3)[0]
            combos.setdefault(key, {}).setdefault(lvl, 0)
            combos[key][lvl] += 1
        out["meshes"][m] = combos
    if result_file:
        json.dump(out, open(result_file, "w", encoding="utf-8"), default=str)
    return out
