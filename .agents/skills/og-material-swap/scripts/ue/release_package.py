"""[runs INSIDE Unreal] Release an asset package so its file can be replaced on disk (e.g. P4 rollback):
GC, then EditorLoadingAndSavingUtils.unload_packages. Refuses if the package is used in the current world or dirty.
After the file is replaced, run with action="load" to load it fresh and report the mesh stats.
params: package="/Game/...", action="unload"|"load" """
import json
import unreal


def run(result_file=None, package="", action="unload", **_):
    out = {"ok": False, "lines": []}
    log = out["lines"].append
    name = package.rsplit("/", 1)[-1]
    if action == "unload":
        w = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
        used = [a.get_actor_label() for a in unreal.GameplayStatics.get_all_actors_of_class(w, unreal.StaticMeshActor)
                if a.static_mesh_component.static_mesh and
                a.static_mesh_component.static_mesh.get_path_name().split(".")[0] == package]
        dirty = [p.get_name() for p in (unreal.EditorLoadingAndSavingUtils.get_dirty_content_packages() or [])]
        if used or package in dirty:
            log("REFUSED: used in world %s / dirty %s" % (used[:5], package in dirty))
        else:
            aes = unreal.get_editor_subsystem(unreal.AssetEditorSubsystem)
            obj = unreal.find_object(None, "%s.%s" % (package, name))
            if obj:
                aes.close_all_editors_for_asset(obj)
            unreal.SystemLibrary.collect_garbage()
            pkg = unreal.find_package(package) if hasattr(unreal, "find_package") else (obj.get_package() if obj else None)
            if pkg is None:
                log("package not loaded")
                out["ok"] = True
            else:
                r = unreal.EditorLoadingAndSavingUtils.unload_packages([pkg])
                log("unload_packages -> %s" % (r,))
                unreal.SystemLibrary.collect_garbage()
                out["still_loaded"] = bool(unreal.find_object(None, "%s.%s" % (package, name)))
                out["ok"] = not out["still_loaded"]
    else:
        sm = unreal.EditorAssetLibrary.load_asset(package)
        if sm:
            ns = sm.get_editor_property("nanite_settings")
            out["tris"] = sm.get_num_triangles(0)
            out["keep_percent"] = ns.get_editor_property("keep_percent_triangles")
            out["ok"] = True
    if result_file:
        json.dump(out, open(result_file, "w", encoding="utf-8"), default=str)
    return out
