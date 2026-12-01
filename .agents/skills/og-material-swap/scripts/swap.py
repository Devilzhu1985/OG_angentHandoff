"""swap.py - one-command driver for the og-material-swap pipeline (emissive / master swaps).

    python swap.py <job.json> <step> [options]

Steps (in order, see SKILL.md for when Hong must approve):
  status        crash check, current world, sandbox files still opened in P4
  audit         root-material audit of `map` (registry walk) -> data/audit.json + data/report/roots.csv
  collect       objects actually rendered (the map / LI must be LOADED by Hong) -> objects.json, classify -> review_layout
  probe         MI state (+ parent chains) of every MI in the convert groups + old master defaults
  propose       recipe -> convert_proposal.json (+ csv), re-classify so the layout knows the copies
  copies        sandbox copies of the proposal (+ read-back check), p4 revert -k          [plan shown to Hong first]
  review        review map ORIGINAL | CONVERTED: create/open, standard env (night for emissive), populate, verify
  capture       4 views x 2 exposures per pair (batches of 30) -> A/B HTML report + summary
  consolidate   reuse-first merge analysis of solid-colour MIs (approved Lit_Simple family + users)
  bpscan        Blueprints that write material params on the targets: names unknown to the new master
  writeback     PRODUCTION (--yes, after Hong's OK): empty level, world-clear check, dry run, named CL, batches of 10
  ue <module> <json|@file>   raw bridge call (module name from scripts/ue)

Job keys: data (folder with all JSON = OG_SWAP_WORK/OG_SWAP_SUB), map, anchor, sandbox, review_map, title,
night (bool), exposures [[bias, subdir], ...], new_master, writeback_list (optional json, default proposal),
empty_level, cl_desc, project.  Template: scripts/job_template.json.
"""
import argparse
import csv
import glob
import importlib.util
import json
import os
import re
import subprocess
import sys
import time

SK = os.path.dirname(os.path.abspath(__file__))
UE = os.path.join(SK, "ue")
OFF = os.path.join(SK, "offline")
# shared bridge / p4 helpers live in the Type C driver (same bridge, same rules)
_spec = importlib.util.spec_from_file_location("tc", os.path.expanduser("~/.workbuddy/skills/og-type-c-atlas/scripts/tc.py"))
tc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tc)
say, jload, jsave, fwd, p4, disk = tc.say, tc.jload, tc.jsave, tc.fwd, tc.p4, tc.disk
SKIP_GROUPS = ("OK", "OKW", "OFF", "OK!")


def ue(module, params, timeout=900):
    return tc.ue(os.path.join(UE, module + ".py"), params, timeout=timeout)


def load_job(path):
    j = jload(path)
    base = os.path.dirname(os.path.abspath(path))
    j["data"] = os.path.normpath(os.path.join(base, j["data"]))
    for k in ("writeback_list",):
        if j.get(k):
            j[k] = os.path.normpath(os.path.join(base, j[k]))
    j.setdefault("project", "D:/OG2/MMO/UE5/IMMO_Client")
    j.setdefault("empty_level", "/Game/OG2/IMMOArts/Maps/Login/L_Login")
    j.setdefault("night", True)
    j.setdefault("exposures", [[0.55, "ab"], [-3.95, "ab_ev5"]])
    j.setdefault("new_master", "/Game/OG2/IMMOArts/Materials/02_MasterMaterials/M_Emissive_Lit_Simple")
    j["sandbox_root"] = j["sandbox"]                       # for tc.revert_sandbox
    j["copy_root"] = j["sandbox"].rstrip("/") + "/Copies"
    os.makedirs(os.path.join(j["data"], "report"), exist_ok=True)
    return j


def D(job, *p):
    return os.path.join(job["data"], *p)


def offline(job, script, *args):
    env = dict(os.environ, OG_SWAP_WORK=os.path.dirname(job["data"]), OG_SWAP_SUB=os.path.basename(job["data"]),
               OG_SWAP_COPY_ROOT=job["copy_root"], OG_SWAP_ANCHOR=job.get("anchor", ""),
               OG_SWAP_TITLE=job.get("title", job["map"].split("/")[-1]), MSYS_NO_PATHCONV="1")
    r = subprocess.run([sys.executable, os.path.join(OFF, script + ".py")] + list(args), capture_output=True, text=True,
                       env=env, encoding="utf-8", errors="replace")
    open(D(job, "report", script + ".log"), "w", encoding="utf-8").write(r.stdout + r.stderr)
    if r.returncode:
        sys.exit("%s failed:\n%s" % (script, (r.stdout + r.stderr)[-1500:]))
    return r.stdout


