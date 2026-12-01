"""[runs INSIDE Unreal] Read-only: external-actor package + dirty flag of actors with given mesh in the current world,
plus all dirty map/content packages."""
import json
import unreal


def run(result_file=None, mesh="", **_):
    w = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    out = {"ok": True, "lines": [], "actors": []}
    for a in unreal.GameplayStatics.get_all_actors_of_class(w, unreal.StaticMeshActor):
        sm = a.static_mesh_component.static_mesh
        if sm and sm.get_path_name().split(".")[0] == mesh.split(".")[0]:
            p = a.get_package()
            out["actors"].append({"actor": a.get_actor_label(), "pkg": p.get_name()})
    out["dirty_maps"] = [p.get_name() for p in (unreal.EditorLoadingAndSavingUtils.get_dirty_map_packages() or [])]
    out["dirty_content"] = [p.get_name() for p in (unreal.EditorLoadingAndSavingUtils.get_dirty_content_packages() or [])]
    if result_file:
        json.dump(out, open(result_file, "w", encoding="utf-8"), default=str)
    return out
