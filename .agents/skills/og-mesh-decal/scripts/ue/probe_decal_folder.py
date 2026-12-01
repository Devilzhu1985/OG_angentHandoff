"""[runs INSIDE Unreal] READ-ONLY survey of a decal folder for a decal -> mesh-decal conversion.
- every MaterialInstanceConstant in `folder` (recursive): parent chain, root material, root domain / blend mode /
  decal blend mode, texture + scalar + vector overrides
- every StaticMesh in `folder`: slots -> material -> root domain, bounds (cm), triangle count LOD0
- Blueprints in `folder`: component classes + decal materials they reference (registry deps only)
- every Material under `masters_root` whose domain is DeferredDecal (candidate masters), plus their scalar/texture
  parameter names
Saves nothing, loads assets only. params: folder, masters_root, out_path"""
import json

import unreal

eal = unreal.EditorAssetLibrary
mel = unreal.MaterialEditingLibrary


def _s(v):
    return str(v).split(".")[-1].rstrip(">").split(":")[0] if v is not None else None


def _root(mi):
    chain, cur = [], mi
    while isinstance(cur, unreal.MaterialInstance):
        chain.append(cur.get_path_name().split(".")[0])
        cur = cur.get_editor_property("parent")
    return chain, cur


def _mat_info(m):
    if not isinstance(m, unreal.Material):
        return {"root": m.get_path_name().split(".")[0] if m else None}
    d = {"root": m.get_path_name().split(".")[0]}
    for k in ("material_domain", "blend_mode", "decal_blend_mode", "two_sided", "shading_model"):
        try:
            d[k] = _s(m.get_editor_property(k))
        except Exception:
            pass
    return d


def _params(mi):
    out = {"tex": {}, "scal": {}, "vec": {}}
    for p in mi.get_editor_property("texture_parameter_values") or []:
        v = p.get_editor_property("parameter_value")
        out["tex"][str(p.get_editor_property("parameter_info").get_editor_property("name"))] = \
            v.get_path_name().split(".")[0] if v else None
    for p in mi.get_editor_property("scalar_parameter_values") or []:
        out["scal"][str(p.get_editor_property("parameter_info").get_editor_property("name"))] = \
            round(p.get_editor_property("parameter_value"), 4)
    for p in mi.get_editor_property("vector_parameter_values") or []:
        c = p.get_editor_property("parameter_value")
        out["vec"][str(p.get_editor_property("parameter_info").get_editor_property("name"))] = \
            [round(c.r, 4), round(c.g, 4), round(c.b, 4), round(c.a, 4)]
    return out


def run(result_file=None, folder="", masters_root="/Game/OG2/IMMOArts/Materials", out_path="", **_):
    ar = unreal.AssetRegistryHelpers.get_asset_registry()
    hard = unreal.AssetRegistryDependencyOptions(False, True, False, False, False)
    res = {"mis": {}, "meshes": {}, "bps": {}, "other": {}, "masters": {}}
    for ad in ar.get_assets_by_path(folder, True) or []:
        cls = str(ad.asset_class_path.asset_name)
        pkg = str(ad.package_name)
        if cls == "MaterialInstanceConstant":
            mi = eal.load_asset(pkg)
            chain, root = _root(mi)
            res["mis"][pkg] = dict(chain=chain[1:], **_mat_info(root), **_params(mi))
        elif cls == "StaticMesh":
            sm = eal.load_asset(pkg)
            b = sm.get_bounding_box()
            slots = []
            for s in sm.static_materials:
                m = s.material_interface
                info = {"slot": str(s.material_slot_name), "mi": m.get_path_name().split(".")[0] if m else None}
                if m:
                    info.update(_mat_info(_root(m)[1]))
                slots.append(info)
            try:
                tris = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem).get_number_verts(sm, 0)
            except Exception:
                tris = None
            res["meshes"][pkg] = {"slots": slots, "verts_lod0": tris,
                                  "size_cm": [round(b.max.x - b.min.x, 2), round(b.max.y - b.min.y, 2),
                                              round(b.max.z - b.min.z, 2)]}
        elif cls == "Blueprint":
            res["bps"][pkg] = sorted(str(d) for d in (ar.get_dependencies(pkg, hard) or [])
                                     if not str(d).startswith("/Script/"))
        else:
            res["other"][pkg] = cls
    for ad in ar.get_assets_by_path(masters_root, True) or []:
        if str(ad.asset_class_path.asset_name) != "Material":
            continue
        pkg = str(ad.package_name)
        m = eal.load_asset(pkg)
        try:
            dom = _s(m.get_editor_property("material_domain"))
        except Exception:
            continue
        if "DECAL" not in (dom or "").upper():
            continue
        info = _mat_info(m)
        try:
            info["scalar_params"] = [str(x) for x in mel.get_scalar_parameter_names(m)]
            info["texture_params"] = [str(x) for x in mel.get_texture_parameter_names(m)]
            info["vector_params"] = [str(x) for x in mel.get_vector_parameter_names(m)]
            info["switch_params"] = [str(x) for x in mel.get_static_switch_parameter_names(m)]
        except Exception as ex:
            info["params_error"] = str(ex)
        res["masters"][pkg] = info
    json.dump(res, open(out_path, "w", encoding="utf-8"), indent=1)
    out = {"ok": True, "lines": ["mis %d, meshes %d, bps %d, other %d, decal masters %d" % (
        len(res["mis"]), len(res["meshes"]), len(res["bps"]), len(res["other"]), len(res["masters"]))]}
    json.dump(out, open(result_file, "w"))
    return out
