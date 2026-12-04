"""[runs INSIDE Unreal] Generic ParaExposed lighting Blueprint builder.

Creates a new Actor Blueprint from a JSON spec following og-lighting-bp rules:
  - Root mobility Static, actor scale 1.0 (component scale applied on StaticMeshComponents)
  - Supports 1+ StaticMeshComponents with optional per-slot material overrides
  - Supports SpotLight or PointLight (Stationary or Movable, Lumens/Candelas/Unitless)
  - Exposes canonical instance-editable Light variables (reads LightColor default from bulb ON MI if omitted)
  - Wires UCS via IGMaestroGraphAPI with mandatory TRUE-only LightOff branch (asserts else == 0 connections)
  - Bulb modes:
      * "off_mic": TRUE branch calls SetMaterial(slot, off_mi) (default rule, no DMI)
      * "dmi":     CreateDynamicMaterialInstance(slot) -> SetVectorParameterValue(color_param, LightColor),
                   TRUE branch calls SetScalarParameterValue(off_param, off_value) (requires Hong approval)
      * "none":    Light toggle only, no bulb material graph nodes
  - Compiles (asserts 0 errors / 0 warnings), validates, and saves. Refuses to overwrite existing BP.
"""
from __future__ import annotations

import json
import unreal

DEFAULT_BP_DIR = "/Game/OG2/IMMOArts/Environments/Props/Common/Lighting/BP"

MOBILITY_MAP = {
    "static": unreal.ComponentMobility.STATIC,
    "stationary": unreal.ComponentMobility.STATIONARY,
    "movable": unreal.ComponentMobility.MOVABLE,
}
UNITS_MAP = {
    "unitless": unreal.LightUnits.UNITLESS,
    "candelas": unreal.LightUnits.CANDELAS,
    "lumens": unreal.LightUnits.LUMENS,
    "ev": unreal.LightUnits.EV,
}


def _vec(arr, default=(0.0, 0.0, 0.0)):
    vals = arr if (arr and len(arr) == 3) else default
    return unreal.Vector(float(vals[0]), float(vals[1]), float(vals[2]))


def _rot(arr, default=(0.0, 0.0, 0.0)):
    vals = arr if (arr and len(arr) == 3) else default
    return unreal.Rotator(pitch=float(vals[0]), yaw=float(vals[1]), roll=float(vals[2]))


