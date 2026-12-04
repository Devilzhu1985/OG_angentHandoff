"""[runs INSIDE Unreal] Read-only probe for lighting BP creation.

Params (JSON):
  meshes:            list[str]  — /Game/... StaticMesh asset paths to inspect
  target_location:   list[float] | None — [x, y, z] to find matching actors & nearby lights
  search_radius:     float = 300.0
  inspect_slots_for: list[str]  — StaticMesh paths whose per-slot triangle Z/radius bounds
                                  should be measured via GeometryScript (identifies glass vs socket)
  bp_dir:            str = "/Game/OG2/IMMOArts/Environments/Props/Common/Lighting/BP"
  mi_dir:            str = "/Game/OG2/IMMOArts/Environments/Props/Common/Lighting/MI"
"""
from __future__ import annotations

import json
import unreal

DEFAULT_BP_DIR = "/Game/OG2/IMMOArts/Environments/Props/Common/Lighting/BP"
DEFAULT_MI_DIR = "/Game/OG2/IMMOArts/Environments/Props/Common/Lighting/MI"


def _mat_info(mat):
    if not mat:
        return None
    info = {
        "path": mat.get_path_name(),
        "class": mat.get_class().get_name(),
    }
    if isinstance(mat, unreal.MaterialInstance):
        chain = []
        cur = mat
        for _ in range(12):
            p = cur.get_editor_property("parent") if hasattr(cur, "get_editor_property") else None
            if not p:
                break
            chain.append(p.get_path_name())
            if not isinstance(p, unreal.MaterialInstance):
                break
            cur = p
        info["parent_chain"] = chain
        MEL = unreal.MaterialEditingLibrary
        try:
            s_names = list(MEL.get_scalar_parameter_names(mat))
            v_names = list(MEL.get_vector_parameter_names(mat))
            info["scalars"] = {
                str(n): float(MEL.get_material_instance_scalar_parameter_value(mat, n))
                for n in s_names
                if any(k in str(n).lower() for k in ("emiss", "bright", "light", "turn", "switch", "mult", "intens", "glow"))
            }
            info["vectors"] = {
                str(n): str(MEL.get_material_instance_vector_parameter_value(mat, n))
                for n in v_names
                if any(k in str(n).lower() for k in ("emiss", "color", "light", "tint"))
            }
        except Exception as exc:
            info["param_err"] = str(exc)
    return info


def _inspect_slot_geometry(sm):
    dm = unreal.DynamicMesh()
    opts = unreal.GeometryScriptCopyMeshFromAssetOptions()
    req = unreal.GeometryScriptMeshReadLOD(
        lod_type=unreal.GeometryScriptLODType.MAX_AVAILABLE, lod_index=0
    )
    unreal.GeometryScript_AssetUtils.copy_mesh_from_static_mesh_v2(sm, dm, opts, req)
    mat_ids = {}
    tri_count = dm.get_triangle_count()
    for tid in range(tri_count):
        mid_res = unreal.GeometryScript_Materials.get_triangle_material_id(dm, tid)
        mid = int(mid_res[0] if isinstance(mid_res, tuple) else mid_res)
        v = unreal.GeometryScript_MeshQueries.get_triangle_positions(dm, tid)
        pts = [v[1], v[2], v[3]] if len(v) >= 4 else []
        st = mat_ids.setdefault(mid, {"tris": 0, "min_z": 1e9, "max_z": -1e9, "max_r": 0.0})
        st["tris"] += 1
        for p in pts:
            st["min_z"] = min(st["min_z"], p.z)
            st["max_z"] = max(st["max_z"], p.z)
            st["max_r"] = max(st["max_r"], (p.x * p.x + p.y * p.y) ** 0.5)
    static_mats = sm.get_editor_property("static_materials")
    sections = []
    for mid, st in sorted(mat_ids.items()):
        smat = static_mats[mid] if mid < len(static_mats) else None
        sections.append({
            "slot": mid,
            "slot_name": str(smat.material_slot_name) if smat else "?",
            "tris": st["tris"],
            "min_z": round(st["min_z"], 3),
            "max_z": round(st["max_z"], 3),
            "max_r": round(st["max_r"], 3),
        })
    return {"total_tris": int(tri_count), "sections": sections}


