"""[runs INSIDE Unreal] Sandbox-only: create POM test variants of a converted copy on M_Masked_Simple_POM.
Each variant: duplicate src MI -> dst (sandbox), clear, parent = master, write params, set static switches,
save. Returns disk paths for p4 revert -k.
params: variants=[{"src","dst","parent","scalars","vectors","textures","switches"}]"""
import json
import os
import unreal

_CDO = "/Script/UnrealEd.Default__EditorLoadingSavingSettings"
_AUTO = "bSCCAutoAddNewFiles"
ROOT = "/Game/Developers/hongczhu/"
mel = unreal.MaterialEditingLibrary
eal = unreal.EditorAssetLibrary


def _disk(path):
    content = unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_content_dir())
    return os.path.normpath(os.path.join(content, *path.split(".")[0][len("/Game/"):].split("/")) + ".uasset")


def run(result_file=None, variants=None, **_):
    out = {"ok": True, "lines": [], "assets": [], "unexpected_add": [], "errors": [], "readback": {}}
    cdo = unreal.find_object(None, _CDO)
    prev = bool(cdo.get_editor_property(_AUTO))
    cdo.set_editor_property(_AUTO, False)
    try:
        for v in variants or []:
            dst = v["dst"]
            if not dst.startswith(ROOT):
                out["errors"].append("refused " + dst)
                continue
            mi = eal.load_asset(dst) if eal.does_asset_exist(dst) else eal.duplicate_asset(v["src"], dst)
            mel.clear_all_material_instance_parameters(mi)
            mel.set_material_instance_parent(mi, eal.load_asset(v["parent"]))
            for k, x in v.get("scalars", {}).items():
                mel.set_material_instance_scalar_parameter_value(mi, k, float(x))
            for k, x in v.get("vectors", {}).items():
                mel.set_material_instance_vector_parameter_value(mi, k, unreal.LinearColor(*[float(y) for y in x]))
            for k, x in v.get("textures", {}).items():
                mel.set_material_instance_texture_parameter_value(mi, k, eal.load_asset(x))
            for k, x in v.get("switches", {}).items():
                mel.set_material_instance_static_switch_parameter_value(mi, k, bool(x))
            mel.update_material_instance(mi)
            eal.save_loaded_asset(mi, False)
            out["assets"].append(dst)
            out["unexpected_add"].append(_disk(dst))
            out["readback"][dst] = {
                "parent": mi.get_editor_property("parent").get_path_name(),
                "switches": {str(n): mel.get_material_instance_static_switch_parameter_value(mi, n)
                             for n in mel.get_static_switch_parameter_names(mi)},
                "vec": {str(p.parameter_info.name): [round(p.parameter_value.r, 4), round(p.parameter_value.g, 4),
                                                     round(p.parameter_value.b, 4), round(p.parameter_value.a, 4)]
                        for p in mi.get_editor_property("vector_parameter_values")},
                "tex": {str(p.parameter_info.name): p.parameter_value.get_path_name() if p.parameter_value else None
                        for p in mi.get_editor_property("texture_parameter_values")}}
    finally:
        cdo.set_editor_property(_AUTO, prev)
    out["ok"] = not out["errors"]
    if result_file:
        json.dump(out, open(result_file, "w", encoding="utf-8"), default=str)
    return out
