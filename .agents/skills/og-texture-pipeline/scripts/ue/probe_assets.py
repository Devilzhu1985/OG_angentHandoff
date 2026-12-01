"""[runs INSIDE Unreal] Read-only: load textures / MIs - listed explicitly or
everything under a folder - report settings or params, export textures' source
pixels as PNG. Saves nothing.

params: assets=["/Game/..."] and/or folder="/Game/..." (rescanned first, so
        files just copied there by `p4 print` are picked up),
        out_dir="<png folder>", tag_from_folder=True -> PNG named
        <parent folder>__<asset>.png (keeps old revisions apart)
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


def run(result_file=None, assets=None, folder="", out_dir="", tag_from_folder=True, **_):
    out_dir = out_dir or os.path.join(tempfile.gettempdir(), "og_probe")
    os.makedirs(out_dir, exist_ok=True)
    out = {"ok": True, "lines": [], "assets": [], "unexpected_add": [], "items": []}
    eal = unreal.EditorAssetLibrary
    names = list(assets or [])
    if folder:
        unreal.AssetRegistryHelpers.get_asset_registry().scan_paths_synchronous([folder], True)
        names += sorted(eal.list_assets(folder, True, False))
    for name in names:
        a = eal.load_asset(name)
        d = {"asset": name, "loaded": bool(a)}
        if isinstance(a, unreal.MaterialInstanceConstant):
            par = a.get_editor_property("parent")
            d["kind"] = "MI"
            d["parent"] = par.get_path_name() if par else None
            d["scalars"] = {str(p.parameter_info.name): p.parameter_value
                            for p in a.get_editor_property("scalar_parameter_values")}
            d["vectors"] = {str(p.parameter_info.name): str(p.parameter_value)
                            for p in a.get_editor_property("vector_parameter_values")}
            d["textures"] = {str(p.parameter_info.name):
                             (p.parameter_value.get_path_name() if p.parameter_value else None)
                             for p in a.get_editor_property("texture_parameter_values")}
        elif isinstance(a, unreal.Texture2D):
            d["kind"] = "Texture2D"
            for k in ("compression_settings", "lod_group", "srgb",
                      "virtual_texture_streaming", "lod_bias"):
                try:
                    d[k] = str(a.get_editor_property(k))
                except Exception:
                    pass
            try:
                aid = a.get_editor_property("asset_import_data")
                d["source"] = aid.get_first_filename() if aid else ""
            except Exception:
                pass
            d["size"] = [a.blueprint_get_size_x(), a.blueprint_get_size_y()]
            stem = a.get_name()
            if tag_from_folder:
                stem = name.split(".")[0].split("/")[-2] + "__" + stem
            png = os.path.join(out_dir, stem + ".png")
            d["exported"] = png if _export_png(a, png) else "export failed"
        elif a:
            d["kind"] = a.get_class().get_name()
        out["items"].append(d)
    if result_file:
        with open(result_file, "w", encoding="utf-8") as f:
            json.dump(out, f, indent=2, default=str)
    return out
