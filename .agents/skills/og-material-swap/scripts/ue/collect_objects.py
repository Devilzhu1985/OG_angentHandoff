"""[runs INSIDE Unreal] READ-ONLY: collect every rendered object in the loaded
LI_LA_KWC_Atrium_01 level instance (+ the level instances nested in it):
actor, component, mesh, per-slot materials, ISM instance count. Also collects,
for every unique material, its parent chain, root properties and the resolved
values of all emissive-related parameters. Writes JSON to out_path. Saves nothing.

params: worlds=[source world package names in scope], out_path=...
"""
import json
import re
import unreal

mel = unreal.MaterialEditingLibrary
KW = ("emis", "emmis", "glow", "light", "bright", "intens", "tod", "neon", "led", "flicker")
LVL_RX = re.compile(r"^/Temp(/.+?)_LevelInstance_[0-9a-f]+_\d+\.")


def _s(v):
    if isinstance(v, unreal.LinearColor):
        return [round(v.r, 5), round(v.g, 5), round(v.b, 5), round(v.a, 5)]
    if hasattr(v, "get_path_name"):
        return v.get_path_name()
    return v if isinstance(v, (int, float, bool, str)) or v is None else str(v)


def src_world(level):
    p = level.get_path_name().split(":")[0]
    m = LVL_RX.match(p)
    return m.group(1) if m else p.split(".")[0]


root_cache = {}


def root_info(root):
    k = root.get_path_name()
    if k in root_cache:
        return root_cache[k]
    d = {"path": k}
    for p in ("blend_mode", "shading_model", "material_domain", "two_sided", "use_material_attributes"):
        try:
            d[p] = _s(root.get_editor_property(p))
        except Exception:
            pass
    try:
        d["emissive_pin"] = mel.get_material_property_input_node(root, unreal.MaterialProperty.MP_EMISSIVE_COLOR) is not None
    except Exception:
        d["emissive_pin"] = None
    names = {}
    for kind, fn in (("s", mel.get_scalar_parameter_names), ("v", mel.get_vector_parameter_names),
                     ("t", mel.get_texture_parameter_names), ("w", mel.get_static_switch_parameter_names)):
        try:
            names[kind] = [str(n) for n in fn(root) if any(x in str(n).lower() for x in KW)]
        except Exception:
            names[kind] = []
    d["names"] = names
    defaults = {}
    for n in names["s"]:
        defaults[n] = mel.get_material_default_scalar_parameter_value(root, n)
    for n in names["v"]:
        defaults[n] = _s(mel.get_material_default_vector_parameter_value(root, n))
    for n in names["t"]:
        defaults[n] = _s(mel.get_material_default_texture_parameter_value(root, n))
    for n in names["w"]:
        defaults[n] = mel.get_material_default_static_switch_parameter_value(root, n)
    d["defaults"] = defaults
    root_cache[k] = d
    return d


mat_cache = {}


def mat_info(m):
    k = m.get_path_name()
    if k in mat_cache:
        return k
    d = {"class": m.get_class().get_name(), "chain": []}
    cur = m
    for _ in range(16):
        if isinstance(cur, unreal.MaterialInstance):
            par = cur.get_editor_property("parent")
            if not par:
                d["broken"] = True
                break
            d["chain"].append(par.get_path_name())
            cur = par
        else:
            break
    root = cur if isinstance(cur, unreal.Material) else None
    d["root"] = root.get_path_name() if root else None
    if root:
        ri = root_info(root)
        vals = {}
        mic = m if isinstance(m, unreal.MaterialInstanceConstant) else None
        if mic is None and isinstance(m, unreal.MaterialInstance):
            # MID or other: resolve against nearest constant parent
            p = m.get_editor_property("parent")
            while p is not None and not isinstance(p, unreal.MaterialInstanceConstant) and isinstance(p, unreal.MaterialInstance):
                p = p.get_editor_property("parent")
            mic = p if isinstance(p, unreal.MaterialInstanceConstant) else None
        if mic is not None:
            for n in ri["names"]["s"]:
                vals[n] = mel.get_material_instance_scalar_parameter_value(mic, n)
            for n in ri["names"]["v"]:
                vals[n] = _s(mel.get_material_instance_vector_parameter_value(mic, n))
            for n in ri["names"]["t"]:
                vals[n] = _s(mel.get_material_instance_texture_parameter_value(mic, n))
            for n in ri["names"]["w"]:
                vals[n] = mel.get_material_instance_static_switch_parameter_value(mic, n)
        else:
            vals = dict(ri["defaults"])
        d["vals"] = vals
    mat_cache[k] = d
    return k


def run(result_file=None, worlds=None, out_path="", **_):
    out = {"ok": True, "lines": []}
    worlds = set(worlds or [])
    w = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    acts = unreal.GameplayStatics.get_all_actors_of_class(w, unreal.Actor)
    objs = []
    lvl_count = {}
    skipped_cls = {}
    for a in acts:
        lv = a.get_level()
        if not lv:
            continue
        sw = src_world(lv)
        if sw not in worlds:
            continue
        lvl_count[sw] = lvl_count.get(sw, 0) + 1
        acls = a.get_class().get_name()
        if acls in ("WorldPartitionHLOD",):
            continue
        loc = a.get_actor_location()
        base = {"world": sw, "level": lv.get_path_name().split(":")[0], "actor": a.get_actor_label(),
                "actor_path": a.get_path_name(), "actor_class": acls,
                "loc": [round(loc.x, 1), round(loc.y, 1), round(loc.z, 1)]}
        for c in a.get_components_by_class(unreal.PrimitiveComponent):
            ccls = c.get_class().get_name()
            row = dict(base, comp=c.get_name(), comp_class=ccls)
            try:
                if isinstance(c, unreal.StaticMeshComponent):
                    sm = c.get_editor_property("static_mesh")
                    if not sm:
                        continue
                    row["mesh"] = sm.get_path_name()
                    row["mats"] = [mat_info(m) if m else None for m in c.get_materials()]
                    try:
                        row["overrides"] = [x.get_path_name() if x else None
                                            for x in c.get_editor_property("override_materials")]
                    except Exception:
                        row["overrides"] = []
                    if isinstance(c, unreal.InstancedStaticMeshComponent):
                        row["n_inst"] = c.get_instance_count()
                elif isinstance(c, unreal.SkeletalMeshComponent):
                    sk = c.get_editor_property("skeletal_mesh_asset") if hasattr(c, "skeletal_mesh_asset") else None
                    row["mesh"] = sk.get_path_name() if sk else None
                    row["mats"] = [mat_info(m) if m else None for m in c.get_materials()]
                else:
                    skipped_cls[ccls] = skipped_cls.get(ccls, 0) + 1
                    continue
            except Exception as e:
                row["err"] = str(e)
            objs.append(row)
        for c in a.get_components_by_class(unreal.DecalComponent):
            m = c.get_editor_property("decal_material")
            if m:
                objs.append(dict(base, comp=c.get_name(), comp_class="DecalComponent",
                                 mats=[mat_info(m)],
                                 decal_size=_s(c.get_editor_property("decal_size"))))
    data = {"objects": objs, "materials": mat_cache, "roots": root_cache,
            "actors_per_world": lvl_count, "skipped_component_classes": skipped_cls}
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(data, f, default=str)
    out["lines"].append("%d objects, %d materials, %d roots, %d worlds" %
                        (len(objs), len(mat_cache), len(root_cache), len(lvl_count)))
    out["actors_per_world"] = lvl_count
    if result_file:
        with open(result_file, "w", encoding="utf-8") as f:
            json.dump(out, f, default=str)
    return out
