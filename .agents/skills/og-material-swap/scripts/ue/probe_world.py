"""[runs INSIDE Unreal] Read-only: current world, loaded levels, and whether the
Atrium level instance (and its children) are loaded with actors in memory."""
import json
import unreal

ATRIUM = "/Game/OG2/IMMOArts/Maps/Levellnstance/LI_LA_KWC_Atrium_01"


def run(result_file=None, **_):
    out = {"ok": True, "lines": []}
    w = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    out["world"] = w.get_path_name() if w else None
    lvls = {}
    for a in unreal.get_editor_subsystem(unreal.EditorActorSubsystem).get_all_level_actors():
        try:
            lv = a.get_level()
            key = lv.get_outermost().get_name() if lv else "?"
        except Exception:
            key = "?"
        lvls[key] = lvls.get(key, 0) + 1
    out["n_levels"] = len(lvls)
    out["atrium_like"] = {k: v for k, v in lvls.items() if "Atrium" in k or "KWC" in k}
    out["top"] = sorted(lvls.items(), key=lambda x: -x[1])[:15]
    li = []
    for a in unreal.get_editor_subsystem(unreal.EditorActorSubsystem).get_all_level_actors():
        if isinstance(a, unreal.LevelInstance):
            try:
                wa = a.get_editor_property("world_asset")
                p = str(wa.get_long_package_name()) if hasattr(wa, "get_long_package_name") else str(wa)
            except Exception as e:
                p = "err %s" % e
            if "Atrium" in p:
                li.append({"label": a.get_actor_label(), "path": a.get_path_name(), "world": p,
                           "loc": str(a.get_actor_location())})
    out["atrium_instances"] = li
    out["wf_props"] = [x for x in dir(unreal.WorldFactory) if not x.startswith("_") and ("world" in x.lower() or "partition" in x.lower() or "type" in x.lower())]
    if result_file:
        with open(result_file, "w", encoding="utf-8") as f:
            json.dump(out, f, default=str)
    return out
