"""[runs INSIDE Unreal] Read-only: named reroute usage -> declaration map for a material
and the material functions it calls (recursively)."""
import json
import unreal

mel = unreal.MaterialEditingLibrary


def _scan(exprs, key, out, seen_fn):
    for e in exprs or []:
        c = e.get_class().get_name()
        if c == "MaterialExpressionNamedRerouteUsage":
            r = {}
            for k in ("declaration_guid", "declaration"):
                try:
                    v = e.get_editor_property(k)
                    r[k] = v.get_name() if hasattr(v, "get_name") else str(v)
                except Exception as ex:
                    r[k + "_err"] = str(ex)[-60:]
            out.setdefault(key, {})[e.get_name()] = r
        elif c == "MaterialExpressionNamedRerouteDeclaration":
            r = {}
            for k in ("name", "variable_guid"):
                try:
                    r[k] = str(e.get_editor_property(k))
                except Exception as ex:
                    r[k + "_err"] = str(ex)[-60:]
            out.setdefault(key + "#decl", {})[e.get_name()] = r
        elif c == "MaterialExpressionMaterialFunctionCall":
            f = e.get_editor_property("material_function")
            if f and f.get_path_name() not in seen_fn:
                seen_fn.add(f.get_path_name())
                _scan(mel.get_material_function_expressions(f), f.get_path_name(), out, seen_fn)


def run(result_file=None, material="", **_):
    m = unreal.EditorAssetLibrary.load_asset(material)
    out = {"ok": True, "lines": [], "map": {}}
    _scan(mel.get_material_expressions(m), m.get_path_name(), out["map"], set())
    if result_file:
        json.dump(out, open(result_file, "w", encoding="utf-8"), default=str)
    return out
