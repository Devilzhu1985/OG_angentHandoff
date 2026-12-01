"""[runs INSIDE Unreal] READ-ONLY: static switch / component-mask values of MIs (resolved through the parent chain
by MaterialEditingLibrary), plus size + compression of every texture they reference.
params: req_file -> {"mis": [pkg], "switches": [names], "out_path": "<json>"}"""
import json

import unreal

mel = unreal.MaterialEditingLibrary
eal = unreal.EditorAssetLibrary


def run(result_file=None, req_file="", **_):
    q = json.load(open(req_file, encoding="utf-8"))
    out = {"mis": {}, "textures": {}, "lines": []}
    texs = set()
    for p in q["mis"]:
        mi = eal.load_asset(p)
        d = {"switch": {}, "mask": {}}
        for n in q["switches"]:
            try:
                d["switch"][n] = bool(mel.get_material_instance_static_switch_parameter_value(mi, n))
            except Exception:
                pass
        # component masks: read from the static parameter set when exposed
        try:
            sp = mi.get_editor_property("static_parameters")
            for cm in sp.get_editor_property("static_component_mask_parameters") or []:
                info = cm.get_editor_property("parameter_info")
                d["mask"][str(info.get_editor_property("name"))] = [
                    bool(cm.get_editor_property(c)) for c in ("r", "g", "b", "a")] + \
                    [bool(cm.get_editor_property("override"))]
        except Exception as ex:
            d["mask_error"] = str(ex)[:160]
        for tp in mi.get_editor_property("texture_parameter_values") or []:
            v = tp.get_editor_property("parameter_value")
            if v:
                texs.add(v.get_path_name().split(".")[0])
        out["mis"][p] = d
    for t in sorted(texs):
        a = eal.load_asset(t)
        if not isinstance(a, unreal.Texture2D):
            continue
        d = {"w": a.blueprint_get_size_x(), "h": a.blueprint_get_size_y()}
        for k in ("compression_settings", "srgb", "virtual_texture_streaming"):
            try:
                d[k] = str(a.get_editor_property(k)).split(".")[-1].rstrip(">").split(":")[0]
            except Exception:
                pass
        out["textures"][t] = d
    json.dump(out, open(q["out_path"], "w", encoding="utf-8"), indent=1)
    res = {"ok": True, "lines": ["mis %d, textures %d" % (len(out["mis"]), len(out["textures"]))]}
    json.dump(res, open(result_file, "w"))
    return res