def run(
    result_file=None,
    bp_name="",
    bp_dir=DEFAULT_BP_DIR,
    category="Light",
    components=None,
    light=None,
    defaults=None,
    bulb=None,
    **_,
):
    out = {"ok": False, "lines": []}
    log = out["lines"].append

    try:
        if not bp_name:
            raise ValueError("bp_name is required")
        bp_path = f"{bp_dir.rstrip('/')}/{bp_name}"
        eal = unreal.EditorAssetLibrary
        if eal.does_asset_exist(bp_path):
            raise RuntimeError(f"Refusing to overwrite existing BP: {bp_path}")

        components = list(components or [])
        if not components:
            raise ValueError("At least one mesh component entry is required in `components`")

        light_cfg = dict(light or {})
        light_type = str(light_cfg.get("type", "SpotLight")).strip()
        light_name = str(light_cfg.get("name", light_type)).strip()
        is_spot = light_type.lower() == "spotlight"
        if light_type.lower() not in ("spotlight", "pointlight"):
            raise ValueError(f"Unsupported light.type: {light_type} (use SpotLight or PointLight)")

        bulb_cfg = dict(bulb or {"mode": "none"})
        bulb_mode = str(bulb_cfg.get("mode", "none")).lower()
        if bulb_mode not in ("none", "off_mic", "dmi"):
            raise ValueError(f"Unsupported bulb.mode: {bulb_mode} (use none, off_mic, or dmi)")

        # Resolve LightColor default from bulb ON MI when not explicitly provided
        defs = dict(defaults or {})
        color_default = defs.get("LightColor")
        if not color_default:
            on_mi_path = bulb_cfg.get("on_mi")
            color_param = bulb_cfg.get("color_param", "Emissive Color")
            if on_mi_path:
                on_mi = unreal.load_asset(on_mi_path)
                if on_mi:
                    try:
                        ec = unreal.MaterialEditingLibrary.get_material_instance_vector_parameter_value(on_mi, color_param)
                        color_default = "(R=%.6f,G=%.6f,B=%.6f,A=%.6f)" % (ec.r, ec.g, ec.b, ec.a)
                    except Exception:
                        pass
        if not color_default:
            color_default = "(R=1.000000,G=1.000000,B=1.000000,A=1.000000)"

        api = unreal.IGMaestroGraphAPI
        bel = unreal.BlueprintEditorLibrary
        sds = unreal.get_engine_subsystem(unreal.SubobjectDataSubsystem)
        SDL = unreal.SubobjectDataBlueprintFunctionLibrary

        bp = unreal.AssetToolsHelpers.get_asset_tools().create_asset(
            bp_name, bp_dir, unreal.Blueprint, unreal.BlueprintFactory()
        )
        if not bp:
            raise RuntimeError(f"Failed to create Blueprint: {bp_path}")
        log(f"Created {bp.get_path_name()}")

        handles = sds.k2_gather_subobject_data_for_blueprint(bp)
        root_h = handles[1]
        SDL.get_object(SDL.get_data(root_h)).set_editor_property("mobility", unreal.ComponentMobility.STATIC)

        def add_comp(cls, comp_name):
            h, why = sds.add_new_subobject(
                unreal.AddNewSubobjectParams(parent_handle=root_h, new_class=cls, blueprint_context=bp)
            )
            if str(why):
                raise RuntimeError(f"add_new_subobject({comp_name}) failed: {why}")
            sds.rename_subobject(h, unreal.Text(comp_name))
            return SDL.get_object(SDL.get_data(h))

        # 1. StaticMeshComponents
        for c in components:
            cname = str(c["name"])
            sm = unreal.load_asset(c["mesh"])
            if not sm:
                raise RuntimeError(f"Missing StaticMesh: {c['mesh']}")
            comp = add_comp(unreal.StaticMeshComponent, cname)
            comp.set_editor_property("static_mesh", sm)
            comp.set_editor_property("mobility", MOBILITY_MAP[str(c.get("mobility", "static")).lower()])
            comp.set_editor_property("relative_location", _vec(c.get("loc")))
            comp.set_editor_property("relative_rotation", _rot(c.get("rot")))
            comp.set_editor_property("relative_scale3d", _vec(c.get("scale"), (1.0, 1.0, 1.0)))
            for slot_key, mi_path in (c.get("material_overrides") or {}).items():
                mi = unreal.load_asset(mi_path)
                if not mi:
                    raise RuntimeError(f"Missing override material: {mi_path}")
                comp.set_material(int(slot_key), mi)

        # 2. LightComponent
        light_cls = unreal.SpotLightComponent if is_spot else unreal.PointLightComponent
        lcomp = add_comp(light_cls, light_name)
        lcomp.set_editor_property("mobility", MOBILITY_MAP[str(light_cfg.get("mobility", "stationary")).lower()])
        lcomp.set_editor_property("relative_location", _vec(light_cfg.get("loc")))
        lcomp.set_editor_property("relative_rotation", _rot(light_cfg.get("rot"), (-90.0, 0.0, 0.0) if is_spot else (0.0, 0.0, 0.0)))
        lcomp.set_editor_property("intensity_units", UNITS_MAP[str(light_cfg.get("units", "lumens")).lower()])
        lcomp.set_editor_property("cast_shadows", bool(light_cfg.get("cast_shadows", True)))

        api.compile_blueprint_with_results(bp)

        # 3. Canonical instance-editable variables
        REAL = '(PinCategory="real",PinSubCategory="float")'
        VARS = [
            ("LightOff", '(PinCategory="bool")', "false"),
            ("LightColor", '(PinCategory="struct",PinSubCategoryObject="/Script/CoreUObject.LinearColor")', str(color_default)),
            ("LightIntensity", REAL, str(float(defs.get("LightIntensity", 150.0)))),
            ("AttenuationRadius", REAL, str(float(defs.get("AttenuationRadius", 350.0)))),
            ("SourceRadius", REAL, str(float(defs.get("SourceRadius", 2.5)))),
        ]
        if is_spot:
            VARS.extend([
                ("InnerConeAngle", REAL, str(float(defs.get("InnerConeAngle", 15.0)))),
                ("OuterConeAngle", REAL, str(float(defs.get("OuterConeAngle", 50.0)))),
            ])
        VARS.append(("VolumetricFogAmount", REAL, str(float(defs.get("VolumetricFogAmount", 1.0)))))

        for vname, pin_txt, _ in VARS:
            p = unreal.EdGraphPinType()
            p.import_text(pin_txt)
            bel.add_member_variable(bp, vname, p)
            bel.set_blueprint_variable_instance_editable(bp, vname, True)
            bel.set_blueprint_variable_category(bp, vname, category)
        api.compile_blueprint_with_results(bp)

        defaults_res = {}
        for vname, _, val in VARS:
            r = api.set_class_default_value(bp, vname, val)
            defaults_res[vname] = val if r.success else f"ERR: {r.message}"
            if not r.success:
                raise RuntimeError(f"set_class_default_value({vname}={val}) failed: {r.message}")
        out["defaults"] = defaults_res
        api.compile_blueprint_with_results(bp)

        # 4. UserConstructionScript graph
        ucs = bel.find_graph(bp, "UserConstructionScript")
        entry_guid = json.loads(api.get_graph_nodes(ucs))[0]["guid"]
        fails = []

        def C(a, ap, b, bp_):
            r = api.connect_pins(ucs, a, ap, b, bp_)
            if not r.success:
                fails.append(f"{ap}->{bp_}: {r.message[:80]}")

        def D(g, pn, v):
            r = api.set_pin_default_value(ucs, g, pn, v)
            if not r.success:
                fails.append(f"default {pn}={v}: {r.message[:80]}")

        def call(path, x, y):
            r = api.create_function_call_node(ucs, path, x, y)
            if not r.success:
                raise RuntimeError(f"create_function_call_node({path}): {r.message}")
            return r.node_guid

        def vget(n, x, y):
            r = api.create_variable_get_node(ucs, bp, n, x, y)
            if not r.success:
                raise RuntimeError(f"create_variable_get_node({n}): {r.message}")
            return r.node_guid

        STEPS = [
            ("/Script/Engine.LightComponent:SetIntensity", "LightIntensity", "NewIntensity"),
            ("/Script/Engine.LightComponent:SetLightColor", "LightColor", "NewLightColor"),
            ("/Script/Engine.LocalLightComponent:SetAttenuationRadius", "AttenuationRadius", "NewRadius"),
            ("/Script/Engine.PointLightComponent:SetSourceRadius", "SourceRadius", "bNewValue"),
        ]
        if is_spot:
            STEPS.extend([
                ("/Script/Engine.SpotLightComponent:SetInnerConeAngle", "InnerConeAngle", "NewInnerConeAngle"),
                ("/Script/Engine.SpotLightComponent:SetOuterConeAngle", "OuterConeAngle", "NewOuterConeAngle"),
            ])
        STEPS.append(("/Script/Engine.LightComponent:SetVolumetricScatteringIntensity", "VolumetricFogAmount", "NewIntensity"))

        prev, x = entry_guid, 300
        for fn, var, pin in STEPS:
            g = call(fn, x, 0)
            C(prev, "then", g, "execute")
            C(vget(light_name, x - 180, 160), light_name, g, "self")
            C(vget(var, x - 180, 240), var, g, pin)
            if fn.endswith("SetLightColor"):
                D(g, "bSRGB", "true")
            prev, x = g, x + 320

        mid_guid = None
        if bulb_mode == "dmi":
            bcomp = str(bulb_cfg["component"])
            bslot = str(int(bulb_cfg.get("slot", 0)))
            cparam = str(bulb_cfg.get("color_param", "Emissive Color"))
            mid_guid = call("/Script/Engine.PrimitiveComponent:CreateDynamicMaterialInstance", x, 0)
            C(prev, "then", mid_guid, "execute")
            C(vget(bcomp, x - 220, 160), bcomp, mid_guid, "self")
            D(mid_guid, "ElementIndex", bslot)
            col = call("/Script/Engine.MaterialInstanceDynamic:SetVectorParameterValue", x + 360, 0)
            C(mid_guid, "then", col, "execute")
            C(mid_guid, "ReturnValue", col, "self")
            D(col, "ParameterName", cparam)
            C(vget("LightColor", x + 180, 200), "LightColor", col, "Value")
            prev, x = col, x + 720

        # Mandatory TRUE-only LightOff branch
        br = api.create_node_by_class(ucs, "K2Node_IfThenElse", x, 0).node_guid
        C(prev, "then", br, "execute")
        C(vget("LightOff", x - 180, 160), "LightOff", br, "Condition")

        vis = call("/Script/Engine.SceneComponent:SetVisibility", x + 300, 0)
        C(br, "then", vis, "execute")
        C(vget(light_name, x + 120, 160), light_name, vis, "self")
        D(vis, "bNewVisibility", "false")

        if bulb_mode == "dmi":
            oparam = str(bulb_cfg.get("off_param", "EmissiveSwitch"))
            oval = str(float(bulb_cfg.get("off_value", 0.0)))
            sw = call("/Script/Engine.MaterialInstanceDynamic:SetScalarParameterValue", x + 640, 0)
            C(vis, "then", sw, "execute")
            C(mid_guid, "ReturnValue", sw, "self")
            D(sw, "ParameterName", oparam)
            D(sw, "Value", oval)
        elif bulb_mode == "off_mic":
            bcomp = str(bulb_cfg["component"])
            bslot = str(int(bulb_cfg.get("slot", 0)))
            off_mi_path = str(bulb_cfg["off_mi"])
            off_mi = unreal.load_asset(off_mi_path)
            if not off_mi:
                raise RuntimeError(f"Missing off_mi asset: {off_mi_path}")
            sm_node = call("/Script/Engine.PrimitiveComponent:SetMaterial", x + 640, 0)
            C(vis, "then", sm_node, "execute")
            C(vget(bcomp, x + 440, 160), bcomp, sm_node, "self")
            D(sm_node, "ElementIndex", bslot)
            D(sm_node, "Material", off_mi.get_path_name())

        # Assert FALSE/else branch has ZERO connections
        conns = json.loads(api.get_graph_connections(ucs))
        else_conns = [c for c in conns if c.get("from_node") == br and c.get("from_pin") == "else"]
        if else_conns:
            raise RuntimeError(f"Branch else pin must remain empty, got: {else_conns}")
        out["branch_else_connections"] = 0

        out["fails"] = fails
        if fails:
            raise RuntimeError(f"Graph wiring had failures: {fails}")

        comp = json.loads(api.compile_blueprint_with_results(bp))
        val = json.loads(api.validate_blueprint(bp))
        saved = eal.save_asset(bp_path, False)

        out["bp_path"] = bp_path
        out["compile"] = {
            "status": comp.get("status"),
            "error_count": comp.get("error_count"),
            "warning_count": comp.get("warning_count"),
            "issues": comp.get("issues"),
        }
        out["validate"] = val
        out["saved"] = bool(saved)
        out["p4_state"] = str(unreal.SourceControl.query_file_state(bp_path))
        out["dirty_maps"] = [p.get_name() for p in unreal.EditorLoadingAndSavingUtils.get_dirty_map_packages()]
        out["dirty_content"] = [p.get_name() for p in unreal.EditorLoadingAndSavingUtils.get_dirty_content_packages()]
        out["ok"] = (
            comp.get("error_count") == 0
            and comp.get("warning_count") == 0
            and bool(saved)
        )
    except Exception as ex:
        out["error"] = f"{type(ex).__name__}: {ex}"

    if result_file:
        with open(result_file, "w", encoding="utf-8") as f:
            json.dump(out, f, indent=2, default=str)
    return out
