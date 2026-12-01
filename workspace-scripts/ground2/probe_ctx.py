"""[runs INSIDE Unreal] Read-only: mesh bounds / UV channels / slot materials + referencer counts of assets."""
import json
import unreal


def run(result_file=None, meshes=None, refs=None, **_):
    ar = unreal.AssetRegistryHelpers.get_asset_registry()
    hard = unreal.AssetRegistryDependencyOptions(
        include_soft_package_references=False, include_hard_package_references=True,
        include_searchable_names=False, include_soft_management_references=False,
        include_hard_management_references=False)
    out = {"ok": True, "lines": [], "meshes": {}, "refs": {}, "parents": {}}
    for m in meshes or []:
        sm = unreal.EditorAssetLibrary.load_asset(m)
        b = sm.get_bounds()
        d = {"size_cm": [round(b.box_extent.x * 2, 1), round(b.box_extent.y * 2, 1), round(b.box_extent.z * 2, 1)],
             "tris": sm.get_num_triangles(0),
             "slots": [(str(s.material_slot_name), s.material_interface.get_path_name() if s.material_interface else None)
                       for s in sm.static_materials]}
        out["meshes"][m] = d
    for r in refs or []:
        rows = [str(x) for x in (ar.get_referencers(r, hard) or [])]
        cls = {}
        for x in rows:
            ads = ar.get_assets_by_package_name(x)
            c = str(ads[0].asset_class_path.asset_name) if ads else "?"
            cls[c] = cls.get(c, 0) + 1
        maps = {}
        for x in rows:
            if "__ExternalActors__" in x:
                k = x.split("__ExternalActors__")[1].rsplit("/", 4)[0]
                maps[k] = maps.get(k, 0) + 1
        out["refs"][r] = {"n": len(rows), "by_class": cls, "by_map": maps,
                          "non_actor": [x for x in rows if "__ExternalActors__" not in x][:30]}
        a = unreal.EditorAssetLibrary.load_asset(r)
        if isinstance(a, unreal.MaterialInstance):
            ch, cur = [], a
            while isinstance(cur, unreal.MaterialInstance) and cur.get_editor_property("parent"):
                cur = cur.get_editor_property("parent")
                ch.append(cur.get_path_name())
            out["parents"][r] = ch
    if result_file:
        json.dump(out, open(result_file, "w", encoding="utf-8"), default=str)
    return out
