"""[runs INSIDE Unreal] Make the open SANDBOX review map safe for in-place write-back: destroy the review
actors (tag 'EmissiveReview') whose slots render any of `targets` (directly or via parent chain), plus
their labels. Saves the level (auto-add off). Refuses outside /Game/Developers/hongczhu/.
Run check_world_clear.py in a SEPARATE bridge call afterwards (lets the editor tick / release proxies).
params: targets=[package paths], save=True"""
import json
import unreal

TAG = "EmissiveReview"
_CDO = "/Script/UnrealEd.Default__EditorLoadingSavingSettings"


def run(result_file=None, targets=None, save=True, **_):
    out = {"ok": False, "lines": [], "destroyed": []}
    w = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    cur = w.get_outermost().get_name()
    if not cur.startswith("/Game/Developers/hongczhu/"):
        out["lines"].append("REFUSED: %s is not a sandbox level" % cur)
        if result_file:
            json.dump(out, open(result_file, "w"), default=str)
        return out
    tg = set(t.split(".")[0] for t in (targets or []))
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    actors = [a for a in eas.get_all_level_actors() if TAG in [str(t) for t in a.tags]]
    kill_ids = set()
    for a in actors:
        for c in a.get_components_by_class(unreal.PrimitiveComponent):
            try:
                mats = c.get_materials()
            except Exception:
                continue
            for m in mats:
                cur_m = m
                while cur_m is not None:
                    if cur_m.get_path_name().split(".")[0] in tg:
                        kill_ids.add(a.get_actor_label())
                        break
                    cur_m = cur_m.get_editor_property("parent") if isinstance(cur_m, unreal.MaterialInstance) else None
    for a in actors:
        lab = a.get_actor_label()
        base = lab.split("_")[0]
        if lab in kill_ids or (lab.endswith("_label") and any(k.startswith(base + "_") for k in kill_ids)):
            out["destroyed"].append(lab)
            eas.destroy_actor(a)
    if save:
        cdo = unreal.find_object(None, _CDO)
        prev = bool(cdo.get_editor_property("bSCCAutoAddNewFiles"))
        cdo.set_editor_property("bSCCAutoAddNewFiles", False)
        try:
            out["saved"] = bool(unreal.EditorLoadingAndSavingUtils.save_current_level())
        finally:
            cdo.set_editor_property("bSCCAutoAddNewFiles", prev)
    out["ok"] = True
    out["lines"].append("destroyed %d actors" % len(out["destroyed"]))
    if result_file:
        json.dump(out, open(result_file, "w", encoding="utf-8"), default=str)
    return out
