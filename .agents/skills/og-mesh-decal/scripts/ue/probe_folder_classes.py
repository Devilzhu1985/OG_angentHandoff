"""[runs INSIDE Unreal] READ-ONLY: registry class of every asset under `paths` + referencers of the old ones (are the
old assets real copies or redirectors; does anything still point at them). params: paths=[dir], probe_refs=True"""
import json

import unreal


def run(result_file=None, paths=None, probe_refs=True, **_):
    ar = unreal.AssetRegistryHelpers.get_asset_registry()
    ar.scan_paths_synchronous(list(paths or []), True)
    hard = unreal.AssetRegistryDependencyOptions(False, True, False, False, False)
    out = {"ok": True, "assets": {}}
    for p in paths or []:
        for a in ar.get_assets_by_path(p, True) or []:
            pkg = str(a.package_name)
            d = {"class": str(a.asset_class_path.asset_name)}
            if probe_refs:
                d["refs"] = sorted(str(r) for r in (ar.get_referencers(pkg, hard) or []) if not str(r).startswith("/Script/"))[:6]
            out["assets"][pkg] = d
    json.dump(out, open(result_file, "w"), indent=1)
    return out
