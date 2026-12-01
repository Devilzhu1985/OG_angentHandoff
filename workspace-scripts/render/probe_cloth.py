"""[runs INSIDE Unreal] Read-only: which bindings in a sequence tree carry cloth (SkeletalMesh with clothing data or a
ChaosClothComponent), plus ChaosCaching availability."""
import json
import unreal


def _cloth_of_obj(o):
    hits = []
    comps = []
    if isinstance(o, unreal.Actor):
        comps = o.get_components_by_class(unreal.ActorComponent)
    elif isinstance(o, unreal.ActorComponent):
        comps = [o]
    for c in comps:
        cn = c.get_class().get_name()
        if "ClothComponent" in cn:
            hits.append({"comp": c.get_name(), "cls": cn})
        elif isinstance(c, unreal.SkeletalMeshComponent):
            sk = c.get_skeletal_mesh_asset() if hasattr(c, "get_skeletal_mesh_asset") else c.skeletal_mesh
            if sk:
                try:
                    ca = sk.get_editor_property("mesh_clothing_assets")
                except Exception:
                    ca = []
                if ca:
                    hits.append({"comp": c.get_name(), "cls": cn, "mesh": sk.get_path_name().split(".")[0],
                                 "clothing_assets": len(ca)})
    return hits


def walk(seq, world, depth, rows):
    for b in seq.get_bindings():
        name = str(b.get_display_name())
        objs = []
        try:
            objs = list(unreal.SequencerTools.get_bound_objects(world, seq, [b], seq.get_playback_range()) and [])
        except Exception:
            pass
        tmpl = None
        try:
            tmpl = b.get_object_template()
        except Exception:
            pass
        for o in ([tmpl] if tmpl else []) + objs:
            h = _cloth_of_obj(o)
            if h:
                rows.append({"seq": seq.get_name(), "binding": name, "obj": o.get_class().get_name(), "cloth": h})
    if depth < 4:
        for t in seq.get_tracks():
            for s in t.get_sections():
                if hasattr(s, "get_sequence") and s.get_sequence():
                    walk(s.get_sequence(), world, depth + 1, rows)


def run(result_file=None, sequence="", **_):
    out = {"ok": True, "lines": []}
    out["chaos_caching_loaded"] = hasattr(unreal, "ChaosCacheManager")
    w = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    seq = unreal.EditorAssetLibrary.load_asset(sequence)
    rows = []
    walk(seq, w, 0, rows)
    out["cloth_bindings"] = rows
    # possessed actors in the open level with cloth
    lvl = []
    for a in unreal.GameplayStatics.get_all_actors_of_class(w, unreal.Actor):
        h = _cloth_of_obj(a)
        if h:
            lvl.append({"actor": a.get_actor_label(), "cls": a.get_class().get_name(), "cloth": h})
    out["level_cloth_actors"] = lvl[:40]
    out["world"] = w.get_path_name()
    json.dump(out, open(result_file, "w", encoding="utf-8"), default=str, indent=1)
    return out
