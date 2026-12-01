"""[runs INSIDE Unreal] Gym: repoint CARD_<short> static mesh actors to production meshes, delete the actors of dropped
cards (ORIG_/CARD_/LBL_), save the level (auto-add off). SAFETY: refuses unless the current world is `map_path`
under sandbox_root (/Game/Developers/<user>/). params: map_path, remap={short: mesh_path}, drop=[short]"""
import json

import unreal

TAG = "MDGYM"
CDO = "/Script/UnrealEd.Default__EditorLoadingSavingSettings"


def run(result_file=None, map_path="", remap=None, drop=None, sandbox_root="", **_):
    sandbox_root = (sandbox_root or "/Game/Developers/hongczhu/").rstrip("/") + "/"
    if not sandbox_root.startswith("/Game/Developers/"):
        raise ValueError("sandbox_root must be under /Game/Developers/")
    out = {"ok": False, "lines": [], "repointed": 0, "deleted": [], "missing": []}
    world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    cur = world.get_outermost().get_name()
    if cur != map_path or not cur.startswith(sandbox_root):
        out["lines"].append("REFUSED: current world %s" % cur)
        json.dump(out, open(result_file, "w"))
        return out
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    acts = {a.get_actor_label(): a for a in eas.get_all_level_actors() if TAG in [str(t) for t in a.tags]}
    for short in drop or []:
        for lbl, a in list(acts.items()):
            if lbl in ("ORIG_" + short, "CARD_" + short) or lbl.startswith("LBL_" + short + " "):
                eas.destroy_actor(a)
                out["deleted"].append(lbl)
    for short, mesh in (remap or {}).items():
        a = acts.get("CARD_" + short)
        sm = unreal.EditorAssetLibrary.load_asset(mesh)
        if not (a and sm):
            out["missing"].append(short)
            continue
        comp = a.static_mesh_component
        comp.set_static_mesh(sm)
        comp.set_editor_property("override_materials", [])
        comp.set_editor_property("cast_shadow", False)
        out["repointed"] += 1
    cdo = unreal.find_object(None, CDO)
    prev = bool(cdo.get_editor_property("bSCCAutoAddNewFiles"))
    cdo.set_editor_property("bSCCAutoAddNewFiles", False)
    try:
        out["saved"] = bool(unreal.EditorLoadingAndSavingUtils.save_current_level())
    finally:
        cdo.set_editor_property("bSCCAutoAddNewFiles", prev)
    out["ok"] = not out["missing"]
    out["lines"].append("repointed %d, deleted %s, missing %s" % (out["repointed"], out["deleted"], out["missing"]))
    json.dump(out, open(result_file, "w"), indent=1)
    return out
