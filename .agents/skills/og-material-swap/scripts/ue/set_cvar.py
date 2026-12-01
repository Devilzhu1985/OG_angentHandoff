"""[runs INSIDE Unreal] Set a console variable (used to toggle r.Nanite around captures).
params: cmd="r.Nanite 0", query="r.Nanite" """
import json
import unreal


def run(result_file=None, cmd="", query="", **_):
    w = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    out = {"ok": True, "lines": []}
    if query:
        out["before"] = unreal.SystemLibrary.get_console_variable_int_value(query)
    if cmd:
        unreal.SystemLibrary.execute_console_command(w, cmd)
    if query:
        out["after"] = unreal.SystemLibrary.get_console_variable_int_value(query)
    if result_file:
        json.dump(out, open(result_file, "w"), default=str)
    return out
