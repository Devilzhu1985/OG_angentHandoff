"""[runs INSIDE Unreal] Read-only: verify review actors' slot materials match the manifest."""
import json
import unreal


def run(result_file=None, manifest_path="", **_):
    man = {}
    for m in json.load(open(manifest_path, encoding="utf-8"))["manifest"]:
        man[m["actor"]] = dict(m, _want=m["mats"])
        if m.get("actor_conv"):
            man[m["actor_conv"]] = dict(m, _want=m["mats_conv"])
    out = {"ok": True, "lines": [], "checked": 0, "mismatch": [], "missing": []}
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    seen = set()
    by_cls = {}
    for a in eas.get_all_level_actors():
        if "EmissiveReview" not in [str(t) for t in a.tags]:
            continue
        c = a.get_class().get_name()
        by_cls[c] = by_cls.get(c, 0) + 1
        m = man.get(a.get_actor_label())
        if not m:
            continue
        seen.add(a.get_actor_label())
        if isinstance(a, unreal.StaticMeshActor):
            got = [x.get_path_name() if x else None for x in a.static_mesh_component.get_materials()]
            want = m["_want"]
            bad = [i for i, w in enumerate(want) if w and (i >= len(got) or got[i] != w)]
            if bad:
                out["mismatch"].append({"actor": a.get_actor_label(), "slots": bad})
        out["checked"] += 1
    out["missing"] = sorted(set(man) - seen)
    out["by_class"] = by_cls
    if result_file:
        json.dump(out, open(result_file, "w", encoding="utf-8"), default=str)
    return out
