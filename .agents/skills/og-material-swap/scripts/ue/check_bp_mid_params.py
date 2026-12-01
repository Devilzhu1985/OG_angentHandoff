"""[runs INSIDE Unreal] Read-only: for actors of given BP classes in the current world,
read the MIDs on their mesh components and report the given parameter values (to
verify a BP param fix took effect after reconstruction).
params: bps=[...], scalars=[...], vectors=[...], max_per_bp=5"""
import json
import unreal


def _get(m, kind, name):
    for fn in ("k2_get_%s_parameter_value" % kind, "get_%s_parameter_value" % kind):
        f = getattr(m, fn, None)
        if f:
            return f(name)
    return None


def run(result_file=None, bps=None, scalars=None, vectors=None, max_per_bp=5, **_):
    w = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    out = {"ok": True, "lines": [], "world": w.get_path_name(), "items": {},
           "mid_api": [x for x in dir(unreal.MaterialInstanceDynamic) if "parameter_value" in x]}
    for bp in bps or []:
        gc = unreal.EditorAssetLibrary.load_blueprint_class(bp)
        rows = []
        acts = unreal.GameplayStatics.get_all_actors_of_class(w, gc) if gc else []
        for a in acts[:int(max_per_bp)]:
            for c in a.get_components_by_class(unreal.MeshComponent):
                for i, m in enumerate(c.get_materials()):
                    if isinstance(m, unreal.MaterialInstanceDynamic):
                        d = {"actor": a.get_actor_label(), "comp": c.get_name(), "slot": i,
                             "parent": m.get_editor_property("parent").get_path_name().rsplit("/", 1)[-1]}
                        for s in scalars or []:
                            x = _get(m, "scalar", s)
                            d[s] = round(x, 4) if isinstance(x, float) else x
                        for v in vectors or []:
                            x = _get(m, "vector", v)
                            d[v] = [round(x.r, 3), round(x.g, 3), round(x.b, 3)] if x is not None else None
                        rows.append(d)
        out["items"][bp.rsplit("/", 1)[-1]] = {"n_actors": len(acts), "mids": rows}
    if result_file:
        json.dump(out, open(result_file, "w", encoding="utf-8"), default=str)
    return out
