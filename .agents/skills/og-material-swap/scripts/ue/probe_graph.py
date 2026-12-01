"""[runs INSIDE Unreal] Read-only: dump a material's graph (and every material
function it calls, recursively) as nodes + input links."""
import json
import unreal

mel = unreal.MaterialEditingLibrary
KEYS = ("parameter_name", "desc", "default_value", "r", "const_a", "const_b", "group",
        "texture", "collection", "material_function", "input_name", "function_name", "code",
        "output_type", "description", "constant", "a", "b", "operation", "sampler_type",
        "parameter_index", "input_type", "preview_value", "use_preview_value_as_default",
        "default_value_bool")


def _v(v):
    if hasattr(v, "get_path_name"):
        return v.get_path_name()
    if isinstance(v, unreal.LinearColor):
        return [round(v.r, 4), round(v.g, 4), round(v.b, 4), round(v.a, 4)]
    return v if isinstance(v, (int, float, str, bool)) or v is None else str(v)


def node(e, inputs_fn):
    d = {"id": e.get_name(), "cls": e.get_class().get_name().replace("MaterialExpression", "")}
    for k in KEYS:
        try:
            v = _v(e.get_editor_property(k))
            if v not in (None, "", "None"):
                d[k] = v
        except Exception:
            pass
    try:
        ins = inputs_fn(e)
        names = mel.get_material_expression_input_names(e)
        d["in"] = {}
        for i, src in enumerate(ins or []):
            if src:
                n = names[i] if i < len(names) else str(i)
                d["in"][str(n)] = src.get_name()
    except Exception as ex:
        d["in_err"] = str(ex)
    return d


def dump_fn(fn, out):
    k = fn.get_path_name()
    if k in out:
        return
    out[k] = []
    for e in mel.get_material_function_expressions(fn) or []:
        out[k].append(node(e, lambda x: mel.get_inputs_for_material_function_expression(fn, x)))
        if e.get_class().get_name() == "MaterialExpressionMaterialFunctionCall":
            sub = e.get_editor_property("material_function")
            if sub:
                dump_fn(sub, out)


def run(result_file=None, material="", **_):
    m = unreal.EditorAssetLibrary.load_asset(material)
    out = {"ok": True, "lines": [], "graphs": {}, "outputs": {}}
    rows = []
    for e in mel.get_material_expressions(m) or []:
        rows.append(node(e, lambda x: mel.get_inputs_for_material_expression(m, x)))
        if e.get_class().get_name() == "MaterialExpressionMaterialFunctionCall":
            sub = e.get_editor_property("material_function")
            if sub:
                dump_fn(sub, out["graphs"])
    out["graphs"][material] = rows
    for p in ("MP_EMISSIVE_COLOR", "MP_BASE_COLOR", "MP_MATERIAL_ATTRIBUTES"):
        try:
            n = mel.get_material_property_input_node(m, getattr(unreal.MaterialProperty, p))
            out["outputs"][p] = (n.get_name() if n else None,
                                 mel.get_material_property_input_node_output_name(
                                     m, getattr(unreal.MaterialProperty, p)) if n else None)
        except Exception as ex:
            out["outputs"][p] = str(ex)
    for nm in ("EmissiveCategory", "EmissiveIntensity", "EmissiveSwitch"):
        try:
            ok, src = mel.get_scalar_parameter_source(m, nm)
            out["src_" + nm] = src.get_path_name() if src else None
        except Exception as ex:
            out["src_" + nm] = str(ex)
    if result_file:
        with open(result_file, "w", encoding="utf-8") as f:
            json.dump(out, f, default=str, indent=1)
    return {"ok": True, "lines": ["%d graphs" % len(out["graphs"])], "outputs": out["outputs"]}
