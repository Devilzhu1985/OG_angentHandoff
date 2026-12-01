"""[runs INSIDE Unreal] Save the current level only if it lives in /Game/Developers/hongczhu/ (auto-add off)."""
import json
import unreal
_CDO = "/Script/UnrealEd.Default__EditorLoadingSavingSettings"


def run(result_file=None, **_):
    out = {"ok": False, "lines": []}
    w = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world().get_outermost().get_name()
    if not w.startswith("/Game/Developers/hongczhu/"):
        out["lines"].append("REFUSED: %s is not a sandbox level" % w)
    else:
        cdo = unreal.find_object(None, _CDO)
        prev = bool(cdo.get_editor_property("bSCCAutoAddNewFiles"))
        cdo.set_editor_property("bSCCAutoAddNewFiles", False)
        try:
            out["ok"] = bool(unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).save_current_level())
        finally:
            cdo.set_editor_property("bSCCAutoAddNewFiles", prev)
        out["lines"].append("saved %s: %s" % (w, out["ok"]))
    json.dump(out, open(result_file, "w"))
    return out
