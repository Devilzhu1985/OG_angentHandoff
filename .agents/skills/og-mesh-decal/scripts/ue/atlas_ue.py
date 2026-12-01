"""[runs INSIDE Unreal] Mesh-decal atlas: import page PNGs, create ONE shared MI on M_Masked_Simple_POM, and/or
assign it to slot 0 of every card mesh. Writes only under sandbox_root or /Game/OG2/IMMOArts/Environments/, P4 auto-add off.
params: mode="import" | "assign", pages_dir, dest (default <sandbox_root>MeshDecal_Pilot/Atlas), sandbox_root,
        parent, meshes=[...] (assign), page=0"""
import json
import os

import unreal

CDO = "/Script/UnrealEd.Default__EditorLoadingSavingSettings"
EAL = unreal.EditorAssetLibrary
MEL = unreal.MaterialEditingLibrary
SURF = "Surface map(R: Spec & Metalness ;G: Roughness ; B: AO)"
PROD_ROOTS = ("/Game/OG2/IMMOArts/Environments/",)   # allowed production write roots (+ the caller's sandbox_root)


def _import(png, dest, name, kind):
    t = unreal.AssetImportTask()
    t.filename = png
    t.destination_path = dest
    t.destination_name = name
    t.automated = True
    t.replace_existing = True
    t.save = False
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([t])
    tex = EAL.load_asset(dest + "/" + name)
    tex.set_editor_property("virtual_texture_streaming", False)      # master samplers are not VT
    if kind == "D":
        tex.set_editor_property("srgb", True)
        tex.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_BC7)
        tex.set_editor_property("lod_group", unreal.TextureGroup.TEXTUREGROUP_WORLD)
    elif kind == "H":
        tex.set_editor_property("srgb", False)
        tex.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_GRAYSCALE)
        tex.set_editor_property("lod_group", unreal.TextureGroup.TEXTUREGROUP_WORLD)
    elif kind == "N":
        tex.set_editor_property("srgb", False)
        tex.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_NORMALMAP)
        tex.set_editor_property("lod_group", unreal.TextureGroup.TEXTUREGROUP_WORLD_NORMAL_MAP)
        tex.set_editor_property("flip_green_channel", False)
    else:
        tex.set_editor_property("srgb", False)
        tex.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_MASKS)
        tex.set_editor_property("lod_group", unreal.TextureGroup.TEXTUREGROUP_WORLD_SPECULAR)
    EAL.save_loaded_asset(tex, False)
    return tex


def run(result_file=None, mode="import", pages_dir="", dest="",
        parent="", meshes=None, page=0, pom_intensity=0.003, pom_steps=16.0, pom_ref=0.5,
        tex_dest="", tex_name="T_MD_Atlas_P%02d_%s", mi_path="", sandbox_root="", **_):
    sandbox_root = (sandbox_root or "/Game/Developers/hongczhu/").rstrip("/") + "/"
    if not sandbox_root.startswith("/Game/Developers/"):
        raise ValueError("sandbox_root must be under /Game/Developers/")
    SANDBOX = (sandbox_root,) + PROD_ROOTS
    dest = dest or sandbox_root + "MeshDecal_Pilot/Atlas"
    R = {"ok": False, "lines": [], "assets": [], "errors": []}
    log = R["lines"].append
    if not dest.startswith(SANDBOX):
        R["errors"].append("refused: dest not in sandbox")
        json.dump(R, open(result_file, "w"))
        return R
    mi_path = mi_path or "%s/MI_MD_Atlas_P%02d" % (dest, page)
    tex_dest = tex_dest or dest
    if not (mi_path.startswith(SANDBOX) and tex_dest.startswith(SANDBOX)):
        R["errors"].append("refused: target not in an allowed root")
        json.dump(R, open(result_file, "w"))
        return R
    cdo = unreal.find_object(None, CDO)
    prev = bool(cdo.get_editor_property("bSCCAutoAddNewFiles"))
    cdo.set_editor_property("bSCCAutoAddNewFiles", False)
    try:
        if mode == "import":
            tx = {}
            for kind in ("D", "N", "SRO", "H"):
                src = "T_MD_Atlas_P%02d_%s" % (page, kind)
                name = tex_name % (page, kind) if tex_name.count("%") == 2 else tex_name % kind
                tx[kind] = _import(os.path.join(pages_dir, src + ".png"), tex_dest, name, kind)
                R["assets"].append(tex_dest + "/" + name)
                log("%s %dx%d" % (name, tx[kind].blueprint_get_size_x(), tx[kind].blueprint_get_size_y()))
            mi = EAL.load_asset(mi_path) if EAL.does_asset_exist(mi_path) else None
            if mi is None:
                mi = unreal.AssetToolsHelpers.get_asset_tools().create_asset(
                    mi_path.rsplit("/", 1)[1], mi_path.rsplit("/", 1)[0], unreal.MaterialInstanceConstant,
                    unreal.MaterialInstanceConstantFactoryNew())
                MEL.set_material_instance_parent(mi, EAL.load_asset(parent))
            MEL.set_material_instance_texture_parameter_value(mi, "BaseColor Map", tx["D"])
            MEL.set_material_instance_texture_parameter_value(mi, "Normal Map", tx["N"])
            MEL.set_material_instance_texture_parameter_value(mi, SURF, tx["SRO"])
            MEL.set_material_instance_texture_parameter_value(mi, "Opacity Map", tx["D"])
            MEL.set_material_instance_vector_parameter_value(mi, "OpacityMapChannel", unreal.LinearColor(0, 0, 0, 1))
            MEL.set_material_instance_scalar_parameter_value(mi, "MetalnessThreshold", 0.2)
            # POM from the atlas height page (0.5 = surface); intensity in atlas UV units = depth_cm * px_per_cm / 4096
            MEL.set_material_instance_texture_parameter_value(mi, "POM Height Map", tx["H"])
            MEL.set_material_instance_vector_parameter_value(mi, "POM Height Channel", unreal.LinearColor(1, 0, 0, 0))
            MEL.set_material_instance_vector_parameter_value(
                mi, "POM Control", unreal.LinearColor(float(pom_intensity), float(pom_steps), float(pom_ref), 0))
            MEL.set_material_instance_static_switch_parameter_value(mi, "UsePOM UV", True)
            MEL.update_material_instance(mi)
            EAL.save_loaded_asset(mi, False)
            R["assets"].append(mi_path)
            log("MI %s" % mi_path)
        else:
            mi = EAL.load_asset(mi_path)
            n = 0
            for m in meshes or []:
                if not m.startswith(SANDBOX):
                    R["errors"].append("refused %s" % m)
                    continue
                sm = EAL.load_asset(m)
                mats = sm.static_materials
                s0 = mats[0]
                s0.material_interface = mi
                mats[0] = s0
                sm.set_editor_property("static_materials", mats)
                EAL.save_loaded_asset(sm, False)
                n += 1
            log("assigned %s to %d meshes" % (mi_path, n))
        R["ok"] = not R["errors"]
    except Exception as ex:
        R["errors"].append(str(ex))
    finally:
        cdo.set_editor_property("bSCCAutoAddNewFiles", prev)
    json.dump(R, open(result_file, "w", encoding="utf-8"), indent=1, default=str)
    return R
