"""[runs INSIDE Unreal] Read-only perf facts: compiled shader statistics of masters,
used-texture lists, and size/format of given textures."""
import json
import unreal

mel = unreal.MaterialEditingLibrary


def _stats(m):
    d = {}
    try:
        s = mel.get_statistics(m)
        for k in dir(s):
            if k.startswith("_"):
                continue
            try:
                v = getattr(s, k)
                if isinstance(v, (int, float, str, bool)):
                    d[k] = v
            except Exception:
                pass
    except Exception as e:
        d["err"] = str(e)
    return d


def run(result_file=None, materials=None, textures=None, **_):
    out = {"ok": True, "lines": [], "materials": {}, "textures": {}}
    for p in materials or []:
        m = unreal.EditorAssetLibrary.load_asset(p)
        if m is None:
            out["materials"][p] = None
            continue
        base = m
        while isinstance(base, unreal.MaterialInstance):
            base = base.get_editor_property("parent")
        d = {"class": m.get_class().get_name(), "stats": _stats(base) if base else {}}
        try:
            d["used_textures"] = [t.get_path_name() for t in mel.get_used_textures(m)]
        except Exception as e:
            d["used_textures_err"] = str(e)
        out["materials"][p] = d
    for p in textures or []:
        t = unreal.EditorAssetLibrary.load_asset(p)
        if t is None:
            out["textures"][p] = None
            continue
        d = {}
        for k in ("compression_settings", "lod_group", "virtual_texture_streaming", "srgb", "lod_bias"):
            try:
                d[k] = str(t.get_editor_property(k))
            except Exception:
                pass
        try:
            d["size"] = [t.blueprint_get_size_x(), t.blueprint_get_size_y()]
        except Exception:
            pass
        out["textures"][p] = d
    if result_file:
        json.dump(out, open(result_file, "w", encoding="utf-8"), default=str)
    return out