def run(
    result_file=None,
    meshes=None,
    target_location=None,
    search_radius=300.0,
    inspect_slots_for=None,
    bp_dir=DEFAULT_BP_DIR,
    mi_dir=DEFAULT_MI_DIR,
    **_,
):
    out = {"ok": False}
    try:
        meshes = list(meshes or [])
        inspect_slots = set(inspect_slots_for or [])
        ed_sub = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)
        eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
        eal = unreal.EditorAssetLibrary
        world = ed_sub.get_editor_world()

        out["world"] = world.get_path_name() if world else ""
        out["dirty_maps"] = [p.get_name() for p in unreal.EditorLoadingAndSavingUtils.get_dirty_map_packages()]
        out["dirty_content"] = [p.get_name() for p in unreal.EditorLoadingAndSavingUtils.get_dirty_content_packages()]
        out["existing_lighting_bps"] = sorted(eal.list_assets(bp_dir, recursive=False, include_folder=False)) if eal.does_directory_exist(bp_dir) else []
        out["existing_lighting_mis"] = sorted(eal.list_assets(mi_dir, recursive=False, include_folder=False)) if eal.does_directory_exist(mi_dir) else []

        mesh_data = {}
        mesh_pkgs = set()
        for path in meshes:
            pkg = path.split(".")[0]
            mesh_pkgs.add(pkg)
            sm = unreal.load_asset(pkg)
            if not sm:
                mesh_data[pkg] = {"error": f"missing: {pkg}"}
                continue
            b = sm.get_bounds()
            mats = []
            for idx, smat in enumerate(sm.get_editor_property("static_materials")):
                mats.append({
                    "slot": idx,
                    "slot_name": str(smat.material_slot_name),
                    "material": _mat_info(smat.material_interface),
                })
            entry = {
                "path": sm.get_path_name(),
                "bounds_origin": [round(b.origin.x, 4), round(b.origin.y, 4), round(b.origin.z, 4)],
                "bounds_extent": [round(b.box_extent.x, 4), round(b.box_extent.y, 4), round(b.box_extent.z, 4)],
                "materials": mats,
            }
            if pkg in inspect_slots or path in inspect_slots:
                entry["slot_geometry"] = _inspect_slot_geometry(sm)
            mesh_data[pkg] = entry
        out["meshes"] = mesh_data

        target_vec = (
            unreal.Vector(float(target_location[0]), float(target_location[1]), float(target_location[2]))
            if target_location and len(target_location) == 3
            else None
        )
        matched_actors = []
        nearby_lights = []
        for a in eas.get_all_level_actors():
            loc = a.get_actor_location()
            dist = (loc - target_vec).length() if target_vec else 0.0
            if mesh_pkgs and isinstance(a, unreal.StaticMeshActor):
                smc = a.get_editor_property("static_mesh_component")
                sm = smc.get_editor_property("static_mesh") if smc else None
                sm_pkg = sm.get_path_name().split(".")[0] if sm else ""
                if sm_pkg in mesh_pkgs:
                    rot = a.get_actor_rotation()
                    sc = a.get_actor_scale3d()
                    matched_actors.append({
                        "name": a.get_name(),
                        "label": a.get_actor_label(),
                        "mesh": sm_pkg,
                        "loc": [round(loc.x, 4), round(loc.y, 4), round(loc.z, 4)],
                        "rot": [round(rot.pitch, 4), round(rot.yaw, 4), round(rot.roll, 4)],
                        "scale": [round(sc.x, 4), round(sc.y, 4), round(sc.z, 4)],
                        "dist_to_target": round(dist, 2),
                        "runtime_grid": str(a.get_editor_property("runtime_grid")),
                        "folder": str(a.get_folder_path()),
                        "outer": a.get_outer().get_path_name() if a.get_outer() else "",
                    })
            if target_vec and dist <= float(search_radius):
                lcomps = a.get_components_by_class(unreal.LightComponent)
                if lcomps:
                    cinfos = []
                    for lc in lcomps:
                        wloc = lc.get_world_location()
                        wrot = lc.get_world_rotation()
                        ci = {
                            "name": lc.get_name(),
                            "class": lc.get_class().get_name(),
                            "world_loc": [round(wloc.x, 3), round(wloc.y, 3), round(wloc.z, 3)],
                            "world_rot": [round(wrot.pitch, 3), round(wrot.yaw, 3), round(wrot.roll, 3)],
                            "mobility": str(lc.get_editor_property("mobility")),
                            "intensity": float(lc.get_editor_property("intensity")),
                            "light_color": str(lc.get_editor_property("light_color")),
                            "cast_shadows": bool(lc.get_editor_property("cast_shadows")),
                            "volumetric_scattering_intensity": float(lc.get_editor_property("volumetric_scattering_intensity")),
                        }
                        for prop in (
                            "intensity_units", "attenuation_radius", "source_radius",
                            "inner_cone_angle", "outer_cone_angle", "use_temperature",
                            "temperature", "indirect_lighting_intensity",
                        ):
                            try:
                                ci[prop] = str(lc.get_editor_property(prop))
                            except Exception:
                                pass
                        cinfos.append(ci)
                    nearby_lights.append({
                        "name": a.get_name(),
                        "label": a.get_actor_label(),
                        "class": a.get_class().get_name(),
                        "dist": round(dist, 2),
                        "components": cinfos,
                    })

        out["matched_actor_count"] = len(matched_actors)
        out["matched_actors"] = sorted(matched_actors, key=lambda x: x["dist_to_target"])[:40]
        out["nearby_lights"] = sorted(nearby_lights, key=lambda x: x["dist"])
        out["ok"] = True
    except Exception as ex:
        out["error"] = f"{type(ex).__name__}: {ex}"

    if result_file:
        with open(result_file, "w", encoding="utf-8") as f:
            json.dump(out, f, indent=2, default=str)
    return out
