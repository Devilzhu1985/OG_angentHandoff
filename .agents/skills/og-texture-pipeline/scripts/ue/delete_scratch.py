"""[runs INSIDE Unreal] Delete a scratch folder of untracked old-revision copies.
Refuses any folder that is not under /Game/Developers/ and named _wb_probe_tmp,
so it can never touch real content.

params: folder="/Game/Developers/<user>/_wb_probe_tmp"
"""
import json

import unreal


def run(result_file=None, folder="", **_):
    out = {"ok": False, "lines": [], "assets": [], "unexpected_add": []}
    eal = unreal.EditorAssetLibrary
    f = folder.rstrip("/")
    if not (f.startswith("/Game/Developers/") and f.endswith("/_wb_probe_tmp")):
        out["lines"].append("refused: %s is not a /Game/Developers/*/_wb_probe_tmp folder" % f)
    elif not eal.does_directory_exist(f):
        out["ok"] = True
        out["lines"].append("nothing to delete")
    else:
        n = len(eal.list_assets(f, True, False))
        out["ok"] = bool(eal.delete_directory(f))
        out["lines"].append("deleted %d scratch assets: %s" % (n, out["ok"]))
    out["still_there"] = eal.does_directory_exist(f)
    if result_file:
        with open(result_file, "w", encoding="utf-8") as f2:
            json.dump(out, f2, indent=2)
    return out