def need(job, name, step):
    if not os.path.exists(D(job, name)):
        sys.exit("missing %s - run `%s` first" % (D(job, name), step))


def revert(job):
    tc.revert_sandbox(job)


# ------------------------------------------------------------------ steps
def step_status(job, a):
    tc.step_status(job, a)


def step_audit(job, a):
    o = ue("audit_material_parents", {"map": job["map"], "out_path": fwd(D(job, "audit.json"))}, timeout=1500)
    say("  " + "; ".join(o.get("lines", [])[-3:]))
    out = offline(job, "analyze_audit", D(job, "audit.json"), D(job, "report"))
    say("\n".join(out.strip().splitlines()[-12:]))


def step_collect(job, a):
    need(job, "audit.json", "audit")
    worlds = jload(D(job, "audit.json")).get("worlds_walked") or [job["map"]]
    o = ue("collect_objects", {"worlds": worlds, "out_path": fwd(D(job, "objects.json"))}, timeout=1500)
    say("  " + "; ".join(o.get("lines", [])[-3:]))
    out = offline(job, "classify_emissive_objects")
    say("\n".join(out.strip().splitlines()[-10:]))


def step_probe(job, a):
    need(job, "review_layout.json", "collect")
    lay = jload(D(job, "review_layout.json"))
    mis = sorted({m.split(".")[0] for it in lay if it["group"] not in SKIP_GROUPS for m in it["mats"] if m})
    st = {"items": {}}
    todo = list(mis)
    while todo:
        for i in range(0, len(todo), 60):
            st["items"].update(ue("probe_mi_full", {"assets": todo[i:i + 60]})["items"])
        parents = {c.split(".")[0] for v in st["items"].values() for c in (v.get("chain") or [])[:-1]}
        todo = sorted(p for p in parents if p not in st["items"] and not p.startswith("/Engine/"))
    jsave(D(job, "convert_state.json"), st)
    roots = sorted({v["chain"][-1].split(".")[0] for v in st["items"].values() if v.get("chain")})
    jsave(D(job, "em_roots.json"), ue("probe_master_params", {"materials": roots}))
    say("probe: %d MIs (incl. parents), %d old masters: %s" % (len(st["items"]), len(roots),
                                                              ", ".join(r.split("/")[-1] for r in roots)))


def step_propose(job, a):
    for f, s in (("convert_state.json", "probe"), ("em_roots.json", "probe"), ("review_layout.json", "collect")):
        need(job, f, s)
    out = offline(job, "build_convert_proposal")
    say("\n".join(out.strip().splitlines()[-8:]))
    offline(job, "classify_emissive_objects")          # layout learns mats_conv / conv_info
    say("  csv: %s" % D(job, "report", "convert_proposal_atrium.csv"))


def step_copies(job, a):
    need(job, "convert_proposal.json", "propose")
    props = jload(D(job, "convert_proposal.json"))
    o = ue("make_copies", {"proposal_path": fwd(D(job, "convert_proposal.json")), "copy_root": job["copy_root"]},
           timeout=1500)
    revert(job)
    if o.get("errors"):
        sys.exit("make_copies errors: %s" % o["errors"][:8])
    dsts = [p["dst"] for p in props]
    rb = {}
    for i in range(0, len(dsts), 60):
        rb.update(ue("probe_mi_full", {"assets": dsts[i:i + 60]})["items"])
    jsave(D(job, "copies_state.json"), {"items": rb})
    bad = []
    for p in props:
        got = rb.get(p["dst"]) or {}
        for kind in ("scalars", "vectors"):
            for k, v in (p.get(kind) or {}).items():
                g = (got.get(kind) or {}).get(k)
                ok = g is not None and (abs(g - v) < 1e-3 if kind == "scalars" else all(abs(x - y) < 1e-3 for x, y in zip(g, v)))
                if not ok:
                    bad.append((p["dst"].split("/")[-1], k, v, g))
        for k, v in (p.get("textures") or {}).items():
            if ((got.get("textures") or {}).get(k) or "").split(".")[0] != (v or "").split(".")[0]:
                bad.append((p["dst"].split("/")[-1], k, v, (got.get("textures") or {}).get(k)))
    say("copies: %d made in %s, read-back mismatches: %d" % (len(dsts), job["copy_root"], len(bad)))
    for b in bad[:15]:
        say("   ", b)


