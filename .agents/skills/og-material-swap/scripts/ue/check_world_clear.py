"""[runs INSIDE Unreal] Read-only: does any component in the CURRENT world render one
of the target MIs (directly, as a MID of it, or as a child of it)? Used before
in-place write-back to avoid the live-MID reparent crash.
params: targets=[package paths]"""
import json
import unreal


def run(result_file=None, targets=None, **_):
    tg = set(t.split(".")[0] for t in (targets or []))
    w = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    out = {"ok": True, "lines": [], "world": w.get_path_name(), "hits": [], "n_components": 0}
    for a in unreal.GameplayStatics.get_all_actors_of_class(w, unreal.Actor):
        for c in a.get_components_by_class(unreal.PrimitiveComponent):
            out["n_components"] += 1
            try:
                mats = c.get_materials()
            except Exception:
                continue
            for m in mats:
                cur, chain = m, []
                while cur is not None:
                    chain.append(cur.get_path_name().split(".")[0])
                    cur = cur.get_editor_property("parent") if isinstance(cur, unreal.MaterialInstance) else None
                hit = [x for x in chain if x in tg]
                if hit:
                    out["hits"].append({"actor": a.get_actor_label(), "comp": c.get_name(),
                                        "mat": chain[0], "target": hit[0], "is_mid": isinstance(m, unreal.MaterialInstanceDynamic)})
    out["safe"] = not out["hits"]
    if result_file:
        json.dump(out, open(result_file, "w", encoding="utf-8"), default=str)
    return out
