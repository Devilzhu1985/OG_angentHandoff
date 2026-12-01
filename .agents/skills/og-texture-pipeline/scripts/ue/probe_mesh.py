"""[runs INSIDE Unreal] Read-only: a static mesh's slots -> MIs -> params ->
textures (settings, source file, disk path), and each texture's source pixels
exported as PNG into `out_dir` for measuring outside. Saves nothing.

params: mesh="/Game/.../SM_x", out_dir="<folder for PNGs>" (default %TEMP%/og_probe)
"""
import json
import os
import tempfile

import unreal


def _export_png(t, out):
    task = unreal.AssetExportTask()
    task.object = t
    task.filename = out
    task.automated = True
    task.prompt = False
    task.replace_identical = True
    task.exporter = unreal.TextureExporterPNG()
    return bool(unreal.Exporter.run_asset_export_task(task))


def _tex_info(t, out_dir):
    d = {"path": t.get_path_name()}
    for k in ("compression_settings", "lod_group", "srgb", "flip_green_channel",
              "virtual_texture_streaming", "lod_bias"):
        try:
            d[k] = str(t.get_editor_property(k))
        except Exception:
            d[k] = "?"
    try:
        d["size"] = [t.blueprint_get_size_x(), t.blueprint_get_size_y()]
    except Exception:
        pass
    try:
        aid = t.get_editor_property("asset_import_data")
        d["source"] = aid.get_first_filename() if aid else ""
    except Exception:
        d["source"] = "?"
    out = os.path.join(out_dir, t.get_name() + ".png")
    d["exported"] = out if _export_png(t, out) else "export failed"
    return d


def _mi_info(mat, out_dir):
    e = {"material": mat.get_path_name() if mat else None}
    if isinstance(mat, unreal.MaterialInstanceConstant):
        par = mat.get_editor_property("parent")
        e["parent"] = par.get_path_name() if par else None
        e["scalars"] = {str(p.parameter_info.name): p.parameter_value
                        for p in mat.get_editor_property("scalar_parameter_values")}
        e["vectors"] = {str(p.parameter_info.name): str(p.parameter_value)
                        for p in mat.get_editor_property("vector_parameter_values")}
        e["textures"] = {}
        for p in mat.get_editor_property("texture_parameter_values"):
            t = p.parameter_value
            e["textures"][str(p.parameter_info.name)] = _tex_info(t, out_dir) if t else None
    return e


def run(result_file=None, mesh="", out_dir="", **_):
    out_dir = out_dir or os.path.join(tempfile.gettempdir(), "og_probe")
    os.makedirs(out_dir, exist_ok=True)
    out = {"ok": True, "lines": [], "assets": [], "unexpected_add": [], "slots": []}
    sm = unreal.EditorAssetLibrary.load_asset(mesh)
    out["mesh_loaded"] = bool(sm)
    if not sm:
        out["ok"] = False
        out["lines"].append("could not load %s (from Git Bash: set MSYS_NO_PATHCONV=1)" % mesh)
    else:
        for i, s in enumerate(sm.get_editor_property("static_materials")):
            e = {"index": i, "slot": str(s.get_editor_property("material_slot_name"))}
            e.update(_mi_info(s.get_editor_property("material_interface"), out_dir))
            out["slots"].append(e)
        try:
            aid = sm.get_editor_property("asset_import_data")
            out["mesh_source"] = aid.get_first_filename() if aid else ""
        except Exception:
            pass
        try:
            out["nanite"] = bool(sm.get_editor_property("nanite_settings").enabled)
        except Exception:
            pass
    if result_file:
        with open(result_file, "w", encoding="utf-8") as f:
            json.dump(out, f, indent=2, default=str)
    return out
