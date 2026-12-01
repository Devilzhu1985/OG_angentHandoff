"""[runs INSIDE Unreal] Create (or update) a MaterialInstanceConstant under /Game/Developers/
with a given parent and vector/scalar overrides; save with auto p4-add off.
Refuses anything outside /Game/Developers/. Never reparents an existing MI that is in use:
an existing asset only gets its parameter values updated."""
import json

import unreal

CDO = "/Script/UnrealEd.Default__EditorLoadingSavingSettings"
MEL = unreal.MaterialEditingLibrary


def run(result_file=None, path="", parent="", vectors=None, scalars=None, **_):
    R = {"ok": False, "lines": [], "assets": [], "unexpected_add": []}
    try:
        if not path.startswith("/Game/Developers/"):
            raise RuntimeError("refusing: path must be under /Game/Developers/")
        folder, name = path.rsplit("/", 1)
        eal = unreal.EditorAssetLibrary
        mi = eal.load_asset(path) if eal.does_asset_exist(path) else None
        if mi is None:
            par = eal.load_asset(parent)
            if par is None:
                raise RuntimeError("parent not found: %s" % parent)
            mi = unreal.AssetToolsHelpers.get_asset_tools().create_asset(
                name, folder, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
            MEL.set_material_instance_parent(mi, par)
            R["lines"].append("created %s (parent %s)" % (path, par.get_path_name()))
        else:
            R["lines"].append("exists: %s - updating params only" % path)
        for k, v in (vectors or {}).items():
            MEL.set_material_instance_vector_parameter_value(mi, k, unreal.LinearColor(*v))
            R["lines"].append("vector %s = %s" % (k, v))
        for k, v in (scalars or {}).items():
            MEL.set_material_instance_scalar_parameter_value(mi, k, float(v))
            R["lines"].append("scalar %s = %s" % (k, v))
        MEL.update_material_instance(mi)
        cdo = unreal.find_object(None, CDO)
        prev = bool(cdo.get_editor_property("bSCCAutoAddNewFiles"))
        cdo.set_editor_property("bSCCAutoAddNewFiles", False)
        try:
            R["lines"].append("saved: %s" % eal.save_loaded_asset(mi, only_if_is_dirty=False))
        finally:
            cdo.set_editor_property("bSCCAutoAddNewFiles", prev)
        R["assets"].append(path)
        R["ok"] = True
    except Exception as e:
        R["lines"].append("ERROR %s" % e)
    if result_file:
        with open(result_file, "w", encoding="utf-8") as f:
            json.dump(R, f, indent=1, default=str)
    return R
