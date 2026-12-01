"""[runs INSIDE Unreal] Read-only registry query: for each MI, who references it
and a representative StaticMesh to show it on. Loads nothing."""
import json
import unreal


def run(result_file=None, mis=None, **_):
    ar = unreal.AssetRegistryHelpers.get_asset_registry()
    hard = unreal.AssetRegistryDependencyOptions(
        include_soft_package_references=False, include_hard_package_references=True,
        include_searchable_names=False, include_soft_management_references=False,
        include_hard_management_references=False)
    cls_cache = {}

    def cls(p):
        if p not in cls_cache:
            ads = ar.get_assets_by_package_name(p)
            cls_cache[p] = str(ads[0].asset_class_path.asset_name) if ads else "<missing>"
        return cls_cache[p]

    out = {"ok": True, "lines": [], "items": {}}
    for mi in mis or []:
        refs = [str(r) for r in (ar.get_referencers(mi, hard) or [])]
        d = {"n_refs": len(refs), "mesh_slot": [], "actor": [], "bp": [], "child_mi": [], "other": []}
        for r in refs:
            c = cls(r)
            if c == "StaticMesh":
                d["mesh_slot"].append(r)
            elif c in ("MaterialInstanceConstant",):
                d["child_mi"].append(r)
            elif r.startswith("/Game/__ExternalActors__/") or c.endswith("Actor") or c.endswith("_C"):
                if len(d["actor"]) < 40:
                    meshes = [str(x) for x in (ar.get_dependencies(r, hard) or []) if cls(str(x)) == "StaticMesh"]
                    d["actor"].append({"pkg": r, "cls": c, "meshes": meshes[:3]})
                else:
                    d.setdefault("actor_more", 0)
                    d["actor_more"] = d["actor_more"] + 1
            elif c == "Blueprint":
                meshes = [str(x) for x in (ar.get_dependencies(r, hard) or []) if cls(str(x)) == "StaticMesh"]
                d["bp"].append({"pkg": r, "meshes": meshes[:5]})
            else:
                d["other"].append((r, c))
        out["items"][mi] = d
    if result_file:
        with open(result_file, "w", encoding="utf-8") as f:
            json.dump(out, f, default=str)
    return {"ok": True, "lines": ["%d" % len(out["items"])]}
