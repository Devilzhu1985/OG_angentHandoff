"""[runs INSIDE Unreal] Delete ObjectRedirectors (only that class) under `src_dir` that nothing references any more,
then delete `src_dir` if it is empty. Restricted to the sandbox / environment-art roots. params: src_dir, dry_run=True"""
import json

import unreal

PROD_ROOTS = ("/Game/OG2/IMMOArts/Environments/",)


def run(result_file=None, src_dir="", dry_run=True, sandbox_root="", **_):
    sandbox_root = (sandbox_root or "/Game/Developers/hongczhu/").rstrip("/") + "/"
    if not sandbox_root.startswith("/Game/Developers/"):
        raise ValueError("sandbox_root must be under /Game/Developers/")
    ALLOWED = (sandbox_root,) + PROD_ROOTS
    out = {"ok": False, "lines": [], "deleted": 0, "kept": {}}
    if not (src_dir.rstrip("/") + "/").startswith(ALLOWED):
        out["lines"].append("REFUSED: %s" % src_dir)
        json.dump(out, open(result_file, "w"))
        return out
    ar = unreal.AssetRegistryHelpers.get_asset_registry()
    ar.scan_paths_synchronous([src_dir], True)
    hard = unreal.AssetRegistryDependencyOptions(True, True, False, False, False)
    eal = unreal.EditorAssetLibrary
    items = ar.get_assets_by_path(src_dir, True) or []
    for a in items:
        pkg, cls = str(a.package_name), str(a.asset_class_path.asset_name)
        if cls != "ObjectRedirector":
            out["kept"][pkg] = "class %s" % cls
            continue
        refs = [str(r) for r in (ar.get_referencers(pkg, hard) or []) if not str(r).startswith("/Script/")]
        if refs:
            out["kept"][pkg] = refs[:3]
            continue
        if not dry_run and eal.delete_asset(pkg):
            out["deleted"] += 1
    if not dry_run and not eal.list_assets(src_dir, True, False):
        eal.delete_directory(src_dir)
    out["lines"].append("%d items, deleted %d, kept %d, dry_run=%s" % (len(items), out["deleted"], len(out["kept"]), dry_run))
    out["ok"] = not out["kept"]
    json.dump(out, open(result_file, "w"), indent=1)
    return out
