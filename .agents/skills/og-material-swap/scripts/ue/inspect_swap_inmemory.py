"""[runs INSIDE Unreal] Inspection helper: swap the slot material on placed StaticMeshComponents in the CURRENT
world (including loaded level instances), IN MEMORY ONLY. Saves nothing; marks nothing for P4.
Selects components whose mesh == `mesh` and whose current slot material == `from_mi` (or any if from_mi="").
params: mesh, from_mi, to_mi, slot=0, dry_run=True, select=True
Restore: run again with from_mi/to_mi swapped."""
import json
import unreal


def run(result_file=None, mesh="", from_mi="", to_mi="", slot=0, dry_run=True, select=True, **_):
    w = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    out = {"ok": True, "lines": [], "world": w.get_path_name(), "hits": []}
    mesh_p = mesh.split(".")[0]
    to = unreal.EditorAssetLibrary.load_asset(to_mi) if to_mi else None
    if to_mi and not to:
        out["ok"] = False
        out["lines"].append("cannot load %s" % to_mi)
    actors = []
    for a in unreal.GameplayStatics.get_all_actors_of_class(w, unreal.StaticMeshActor):
        c = a.static_mesh_component
        sm = c.static_mesh
        if not sm or sm.get_path_name().split(".")[0] != mesh_p:
            continue
        cur = c.get_material(int(slot))
        curp = cur.get_path_name().split(".")[0] if cur else None
        if from_mi and curp != from_mi.split(".")[0]:
            continue
        loc = a.get_actor_location()
        out["hits"].append({"actor": a.get_actor_label(), "level": a.get_outer().get_path_name(),
                            "loc": [round(loc.x), round(loc.y), round(loc.z)], "was": curp})
        if not dry_run and to:
            c.set_material(int(slot), to)
            actors.append(a)
    if select and actors:
        try:
            unreal.get_editor_subsystem(unreal.EditorActorSubsystem).set_selected_level_actors(actors)
        except Exception as e:
            out["lines"].append("select: %s" % e)
    out["lines"].append("%s %d components" % ("would swap" if dry_run else "swapped", len(out["hits"])))
    if result_file:
        json.dump(out, open(result_file, "w", encoding="utf-8"), default=str)
    return out