def step_review(job, a):
    need(job, "review_layout.json", "collect")
    folder, name = job["review_map"].rsplit("/", 1)
    ue("create_review_map", {"folder": folder, "name": name})
    revert(job)
    if not tc._goto(job, job["review_map"]):
        sys.exit("could not open %s by script - ask Hong to open it, then run `review` again" % job["review_map"])
    ue("setup_review_env", {"map_path": job["review_map"], "night": bool(job["night"]), "save": False})
    o = ue("populate_review_map", {"layout_path": fwd(D(job, "review_layout.json")), "map_path": job["review_map"]},
           timeout=1500)
    jsave(D(job, "populate_out.json"), o)
    revert(job)
    v = ue("verify_review_map", {"manifest_path": fwd(D(job, "populate_out.json"))})
    say("review map %s: %s placements; verify: checked %s, mismatch %d, missing %d" % (
        job["review_map"], o.get("n_places"), v.get("checked"), len(v.get("mismatch") or []), len(v.get("missing") or [])))


def step_capture(job, a):
    need(job, "populate_out.json", "review")
    if not tc._goto(job, job["review_map"]):
        sys.exit("open the review map first")
    man = [m for m in jload(D(job, "populate_out.json"))["manifest"] if m.get("actor_conv")]
    for bias, sub in job["exposures"]:
        for i in range(0, len(man), 30):
            o = ue("capture_pairs", {"manifest_path": fwd(D(job, "populate_out.json")), "map_path": job["review_map"],
                                     "out_dir": fwd(D(job, "report", sub)), "start": i, "count": 30,
                                     "exposure_bias": bias, "nanite_off": bool(job.get("nanite_off", False))}, timeout=1500)
            if not o.get("ok"):
                sys.exit("capture refused: %s" % o.get("lines"))
        say("  captured %d pairs at bias %s -> report/%s" % (len(man), bias, sub))
    out = offline(job, "build_ab_report")
    say("\n".join(out.strip().splitlines()[-4:]))
    say("  report: %s" % D(job, "report", "emissive_AB_report.html"))
    rows = list(csv.DictReader(open(D(job, "report", "ab_metrics.csv"), encoding="utf-8-sig")))
    if rows:
        say("  worst rows (first %d of ab_metrics.csv): %s" % (min(8, len(rows)), [r.get(list(r)[0]) for r in rows[:8]]))


def step_consolidate(job, a):
    need(job, "convert_proposal.json", "propose")
    jsave(D(job, "litsimple_family.json"), ue("probe_litsimple_family", {"skip_prefix": job["sandbox"].rstrip("/") + "/"},
                                             timeout=1500))
    srcs = [p["src"] for p in jload(D(job, "convert_proposal.json"))]
    users = {"items": {}}
    for i in range(0, len(srcs), 60):
        users["items"].update(ue("probe_mi_users", {"mis": srcs[i:i + 60]})["items"])
    jsave(D(job, "src_users.json"), users)
    out = offline(job, "analyze_consolidation")
    say("\n".join(out.strip().splitlines()[-6:]))
    say("  edit %s ({\"merge\": {drop: keep}}) then re-run propose/copies/review" % D(job, "consolidation_map.json"))


def _targets(job):
    lst = jload(job.get("writeback_list") or D(job, "convert_proposal.json"))
    return [p["src"] for p in lst], (job.get("writeback_list") or D(job, "convert_proposal.json"))


