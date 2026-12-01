"""[runs INSIDE Unreal] READ-ONLY: in-memory parameter values of MIs (incl. unsaved edits) + static switches.
params: mis=[pkg], switches=[names]"""
import json

import unreal

MEL = unreal.MaterialEditingLibrary


def run(result_file=None, mis=None, switches=None, **_):
    out = {"ok": True, "mis": {}}
    for p in mis or []:
        mi = unreal.EditorAssetLibrary.load_asset(p)
        if not mi:
            out["mis"][p] = None
            continue
        d = {"parent": mi.get_editor_property("parent").get_path_name().split(".")[-1],
             "tex": {str(x.parameter_info.name): (x.parameter_value.get_path_name().split(".")[-1]
                                                 if x.parameter_value else None)
                     for x in mi.get_editor_property("texture_parameter_values")},
             "scal": {str(x.parameter_info.name): round(x.parameter_value, 5)
                      for x in mi.get_editor_property("scalar_parameter_values")},
             "vec": {str(x.parameter_info.name): [round(x.parameter_value.r, 5), round(x.parameter_value.g, 5),
                                                  round(x.parameter_value.b, 5), round(x.parameter_value.a, 5)]
                     for x in mi.get_editor_property("vector_parameter_values")},
             "switch": {}}
        for s in switches or []:
            try:
                d["switch"][s] = bool(MEL.get_material_instance_static_switch_parameter_value(mi, s))
            except Exception as ex:
                d["switch"][s] = "err %s" % ex
        out["mis"][p] = d
    json.dump(out, open(result_file, "w"), indent=1)
    return out
