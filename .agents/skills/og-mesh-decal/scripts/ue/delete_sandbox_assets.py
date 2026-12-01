"""[runs INSIDE Unreal] Delete sandbox assets safely: only under the caller's sandbox_root (/Game/Developers/<user>/), refuses any asset that has a
hard/soft referencer outside the delete set (registry), closes open asset editors first, deletes in the given order.
dry_run=True only reports. params: assets=[pkg], dry_run=True"""
import json

import unreal



def run(result_file=None, assets=None, dry_run=True, sandbox_root="", **_):
    sandbox_root = (sandbox_root or "/Game/Developers/hongczhu/").rstrip("/") + "/"
    if not sandbox_root.startswith("/Game/Developers/"):
        raise ValueError("sandbox_root must be under /Game/Developers/")
    ROOT = sandbox_root
    out = {"ok": False, "lines": [], "deleted": [], "blocked": {}, "failed": []}
    ar = unreal.AssetRegistryHelpers.get_asset_registry()
    hard = unreal.AssetRegistryDependencyOptions(False, True, False, False, False)
    soft = unreal.AssetRegistryDependencyOptions(True, False, False, False, False)
    aset = set(assets or [])
    for a in assets or []:
        if not a.startswith(ROOT):
            out["blocked"][a] = ["outside sandbox"]
            continue
        refs = {str(r) for r in (ar.get_referencers(a, hard) or [])} | {str(r) for r in (ar.get_referencers(a, soft) or [])}
        ext = sorted(r for r in refs if r not in aset and not r.startswith("/Script/"))
        if ext:
            out["blocked"][a] = ext[:5]
    todo = [a for a in assets or [] if a not in out["blocked"]]
    out["lines"].append("%d to delete, %d blocked" % (len(todo), len(out["blocked"])))
    if not dry_run:
        aes = unreal.get_editor_subsystem(unreal.AssetEditorSubsystem)
        for a in todo:
            obj = unreal.EditorAssetLibrary.load_asset(a) if unreal.EditorAssetLibrary.does_asset_exist(a) else None
            if obj is None:
                continue
            try:
                aes.close_all_editors_for_asset(obj)
            except Exception:
                pass
            if unreal.EditorAssetLibrary.delete_asset(a):
                out["deleted"].append(a)
            else:
                out["failed"].append(a)
        unreal.SystemLibrary.collect_garbage()
    out["ok"] = not out["failed"]
    json.dump(out, open(result_file, "w"), indent=1)
    return out
