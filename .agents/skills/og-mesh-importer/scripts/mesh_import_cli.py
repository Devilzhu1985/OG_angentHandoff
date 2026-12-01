"""Mesh Importer without the window - for an agent. Same code path as the GUI
(mesh_import.discover -> apply_names -> prepare -> manifest -> ue_import_mesh
inside the open editor), same defaults, imported from the bundled tool.

    python mesh_import_cli.py scan  <folder|zip|mesh> [...]            # what would happen, no UE
    python mesh_import_cli.py import <folder|zip|mesh> [...]           # DRY RUN in the editor
    python mesh_import_cli.py import <...> --apply                     # really import

Row options (row numbers are from `scan`):
    --only 1,3           import only these rows          --skip 2
    --up 2=Z             OBJ up axis per row (Y default)  --name 1=SM_Props_KWC_Lamp_01
Where/naming: --root /Game/... (default KWC) --category X --type Props --number 01
    --packed _SRO|_MRO --color D|C --per-set --mesh-dir Mesh --tex-dir Textures --mi-dir MI
Material/mesh: --parent /Game/... --no-mi --no-assign --no-nanite --no-combine
    --collision --lightmap-uvs --scale 1.0
Perforce: new files are NOT added (anything the editor adds anyway is undone with
`p4 revert -k`); existing assets are checked out; nothing is ever submitted.
--p4-add exists only for when Hong explicitly asks for it.

Exit: 0 ok, 1 problems / import errors, 2 no editor / bad arguments.
Run with the toolbuild python; from Git Bash set MSYS_NO_PATHCONV=1.
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(HERE, "tool")
sys.path.insert(0, TOOL)

import mesh_import as mi          # noqa: E402
import mesh_importer_gui as gui   # noqa: E402  (constants only - no window is created)
import project_config as pc       # noqa: E402
import ue_bridge                  # noqa: E402

IMPORT_MODULE = os.path.join(TOOL, "ue_import_mesh.py")
STAGING = gui.DEFAULT_STAGING + "_cli"          # never clobber the GUI's staging
UPROJECT = os.environ.get("OG_UPROJECT", r"D:\OG2\MMO\UE5\IMMO_Client\IMMO_Client.uproject")


def unmsys(s):
    if isinstance(s, str) and "/Game/" in s and not s.startswith("/Game/") and ":" in s[:3]:
        return s[s.index("/Game/"):]
    return s


def rows_arg(text):
    return {int(x) for x in text.split(",") if x.strip()} if text else set()


def pairs_arg(items):
    out = {}
    for it in items or []:
        k, _, v = it.partition("=")
        out[int(k)] = v.strip()
    return out


def root_problem(root, category):
    if not root.startswith("/Game/"):
        return "the root must be a /Game/... folder"
    if not any(root == a.rstrip("/") or root.startswith(a) for a in gui.ALLOWED_ROOTS):
        return "must be under %s" % " / ".join(gui.ALLOWED_ROOTS)
    if not pc.valid_game_path(root):
        return "folder names must be plain (letters, digits, _ -)"
    if category.lower() in gui.STRUCTURAL:
        return "'%s' is a content folder, not a category" % category
    if category and not pc.valid_folder_name(category):
        return "'%s' is not a usable category name" % category
    return ""


def build(a):
    root = unmsys(a.root).rstrip("/")
    why = root_problem(root, a.category)
    if why:
        raise SystemExit("asset root: " + why)
    skipped = []
    sets, skipped = mi.discover([os.path.abspath(p) for p in a.inputs], STAGING,
                                skipped=skipped)
    token = a.category or root.rsplit("/", 1)[-1]
    mi.apply_names(sets, a.type, token, a.number)
    base = root + ("/" + a.category if a.category else "")
    md, td, idir = base + "/" + a.mesh_dir, base + "/" + a.tex_dir, base + "/" + a.mi_dir
    only, skip, ups, names = rows_arg(a.only), rows_arg(a.skip), pairs_arg(a.up), pairs_arg(a.name)
    for i, ms in enumerate(sets, 1):
        ms.include = (not only or i in only) and i not in skip
        ms.mesh_dir, ms.tex_dir, ms.mi_dir = md, td, idir
        if i in ups:
            if not ms.up:
                raise SystemExit("row %d is not an OBJ - no up axis to set" % i)
            mi.set_up_axis(ms, ups[i].upper())
        if i in names:
            ms.mesh, ms.custom = names[i], True
            for k, ts in enumerate(ms.sets):
                tb = mi.derive_tex_base(ms.mesh)
                ts.base = "%s_%s" % (tb, chr(65 + k)) if len(ms.sets) > 1 else tb
                ts.mi = mi.derive_mi_name(ts.base)
        for ts in ms.sets:
            ts.dir = (td + "/" + ts.base) if a.per_set else td
            if ts.needs_convert:
                ts.packed_suffix = a.packed
    return sets, skipped, root


def show(sets, skipped):
    for i, ms in enumerate(sets, 1):
        mark = "x" if ms.active else " "
        extra = ("  up=%s" % ms.up) if ms.up else ""
        print("[%s] %d  %s  <-  %s%s" % (mark, i, ms.mesh, ms.source or ms.fbx_name, extra))
        print("        -> %s" % ms.mesh_dir)
        for n in ms.notes[:4]:
            print("        note: %s" % n)
        for w in ms.warnings:
            print("        WARN: %s" % w)
        for ts in ms.sets:
            state = "convert" if ts.needs_convert else "copy"
            if ts.oversize:
                state += ", scale to 4K"
            print("        %s  %s  [%s]  -> MI %s%s" % (ts.base, ts.roles, state, ts.mi,
                                                      "" if ts.include else "  (skipped)"))
            for w in ts.warnings:
                print("            WARN: %s" % w)
        if not ms.sets:
            print("        (no textures paired - mesh only, no MI)")
    for s in skipped:
        print("skipped: %s" % s)


def find_editor(proj):
    for w in (2.5, 8.0):
        node = ue_bridge.pick_editor(ue_bridge.find_editors(proj.engine_dir, wait=w),
                                     proj.uproject)
        if node:
            return node
    return None


def do_import(a, sets, root):
    proj = pc.make_project(unmsys(a.uproject))
    if not proj.ok:
        raise SystemExit("project: " + "; ".join(proj.problems))
    chosen = [m for m in sets if m.active]
    if not chosen:
        raise SystemExit("no rows selected")
    problems = mi.prepare(sets, STAGING, color_suffix=a.color.lstrip("_"), log=print)
    for ms in chosen:
        why = mi.problem(ms, ms.tex_dir, ms.mi_dir)
        if why:
            problems.append("%s: %s" % (ms.mesh, why))
    if problems:
        print("PROBLEMS:\n  " + "\n  ".join(problems))
        return 1
    man = mi.write_manifest(sets, {"root": root, "category": a.category,
                                   "packed_suffix": a.packed},
                            os.path.join(STAGING, "manifest.json"))
    params = dict(manifest=man, mi_root=chosen[0].mi_dir if not a.no_mi else "",
                  mi_parent=unmsys(a.parent), mi_scalars=dict(gui.MI_SCALARS),
                  nanite=not a.no_nanite, combine_meshes=not a.no_combine,
                  auto_collision=a.collision, generate_lightmap_uvs=a.lightmap_uvs,
                  import_scale=a.scale, assign_materials=not a.no_assign,
                  make_mi=not a.no_mi, dry_run=not a.apply, add_to_p4=a.p4_add,
                  sync_browser=a.apply)
    node = find_editor(proj)
    if not node:
        if pc.editor_probably_open(proj):
            print("Unreal is open on this project but not answering (busy?). Wait, retry.")
        else:
            print("No editor has %s open. Open it first (headless import is not used "
                  "from the CLI)." % proj.uproject)
        return 2
    print("=== %s into %s ===" % ("IMPORT" if a.apply else "DRY RUN", proj.name))
    s = ue_bridge.run_import(node["node_id"], IMPORT_MODULE, params, proj.engine_dir)
    for line in s.get("lines", []):
        print("  " + line)
    for w in s.get("warnings", []):
        print("WARN: " + w)
    un = s.get("unexpected_add") or []
    if un and not a.p4_add:
        print("p4: the editor marked %d new file(s) for add - undoing (files kept)" % len(un))
        left = pc.p4_revert_keep(proj, un)
        print("p4: still marked for add: %s" % (left or "none"))
    print("assets:")
    for x in s.get("assets", []):
        print("  %-8s %-15s %s %s" % (x.get("role"), x.get("action"), x.get("path"),
                                      x.get("note", "")))
    out = os.path.join(STAGING, "last_result.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(s, f, indent=1, default=str)
    print("ok:", s.get("ok"), "| full result:", out)
    return 0 if s.get("ok") else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("command", choices=("scan", "import"))
    ap.add_argument("inputs", nargs="+")
    ap.add_argument("--apply", action="store_true", help="import for real (default: dry run)")
    ap.add_argument("--only", default="")
    ap.add_argument("--skip", default="")
    ap.add_argument("--up", action="append", help="ROW=Y|Z for OBJ rows")
    ap.add_argument("--name", action="append", help="ROW=SM_... mesh name (T_/MI_ follow)")
    ap.add_argument("--root", default=gui.DEFAULT_ROOT)
    ap.add_argument("--category", default="")
    ap.add_argument("--type", default="Props")
    ap.add_argument("--number", default="01")
    ap.add_argument("--packed", default="_SRO", choices=("_SRO", "_MRO"))
    ap.add_argument("--color", default="D", choices=("D", "C"))
    ap.add_argument("--per-set", action="store_true")
    ap.add_argument("--mesh-dir", default="Mesh")
    ap.add_argument("--tex-dir", default="Textures")
    ap.add_argument("--mi-dir", default="MI")
    ap.add_argument("--parent", default=gui.DEFAULT_MI_PARENT)
    ap.add_argument("--no-mi", action="store_true")
    ap.add_argument("--no-assign", action="store_true")
    ap.add_argument("--no-nanite", action="store_true")
    ap.add_argument("--no-combine", action="store_true")
    ap.add_argument("--collision", action="store_true")
    ap.add_argument("--lightmap-uvs", action="store_true")
    ap.add_argument("--scale", type=float, default=1.0)
    ap.add_argument("--p4-add", action="store_true", help="only if Hong asks")
    ap.add_argument("--uproject", default=UPROJECT)
    a = ap.parse_args()
    for p in a.inputs:
        if not os.path.exists(p):
            print("not found: %s" % p)
            return 2
    sets, skipped, root = build(a)
    show(sets, skipped)
    if not sets:
        print("nothing importable found")
        return 1
    if a.command == "scan":
        return 0
    return do_import(a, sets, root)


if __name__ == "__main__":
    sys.exit(main())
