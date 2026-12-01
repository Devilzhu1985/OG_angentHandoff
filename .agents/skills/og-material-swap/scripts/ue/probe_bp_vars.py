"""[runs INSIDE Unreal] Read-only: default values of given BP variables (via the
generated class CDO) + per-instance values on actors of those classes in the
current world.
params: bps=[...], vars=[...]"""
import json
import unreal


def _s(v):
    if isinstance(v, unreal.LinearColor):
        return [round(v.r, 4), round(v.g, 4), round(v.b, 4), round(v.a, 4)]
    return v if isinstance(v, (int, float, bool, str)) or v is None else str(v)


def run(result_file=None, bps=None, vars=None, **_):
    out = {"ok": True, "lines": [], "cdo": {}, "instances": {}, "world": None}
    w = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    out["world"] = w.get_path_name()
    classes = {}
    for bp in bps or []:
        gc = unreal.EditorAssetLibrary.load_blueprint_class(bp)
        if not gc:
            out["cdo"][bp] = "no class"
            continue
        classes[bp] = gc
        cdo = unreal.get_default_object(gc)
        d = {}
        for v in vars or []:
            try:
                d[v] = _s(cdo.get_editor_property(v))
            except Exception:
                pass
        out["cdo"][bp] = d
    for bp, gc in classes.items():
        rows = []
        for a in unreal.GameplayStatics.get_all_actors_of_class(w, gc):
            d = {"actor": a.get_actor_label()}
            for v in vars or []:
                try:
                    d[v] = _s(a.get_editor_property(v))
                except Exception:
                    pass
            rows.append(d)
        out["instances"][bp] = rows
    if result_file:
        json.dump(out, open(result_file, "w", encoding="utf-8"), default=str)
    return out
