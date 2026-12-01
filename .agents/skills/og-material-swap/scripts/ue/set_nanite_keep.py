"""[runs INSIDE Unreal] Set Nanite Keep Triangle Percent on an EXISTING mesh that is already checked out by me
(refuses otherwise), rebuild, save, report stats. params: mesh, percent, dry_run=True"""
import json
import os
import unreal


def _disk(path):
    content = unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_content_dir())
    return os.path.normpath(os.path.join(content, *path.split(".")[0][len("/Game/"):].split("/")) + ".uasset")


def run(result_file=None, mesh="", percent=15, dry_run=True, **_):
    out = {"ok": False, "lines": []}
    st = unreal.SourceControl.query_file_state(_disk(mesh))
    mine = bool(st.get_editor_property("is_checked_out"))
    sm = unreal.EditorAssetLibrary.load_asset(mesh)
    out["before"] = {"keep": sm.get_editor_property("nanite_settings").get_editor_property("keep_percent_triangles"),
                     "nanite_tris": sm.get_num_nanite_triangles(), "fallback_tris": sm.get_num_triangles(0)}
    if not mine:
        out["lines"].append("REFUSED: not checked out by me")
    elif dry_run:
        out["ok"] = True
        out["lines"].append("dry run")
    else:
        ns = sm.get_editor_property("nanite_settings")
        ns.set_editor_property("keep_percent_triangles", float(percent) / 100.0)
        unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem).set_nanite_settings(sm, ns, True)
        out["saved"] = bool(unreal.EditorAssetLibrary.save_loaded_asset(sm, False))
        out["after"] = {"keep": sm.get_editor_property("nanite_settings").get_editor_property("keep_percent_triangles"),
                        "nanite_tris": sm.get_num_nanite_triangles(), "fallback_tris": sm.get_num_triangles(0)}
        out["ok"] = out["saved"]
    if result_file:
        json.dump(out, open(result_file, "w", encoding="utf-8"), default=str)
    return out