def step_bpscan(job, a):
    srcs, _ = _targets(job)
    refs = {}
    for i in range(0, len(srcs), 60):
        refs.update(ue("probe_referencers", {"mis": srcs[i:i + 60]})["items"])
    bps = sorted({r["pkg"] for rows in refs.values() for r in rows if r.get("cls") == "Blueprint"})
    kids = sorted({r["pkg"] for rows in refs.values() for r in rows if r.get("cls") == "MaterialInstanceConstant"} - set(srcs))
    say("referencers: %d Blueprints, %d child MIs not in the list (translate them: keep_parent entries)" % (len(bps), len(kids)))
    for k in kids[:20]:
        say("   child MI:", k)
    if not bps:
        return
    gd = D(job, "bp_graphs")
    os.makedirs(gd, exist_ok=True)
    for i in range(0, len(bps), 10):
        ue("probe_bp_param_writes", {"bps": bps[i:i + 10], "dump_dir": fwd(gd)}, timeout=1500)
    mp = ue("probe_master_params", {"materials": [job["new_master"]]})["mats"]
    m = list(mp.values())[0]
    known = set(m.get("scalars", {})) | set(m.get("vectors", {})) | set(m.get("textures", {})) | set(m.get("switches", {}))
    bad = {}
    for f in glob.glob(os.path.join(gd, "*.json")):
        s = open(f, encoding="utf-8").read()
        for name in re.findall(r'"name":\s*"ParameterName"[^{}]*?"default":\s*"([^"]+)"', s, re.S):
            if name not in known:
                bad.setdefault(os.path.basename(f).split("__")[0], set()).add(name)
    jsave(D(job, "bp_unknown_params.json"), {k: sorted(v) for k, v in bad.items()})
    say("BPs writing parameter names unknown to %s: %d" % (job["new_master"].split("/")[-1], len(bad)))
    for k, v in sorted(bad.items()):
        say("   %-50s %s" % (k, sorted(v)))
    if bad:
        say("  -> plan a fix with ue/fix_bp_param_names.py (see SKILL.md 'Blueprint parameter fix')")


def step_writeback(job, a):
    if not a.yes:
        sys.exit("writeback changes PRODUCTION assets - run with --yes only after Hong approved the plan")
    srcs, lst = _targets(job)
    if not tc._goto(job, job["empty_level"]):
        sys.exit("could not open the empty level")
    c = ue("check_world_clear", {"targets": srcs})
    if not c.get("safe"):
        sys.exit("world not clear: %s" % c.get("hits")[:5])
    o = ue("writeback_originals", {"proposal_path": fwd(lst), "dry_run": True}, timeout=1500)
    if o.get("errors"):
        sys.exit("dry run errors: %s" % o["errors"][:8])
    say("  dry run ok; skipped: %s" % (o.get("skipped") or "none"))
    spec = p4(job, "change", "-o")
    spec = spec[:spec.index("\nDescription:")] + "\nDescription:\n\t%s\n\tPrepared by WorkBuddy for Hong. NOT submitted.\n" % (
        job.get("cl_desc") or "Material swap write-back %s" % job["map"].split("/")[-1])
    cl = re.search(r"Change (\d+)", p4(job, "change", "-i", inp=spec)).group(1)
    jsave(D(job, "writeback_cl.json"), {"cl": cl})
    say("  changelist %s" % cl)
    done = 0
    for i in range(0, len(srcs), a.batch):
        part = srcs[i:i + a.batch]
        o = ue("writeback_originals", {"proposal_path": fwd(lst), "only": part, "dry_run": False}, timeout=1500)
        for f in o.get("checked_out") or []:
            p4(job, "reopen", "-c", cl, f.replace("\\", "/"))
        if o.get("errors"):
            sys.exit("stopped at batch %d: %s (state: see p4 opened -c %s)" % (i // a.batch, o["errors"][:5], cl))
        done += len(o.get("done") or [])
        say("  written %d/%d" % (min(i + a.batch, len(srcs)), len(srcs)))
    op = p4(job, "opened", "-c", cl)
    say("write-back done: CL %s, %d files (%d edit, %d add), NOT submitted. Next: bpscan fixes, re-run audit." % (
        cl, len(op.strip().splitlines()), op.count(" - edit "), op.count(" - add ")))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("job")
    ap.add_argument("step")
    ap.add_argument("rest", nargs="*")
    ap.add_argument("--yes", action="store_true")
    ap.add_argument("--batch", type=int, default=10)
    a = ap.parse_args()
    if a.job == "ue":
        p = a.rest[0] if a.rest else "{}"
        say(json.dumps(ue(a.step, jload(p[1:]) if p.startswith("@") else json.loads(p)), indent=1)[:4000])
        return
    job = load_job(a.job)
    steps = {"status": step_status, "audit": step_audit, "collect": step_collect, "probe": step_probe,
             "propose": step_propose, "copies": step_copies, "review": step_review, "capture": step_capture,
             "consolidate": step_consolidate, "bpscan": step_bpscan, "writeback": step_writeback}
    if a.step not in steps:
        sys.exit("unknown step %s; one of %s" % (a.step, ", ".join(steps)))
    t = time.time()
    steps[a.step](job, a)
    say("(%s took %.0f s)" % (a.step, time.time() - t))


if __name__ == "__main__":
    main()
