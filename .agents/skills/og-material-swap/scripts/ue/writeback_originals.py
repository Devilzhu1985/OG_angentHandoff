"""[runs INSIDE Unreal] WRITE-BACK: apply the approved conversion IN PLACE on the
ORIGINAL material instances (no new MIs). For each proposal entry:
  check out (in the editor's P4 session) -> clear params -> parent = entry["parent"] (default M_Emissive_Lit_Simple)
  (entries with keep_parent=True, e.g. *_Off children of converted MIs, keep their parent)
  -> write the approved params -> save -> read back and compare.
Entries that were merged in review (`merged_into`) get the KEEP MI's approved
values, so the look equals what was reviewed and a later reference repoint is a
no-visual-change cleanup.

SAFETY
- refuses anything under /Game/Developers/hongczhu/ (sandbox) or not in the proposal
- refuses files checked out / locked by someone else, or not at head revision
- base property overrides, phys material etc. are untouched (only parameters change)
- dry_run=True: report what would happen, change nothing
params: proposal_path, skip=[src paths], only=[src paths], dry_run=True
"""
import json
import os
import unreal

mel = unreal.MaterialEditingLibrary
eal = unreal.EditorAssetLibrary
NEW = "/Game/OG2/IMMOArts/Materials/02_MasterMaterials/M_Emissive_Lit_Simple.M_Emissive_Lit_Simple"


def _disk(path):
    content = unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_content_dir())
    return os.path.normpath(os.path.join(content, *path.split(".")[0][len("/Game/"):].split("/")) + ".uasset")


def _close(a, b, tol=1e-4):
    return abs(float(a) - float(b)) <= tol


EMPTY_LEVELS = ("/Game/OG2/IMMOArts/Maps/Login/L_Login",)


def _guard(props):
    """Crash guards (C6, 2026-11-27): an empty level must be open and no target / sandbox copy may be open in an
    asset editor (its preview proxy keeps the MIC's uniform cache alive -> reparent assert)."""
    why = []
    w = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world().get_outermost().get_name()
    if w not in EMPTY_LEVELS:
        why.append("current world %s is not an empty level %s" % (w, EMPTY_LEVELS))
    # this branch exposes no "list edited assets" in Python -> close every editor on a target or its sandbox
    # copy (closing keeps unsaved edits in memory). Only objects already in memory can have an editor open.
    aes = unreal.get_editor_subsystem(unreal.AssetEditorSubsystem)
    for p in props:
        for path in (p["src"], p.get("dst")):
            if not path:
                continue
            a = unreal.find_object(None, path + "." + path.rsplit("/", 1)[-1])
            if a:
                try:
                    aes.close_all_editors_for_asset(a)
                except Exception as e:
                    why.append("cannot close editors for %s: %s" % (path, e))
    return why


def run(result_file=None, proposal_path="", skip=None, only=None, dry_run=True, force_world=False, **_):
    props = json.load(open(proposal_path, encoding="utf-8"))
    if not dry_run:
        why = [x for x in _guard(props) if not (force_world and x.startswith("current world"))]
        if why:
            out = {"ok": False, "lines": ["REFUSED: " + "; ".join(why)], "done": [], "skipped": [], "errors": [],
                   "checked_out": [], "dry_run": dry_run}
            if result_file:
                json.dump(out, open(result_file, "w", encoding="utf-8"), default=str)
            return out
    by_src = {p["src"]: p for p in props}
    skip, only = set(skip or []), set(only or [])
    out = {"ok": True, "lines": [], "done": [], "skipped": [], "errors": [], "checked_out": [], "dry_run": dry_run}
    for p in props:
        src = p["src"]
        if src in skip or (only and src not in only):
            out["skipped"].append({"src": src, "why": "skip list"})
            continue
        if src.startswith("/Game/Developers/hongczhu/"):
            out["errors"].append({"src": src, "why": "refused: sandbox path"})
            continue
        vals = by_src.get(p.get("merged_into") or "", p)       # merged -> keep's approved values
        disk = _disk(src)
        try:
            st = unreal.SourceControl.query_file_state(disk)
            other = bool(st.get_editor_property("is_checked_out_other"))
            current = bool(st.get_editor_property("is_current"))
            mine = bool(st.get_editor_property("is_checked_out"))
        except Exception as e:
            out["errors"].append({"src": src, "why": "p4 state: %s" % e})
            continue
        if other or not current:
            out["skipped"].append({"src": src, "why": "checked out by other" if other else "not at head revision"})
            continue
        if dry_run:
            out["done"].append({"src": src, "would": "checkout+reparent", "values_from": vals["src"], "already_mine": mine})
            continue
        if not mine:
            if not unreal.SourceControl.check_out_file(disk):
                out["errors"].append({"src": src, "why": "checkout failed: %s" % unreal.SourceControl.last_error_msg()})
                continue
        out["checked_out"].append(disk)
        mi = eal.load_asset(src)
        if not isinstance(mi, unreal.MaterialInstanceConstant):
            out["errors"].append({"src": src, "why": "not a MIC"})
            continue
        keep_parent = bool(p.get("keep_parent"))
        orig_parent = mi.get_editor_property("parent")
        mel.clear_all_material_instance_parameters(mi)
        target = p.get("parent") or NEW          # per-entry target master (default: emissive recipe)
        if not keep_parent:
            mel.set_material_instance_parent(mi, eal.load_asset(target))
        for k, v in vals["scalars"].items():
            mel.set_material_instance_scalar_parameter_value(mi, k, float(v))
        for k, v in vals["vectors"].items():
            mel.set_material_instance_vector_parameter_value(mi, k, unreal.LinearColor(*[float(x) for x in v]))
        for k, v in vals["textures"].items():
            t = eal.load_asset(v)
            if t is None:
                out["errors"].append({"src": src, "why": "texture not loadable %s" % v})
            else:
                mel.set_material_instance_texture_parameter_value(mi, k, t)
        mel.update_material_instance(mi)
        saved = eal.save_loaded_asset(mi, False)
        # read back
        bad = []
        par = mi.get_editor_property("parent")
        want_parent = orig_parent.get_path_name() if keep_parent and orig_parent else target
        if not par or par.get_path_name() != want_parent:
            bad.append("parent")
        sc = {str(x.parameter_info.name): x.parameter_value for x in mi.get_editor_property("scalar_parameter_values")}
        for k, v in vals["scalars"].items():
            if k not in sc or not _close(sc[k], v):
                bad.append("s:" + k)
        ve = {str(x.parameter_info.name): x.parameter_value for x in mi.get_editor_property("vector_parameter_values")}
        for k, v in vals["vectors"].items():
            g = ve.get(k)
            if g is None or not all(_close(a, b) for a, b in zip((g.r, g.g, g.b, g.a), v)):
                bad.append("v:" + k)
        te = {str(x.parameter_info.name): (x.parameter_value.get_path_name() if x.parameter_value else None)
              for x in mi.get_editor_property("texture_parameter_values")}
        for k, v in vals["textures"].items():
            if te.get(k) != v:
                bad.append("t:" + k)
        rec = {"src": src, "values_from": vals["src"], "saved": bool(saved), "mismatch": bad}
        (out["errors"] if bad or not saved else out["done"]).append(rec)
    out["ok"] = not out["errors"]
    out["lines"].append("%s: done %d, skipped %d, errors %d" % ("DRY RUN" if dry_run else "WRITE", len(out["done"]),
                                                                 len(out["skipped"]), len(out["errors"])))
    if result_file:
        json.dump(out, open(result_file, "w", encoding="utf-8"), default=str)
    return out
