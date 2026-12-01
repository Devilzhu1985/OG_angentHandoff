"""[runs INSIDE Unreal] Export a static mesh asset to FBX (mesh local space, no
textures). Writes only the FBX; saves no asset, checks nothing out.

params: mesh="/Game/.../SM_x", out_dir="D:/WorkFiles/OG/Exports"
To find the mesh behind a pasted actor (T3D "Begin Map ... StaticMesh=..."),
read the StaticMesh= line; OverrideMaterials there are per-actor, not in the FBX.
"""
import json
import os

import unreal


def run(result_file=None, mesh="", out_dir="", **_):
    out = {"ok": False, "lines": [], "assets": [], "unexpected_add": []}
    sm = unreal.EditorAssetLibrary.load_asset(mesh)
    if not sm:
        out["lines"].append("could not load %s (from Git Bash: set MSYS_NO_PATHCONV=1)" % mesh)
    else:
        os.makedirs(out_dir, exist_ok=True)
        fn = os.path.join(out_dir, sm.get_name() + ".fbx")
        opts = unreal.FbxExportOption()
        for k, v in (("collision", False), ("level_of_detail", False),
                     ("vertex_color", True), ("ascii", False)):
            try:
                opts.set_editor_property(k, v)
            except Exception:
                pass
        task = unreal.AssetExportTask()
        task.object = sm
        task.filename = fn
        task.automated = True
        task.prompt = False
        task.replace_identical = True
        task.options = opts
        task.exporter = unreal.StaticMeshExporterFBX()
        ok = bool(unreal.Exporter.run_asset_export_task(task))
        out["ok"] = ok and os.path.isfile(fn)
        out["file"] = fn
        out["bytes"] = os.path.getsize(fn) if os.path.isfile(fn) else 0
        b = sm.get_bounding_box()
        out["bounds_cm"] = [round(b.max.x - b.min.x, 1), round(b.max.y - b.min.y, 1),
                            round(b.max.z - b.min.z, 1)]
        out["slots"] = [str(s.get_editor_property("material_slot_name"))
                        for s in sm.get_editor_property("static_materials")]
        out["lines"].append("export %s -> %s : %s" % (mesh, fn, ok))
    if result_file:
        with open(result_file, "w", encoding="utf-8") as f:
            json.dump(out, f, indent=2, default=str)
    return out
