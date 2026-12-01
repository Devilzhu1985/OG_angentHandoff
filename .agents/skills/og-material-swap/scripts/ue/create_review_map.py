"""[runs INSIDE Unreal] Create an EMPTY level asset in the dev sandbox WITHOUT
opening it (the open World Partition map stays current). P4 auto-add is turned
off for the save and restored after; reports the file's P4 state.

params: folder="/Game/Developers/hongczhu/...", name="L_..."
"""
import json
import os
import unreal

_CDO = "/Script/UnrealEd.Default__EditorLoadingSavingSettings"
_AUTO = "bSCCAutoAddNewFiles"


def run(result_file=None, folder="", name="", sandbox_root="", **_):
    sandbox_root = (sandbox_root or "/Game/Developers/hongczhu/").rstrip("/") + "/"
    if not sandbox_root.startswith("/Game/Developers/"):
        raise ValueError("sandbox_root must be under /Game/Developers/")
    out = {"ok": False, "lines": [], "assets": [], "unexpected_add": []}
    log = out["lines"].append
    if not folder.startswith(sandbox_root):
        log("refused: folder must be under %s" % sandbox_root)
    else:
        path = folder.rstrip("/") + "/" + name
        ues = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)
        before = ues.get_editor_world().get_path_name()
        if unreal.EditorAssetLibrary.does_asset_exist(path):
            log("exists already: %s (left as is)" % path)
            out["ok"] = True
        else:
            cdo = unreal.find_object(None, _CDO)
            prev = bool(cdo.get_editor_property(_AUTO))
            cdo.set_editor_property(_AUTO, False)
            try:
                fac = unreal.WorldFactory()
                for k in ("create_world_partition", "b_create_world_partition"):
                    try:
                        fac.set_editor_property(k, False)
                        log("factory %s=False" % k)
                    except Exception:
                        pass
                w = unreal.AssetToolsHelpers.get_asset_tools().create_asset(name, folder, unreal.World, fac)
                log("created: %s" % (w.get_path_name() if w else None))
                if w:
                    log("saved: %s" % unreal.EditorAssetLibrary.save_loaded_asset(w, False))
                    out["assets"].append(path)
            finally:
                cdo.set_editor_property(_AUTO, prev)
            out["ok"] = unreal.EditorAssetLibrary.does_asset_exist(path)
        after = ues.get_editor_world().get_path_name()
        out["world_before"], out["world_after"] = before, after
        content = unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_content_dir())
        disk = os.path.join(content, *path[len("/Game/"):].split("/")) + ".umap"
        out["disk"] = os.path.normpath(disk)
        try:
            st = unreal.SourceControl.query_file_state(disk)
            out["p4_added"] = bool(st.get_editor_property("is_added"))
            out["p4_source_controlled"] = bool(st.get_editor_property("is_source_controlled"))
            if out["p4_added"]:
                out["unexpected_add"].append(out["disk"])
        except Exception as e:
            log("p4 state err %s" % e)
    if result_file:
        with open(result_file, "w", encoding="utf-8") as f:
            json.dump(out, f, default=str)
    return out
