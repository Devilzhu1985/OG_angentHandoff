import json, unreal
def run(result_file=None, **_):
    s = unreal.get_editor_subsystem(unreal.AssetEditorSubsystem)
    out = {"ok": True, "lines": [], "methods": [m for m in dir(s) if not m.startswith("_")]}
    json.dump(out, open(result_file, "w"))
    return out
