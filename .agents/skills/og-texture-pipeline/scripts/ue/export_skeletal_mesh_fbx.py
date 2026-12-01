"""[runs INSIDE Unreal] Export one SkeletalMesh asset to binary FBX on disk.
Exports the skeletal mesh/skeleton and material slots (no texture files, no animation sequence).
Writes only the FBX; saves no asset, checks nothing out.

params: mesh="/Game/.../SKM_x" or full object path,
        out_dir="D:/WorkFiles/OG/Exports"."""
import json
import os

import unreal


def run(result_file=None, mesh="", out_dir="D:/WorkFiles/OG/Exports", ascii_output=False, **_):
    out = {"ok": False, "lines": [], "assets": [], "unexpected_add": []}
    asset = unreal.EditorAssetLibrary.load_asset(mesh)
    if not asset:
        out["lines"].append("could not load %s (from Git Bash: set MSYS_NO_PATHCONV=1)" % mesh)
    elif not isinstance(asset, unreal.SkeletalMesh):
        out["lines"].append("asset is %s, not SkeletalMesh: %s" % (asset.get_class().get_name(), mesh))
    else:
        exporter_cls = getattr(unreal, "SkeletalMeshExporterFBX", None)
        if exporter_cls is None:
            out["lines"].append("this editor Python API does not expose SkeletalMeshExporterFBX")
        else:
            os.makedirs(out_dir, exist_ok=True)
            fn = os.path.join(out_dir, asset.get_name() + ".fbx")
            opts = unreal.FbxExportOption()
            for key, value in (("collision", False), ("level_of_detail", False),
                               ("vertex_color", True), ("ascii", bool(ascii_output)), 
                               ("export_morph_targets", True)):
                try:
                    opts.set_editor_property(key, value)
                except Exception:
                    pass
            task = unreal.AssetExportTask()
            task.object = asset
            task.filename = fn
            task.automated = True
            task.prompt = False
            task.replace_identical = True
            task.options = opts
            task.exporter = exporter_cls()
            ok = bool(unreal.Exporter.run_asset_export_task(task))
            out["ok"] = ok and os.path.isfile(fn) and os.path.getsize(fn) > 0
            out["file"] = fn
            out["bytes"] = os.path.getsize(fn) if os.path.isfile(fn) else 0
            try:
                skeleton = asset.get_editor_property("skeleton")
                out["skeleton"] = skeleton.get_path_name() if skeleton else None
            except Exception:
                out["skeleton"] = None
            try:
                out["material_slots"] = [str(m.get_editor_property("material_slot_name"))
                                         for m in asset.get_editor_property("materials")]
            except Exception:
                out["material_slots"] = []
            out["lines"].append("export %s -> %s : %s" % (mesh, fn, ok))
    if result_file:
        with open(result_file, "w", encoding="utf-8") as f:
            json.dump(out, f, indent=2, default=str)
    return out
