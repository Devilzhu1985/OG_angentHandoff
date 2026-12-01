"""[runs INSIDE Unreal] Create converted COPIES of MIs from convert_proposal.json.

Only writes under /Game/Developers/hongczhu/EmissiveSwap_Atrium/Copies/. Originals
are duplicated (read), never edited, never checked out. Re-runnable: an existing
copy is reused and fully re-applied (all params cleared first).
P4 auto-add is switched off during the run; disk paths of everything saved are
returned so the caller can `p4 revert -k` them (creation still marks for add).

params: proposal_path
"""
import json
import os
import unreal

_CDO = "/Script/UnrealEd.Default__EditorLoadingSavingSettings"
_AUTO = "bSCCAutoAddNewFiles"
DEFAULT_ROOT = "/Game/Developers/hongczhu/EmissiveSwap_Atrium/Copies/"
mel = unreal.MaterialEditingLibrary
eal = unreal.EditorAssetLibrary


def _disk(path):
    content = unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_content_dir())
    return os.path.normpath(os.path.join(content, *path.split(".")[0][len("/Game/"):].split("/")) + ".uasset")


def run(result_file=None, proposal_path="", copy_root="", **_):
    ROOT = (copy_root.rstrip("/") + "/") if copy_root else DEFAULT_ROOT
    if not ROOT.startswith("/Game/Developers/hongczhu/"):
        raise RuntimeError("copy_root must be in the sandbox")
    props = json.load(open(proposal_path, encoding="utf-8"))
    out = {"ok": True, "lines": [], "assets": [], "unexpected_add": [], "errors": []}
    log = out["lines"].append
    cdo = unreal.find_object(None, _CDO)
    prev = bool(cdo.get_editor_property(_AUTO))
    cdo.set_editor_property(_AUTO, False)
    try:
        for p in props:
            dst = p["dst"]
            if not dst.startswith(ROOT):
                out["errors"].append("refused dst outside sandbox: " + dst)
                continue
            try:
                if eal.does_asset_exist(dst):
                    mi = eal.load_asset(dst)
                else:
                    mi = eal.duplicate_asset(p["src"], dst)
                if not isinstance(mi, unreal.MaterialInstanceConstant):
                    out["errors"].append("%s: copy is not a MIC" % dst)
                    continue
                parent = eal.load_asset(p["parent"])
                if parent is None:
                    out["errors"].append("%s: parent not loadable %s" % (dst, p["parent"]))
                    continue
                mel.clear_all_material_instance_parameters(mi)
                mel.set_material_instance_parent(mi, parent)
                # NOTE: on this branch the set_* calls return False even when the value is
                # applied, so success is checked by reading the copies back (verify step).
                for k, v in p["scalars"].items():
                    mel.set_material_instance_scalar_parameter_value(mi, k, float(v))
                for k, v in p["vectors"].items():
                    mel.set_material_instance_vector_parameter_value(mi, k, unreal.LinearColor(*[float(x) for x in v]))
                for k, v in p["textures"].items():
                    t = eal.load_asset(v)
                    if t is None:
                        out["errors"].append("%s: texture not loadable %s" % (dst, v))
                    else:
                        mel.set_material_instance_texture_parameter_value(mi, k, t)
                mel.update_material_instance(mi)
                eal.save_loaded_asset(mi, False)
                out["assets"].append(dst)
                out["unexpected_add"].append(_disk(dst))
            except Exception as e:
                out["errors"].append("%s: %s" % (dst, e))
    finally:
        cdo.set_editor_property(_AUTO, prev)
    log("copies written: %d, errors: %d" % (len(out["assets"]), len(out["errors"])))
    out["ok"] = not out["errors"]
    if result_file:
        json.dump(out, open(result_file, "w", encoding="utf-8"), default=str)
    return out
