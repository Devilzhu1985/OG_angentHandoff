"""[runs INSIDE Unreal] Move + rename a set of assets (mapping old -> new), fix up referencers, remove the redirectors
the move leaves behind, delete the emptied source folder. Auto-add off. Only inside the sandbox / environment-art roots.
SAFETY: refuses if a target already exists or a path is outside the allowed roots.
params: mapping={old_pkg: new_pkg}, src_dir, dry_run=True"""
import json

import unreal

CDO = "/Script/UnrealEd.Default__EditorLoadingSavingSettings"
PROD_ROOTS = ("/Game/OG2/IMMOArts/Environments/",)
EAL = unreal.EditorAssetLibrary


def run(result_file=None, mapping=None, src_dir="", dry_run=True, sandbox_root="", **_):
    sandbox_root = (sandbox_root or "/Game/Developers/hongczhu/").rstrip("/") + "/"
    if not sandbox_root.startswith("/Game/Developers/"):
        raise ValueError("sandbox_root must be under /Game/Developers/")
    ALLOWED = (sandbox_root,) + PROD_ROOTS
    out = {"ok": False, "lines": [], "moved": [], "errors": [], "redirectors_left": []}
    log = out["lines"].append
    mapping = mapping or {}
    for o, n in mapping.items():
        if not (o.startswith(ALLOWED) and n.startswith(ALLOWED)):
            out["errors"].append("outside allowed roots: %s -> %s" % (o, n))
        elif EAL.does_asset_exist(n):
            out["errors"].append("target exists: %s" % n)
        elif not EAL.does_asset_exist(o):
            out["errors"].append("source missing: %s" % o)
    if out["errors"] or dry_run:
        log("%d mappings, %d errors, dry_run=%s" % (len(mapping), len(out["errors"]), dry_run))
        out["ok"] = not out["errors"]
        json.dump(out, open(result_file, "w"), indent=1)
        return out
    cdo = unreal.find_object(None, CDO)
    prev = bool(cdo.get_editor_property("bSCCAutoAddNewFiles"))
    cdo.set_editor_property("bSCCAutoAddNewFiles", False)
    try:
        # textures first, then the MI, then meshes: referencers get updated as each dependency moves
        order = sorted(mapping, key=lambda p: (0 if "/Textures/" in p else 1 if "/MI/" in p else 2, p))
        for o in order:
            if EAL.rename_asset(o, mapping[o]):
                out["moved"].append(mapping[o])
            else:
                out["errors"].append("rename failed: %s" % o)
        # fix up and delete redirectors left in the source folder
        ar = unreal.AssetRegistryHelpers.get_asset_registry()
        ar.scan_paths_synchronous([src_dir], True)
        reds = [EAL.load_asset(str(a.package_name)) for a in ar.get_assets_by_path(src_dir, True) or []
                if str(a.asset_class_path.asset_name) == "ObjectRedirector"]
        reds = [r for r in reds if r]
        if reds:
            unreal.AssetToolsHelpers.get_asset_tools().fixup_referencers(reds)
        for a in ar.get_assets_by_path(src_dir, True) or []:
            if str(a.asset_class_path.asset_name) == "ObjectRedirector":
                p = str(a.package_name)
                if not EAL.delete_asset(p):
                    out["redirectors_left"].append(p)
        left = EAL.list_assets(src_dir, True, False)
        if not left:
            EAL.delete_directory(src_dir)
        log("moved %d, errors %d, redirectors left %d, assets left in src %d" % (
            len(out["moved"]), len(out["errors"]), len(out["redirectors_left"]), len(left)))
        out["ok"] = not out["errors"] and not out["redirectors_left"]
    finally:
        cdo.set_editor_property("bSCCAutoAddNewFiles", prev)
    json.dump(out, open(result_file, "w"), indent=1)
    return out
