"""Find and repair packed maps (SRO/MRO) whose red channel was shifted by a
blanket "R + k" edit (the 2026-10-16 TA lookdev change 248892 added +128,
turning already-packed props into solid metal).

    python sro_repair.py /Game/.../T_x_SRO [more ...]        # diagnose only
    python sro_repair.py --change 248892 --filter Props/KWC  # diagnose every _SRO/_MRO in a change
    python sro_repair.py /Game/.../T_x_SRO --apply           # also fix (p4 edit, no submit)

For each texture:
 1. read its P4 history (read-only p4 commands);
 2. `p4 print` older revisions into an UNTRACKED scratch folder
    /Game/Developers/<p4user>/_wb_probe_tmp/ (never added);
 3. in the open editor, export current + old pixels to PNG;
 4. find the newest older revision P with cur.R == clamp(P.R + k), G/B identical;
 5. verdict:
      DAMAGED  - the shift turned >1% of the pixels from non-metal (<180) into metal
                 (>=180). Fix = current G/B + P's R.
      OK       - the shift created no metal (R ~0 moved into the spec band = first
                 packing). Leave it.
      RESTORED - current pixels already equal an older revision (fixed locally).
      UNKNOWN  - no exact shift signature; look by hand (analyze_packed.py).
 6. --apply: reimport the fixed PNG in place keeping every texture setting,
    then verify the saved asset pixel-for-pixel.
 7. delete the scratch folder (in the editor) unless --keep-scratch.

Never submits, never p4-adds; refuses to apply if another user has the file open.
Fixed PNGs go to --fix-dir (default D:\\WorkFiles\\OG\\Textures\\KWC_Fixes).
"""
import argparse
import json
import os
import re
import stat
import subprocess
import sys
import tempfile

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "lib"))
import project_config as pc  # noqa: E402
import ue_run  # noqa: E402
from analyze_packed import bands, load, shift_signature  # noqa: E402

SCRATCH_NAME = "_wb_probe_tmp"
FILELOG_RE = re.compile(r"^\.\.\. #(\d+) change (\d+) (\S+) on (\S+) by ([^@\s]+)@\S+ "
                        r"\([^)]*\)\s*'(.*)'")


# ---------------------------------------------------------------- perforce (read-only + print)
class P4:
    def __init__(self, project):
        self.exe = pc.find_p4()
        if not self.exe:
            raise SystemExit("p4.exe not found")
        s = pc.p4_settings(project)
        self.user = s.get("UserName") or os.environ.get("P4USER", "")
        self.base = [self.exe]
        for flag, key in (("-p", "Port"), ("-u", "UserName"), ("-c", "Workspace")):
            if s.get(key):
                self.base += [flag, s[key]]

    def __call__(self, *args):
        r = subprocess.run(self.base + list(args), capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        return r.stdout or ""

    def depot(self, disk):
        m = re.search(r"^\.\.\. depotFile (\S+)", self("fstat", "-T", "depotFile", disk), re.M)
        return m.group(1) if m else None

    def history(self, depot):
        revs = []
        for line in self("filelog", "-m", "12", depot).splitlines():
            m = FILELOG_RE.match(line)
            if m:
                revs.append(dict(rev=int(m.group(1)), change=int(m.group(2)),
                                 action=m.group(3), date=m.group(4), user=m.group(5),
                                 desc=m.group(6)))
        return revs                                   # newest first

    def others_open(self, depot):
        out = []
        for line in self("opened", "-a", depot).splitlines():
            m = re.search(r" by ([^@\s]+)@", line)
            if m and m.group(1).lower() != self.user.lower():
                out.append(line.strip())
        return out

    def textures_in_change(self, change, filt):
        out = []
        for line in self("describe", "-s", str(change)).splitlines():
            m = re.match(r"^\.\.\. (//\S+?\.uasset)#\d+ (\w+)", line)
            if m and m.group(2) != "delete" and re.search(r"_(SRO|MRO)\.uasset$", m.group(1)) \
                    and (not filt or filt in m.group(1)):
                out.append(m.group(1))
        return out

    def where(self, depot):
        parts = self("where", depot).strip().split(" ")
        return parts[-1] if len(parts) >= 3 else None


# ---------------------------------------------------------------- helpers
def game_from_disk(project, disk):
    g = pc.disk_to_game(project, os.path.dirname(disk))
    return g + "/" + os.path.splitext(os.path.basename(disk))[0] if g else None


def verdict(cur, old_imgs):
    """old_imgs: [(rev_info, array)] newest first. Returns
    (verdict, rev_info, old_array, k, note).

    The shift is judged by what it did, not by what the old map looked like:
    pixels that were NOT metal (<180) before and ARE metal (>=180) now mean the
    edit turned non-metal surfaces into metal = DAMAGED. A shift that only moved
    R~0 into the spec band (first-time packing) creates no metal = OK."""
    for info, old in old_imgs:
        if old.shape != cur.shape:
            continue
        if not ((old[..., 1] == cur[..., 1]).all() and (old[..., 2] == cur[..., 2]).all()):
            continue
        k, exact = shift_signature(old, cur)
        if not exact or k == 0:
            continue
        r0, r1 = old[..., 0], cur[..., 0]
        newly_metal = float(((r0 < 180) & (r1 >= 180)).mean())
        studio = float((((r0 >= 115) & (r0 <= 140)) | (r0 >= 180)).mean())
        note = "%.1f%% of pixels became metal" % (newly_metal * 100)
        if newly_metal > 0.01:
            if studio < 0.95:
                note += "; rev #%d itself is not studio-banded (%.0f%% in bands) - restoring " \
                        "brings back the pre-change look, a proper repack is a separate job" \
                        % (info["rev"], studio * 100)
            return "DAMAGED", info, old, k, note
        return "OK", info, old, k, note
    for info, old in old_imgs:
        if old.shape == cur.shape and (old == cur).all():
            return "RESTORED", info, old, 0, ("current pixels == rev #%d and no shift found "
                                              "(already repaired, or never shifted)" % info["rev"])
    return "UNKNOWN", None, None, 0, "no older revision matches cur = clamp(old.R + k)"


def main():
    ap = argparse.ArgumentParser(description="diagnose / repair R+k damaged packed maps")
    ap.add_argument("textures", nargs="*", help="/Game/... texture asset paths")
    ap.add_argument("--change", type=int, help="take every _SRO/_MRO in this P4 change")
    ap.add_argument("--filter", default="", help="substring filter on depot paths (with --change)")
    ap.add_argument("--apply", action="store_true", help="fix DAMAGED ones (p4 edit, no submit)")
    ap.add_argument("--fix-dir", default=r"D:\WorkFiles\OG\Textures\KWC_Fixes")
    ap.add_argument("--keep-scratch", action="store_true")
    ap.add_argument("--max-old", type=int, default=4, help="older revisions to fetch per texture")
    ap.add_argument("--uproject", default=ue_run.DEFAULT_UPROJECT)
    a = ap.parse_args()

    project = pc.make_project(ue_run.unmsys(a.uproject))
    if not project.ok:
        raise SystemExit("; ".join(project.problems))
    p4 = P4(project)
    textures = [ue_run.unmsys(t).split(".")[0] for t in a.textures]
    if a.change:
        for d in p4.textures_in_change(a.change, a.filter):
            local = p4.where(d)
            g = game_from_disk(project, local) if local else None
            if g:
                textures.append(g)
    if not textures:
        raise SystemExit("nothing to check")
    scratch_game = "/Game/Developers/%s/%s" % (p4.user, SCRATCH_NAME)
    scratch_disk = pc.game_to_disk(project, scratch_game)
    work = tempfile.mkdtemp(prefix="og_sro_repair_")
    os.makedirs(a.fix_dir, exist_ok=True)
    report = []
    try:
        # 1-2: history + stage old revisions
        jobs = []
        for tex in textures:
            name = tex.rsplit("/", 1)[1]
            disk = pc.game_to_disk(project, tex) + ".uasset"
            depot = p4.depot(disk)
            job = dict(texture=tex, name=name, disk=disk, depot=depot, old=[])
            if not depot:
                job["verdict"] = "NOT IN P4"
                jobs.append(job)
                continue
            hist = p4.history(depot)
            job["head"] = hist[0] if hist else None
            for h in hist[1:]:
                if h["action"] in ("delete", "move/delete") or len(job["old"]) >= a.max_old:
                    continue
                d = os.path.join(scratch_disk, "%s_r%d" % (name, h["rev"]))
                os.makedirs(d, exist_ok=True)
                f = os.path.join(d, name + ".uasset")
                if os.path.exists(f):
                    os.chmod(f, stat.S_IWRITE | stat.S_IREAD)
                p4("print", "-q", "-o", f, "%s#%d" % (depot, h["rev"]))
                if os.path.isfile(f):
                    os.chmod(f, stat.S_IWRITE | stat.S_IREAD)
                    job["old"].append(h)
            jobs.append(job)

        # 3: export everything in one editor call
        live = [j["texture"] for j in jobs if j.get("depot")]
        s = ue_run.run("probe_assets", {"assets": live, "folder": scratch_game,
                                        "out_dir": work}, a.uproject)
        png = {it["asset"].split(".")[0]: it.get("exported") for it in s.get("items", [])}

        # 4-5: verdicts + fixed PNGs
        for j in jobs:
            if j.get("verdict"):
                report.append(j)
                continue
            cur_png = png.get(j["texture"])
            if not cur_png or not os.path.isfile(cur_png):
                j["verdict"] = "EXPORT FAILED"
                report.append(j)
                continue
            cur = load(cur_png)
            olds = []
            for h in j["old"]:
                p = png.get("%s/%s_r%d/%s" % (scratch_game, j["name"], h["rev"], j["name"]))
                if p and os.path.isfile(p):
                    olds.append((h, load(p)))
            v, info, old, k, note = verdict(cur, olds)
            j.update(verdict=v, note=note, size=[cur.shape[1], cur.shape[0]],
                     now=bands(cur[..., 0]))
            if info:
                j.update(source_rev=info["rev"], source_by=info["user"], shift_k=k,
                         before=bands(old[..., 0]))
            if v == "DAMAGED":
                fixed = cur.copy()
                fixed[..., 0] = old[..., 0]
                fp = os.path.join(a.fix_dir, j["name"] + ".png")
                Image.fromarray(fixed.astype(np.uint8), "RGB").save(fp)
                j["fixed_png"] = fp
                j["_fixed"] = fixed
            report.append(j)

        # 6: apply
        if a.apply:
            for j in report:
                if j.get("verdict") != "DAMAGED":
                    continue
                others = p4.others_open(j["depot"])
                if others:
                    j["applied"] = "SKIPPED - open by someone else: %s" % "; ".join(others)
                    continue
                r = ue_run.run("fix_texture_pixels", {"texture": j["texture"],
                                                      "source": j["fixed_png"],
                                                      "dry_run": False, "out_dir": work},
                               a.uproject)
                ok = r.get("ok")
                ex = r.get("exported")
                same = bool(ex and os.path.isfile(ex) and (load(ex) == j["_fixed"]).all())
                j["applied"] = "OK, pixel-verified" if ok and same else \
                    "FAILED: %s" % "; ".join(r.get("lines", [])[-3:])
                if r.get("unexpected_add"):
                    j["applied"] += " | WARNING unexpected p4 add: %s" % r["unexpected_add"]
    finally:
        if not a.keep_scratch:
            try:
                c = ue_run.run("delete_scratch", {"folder": scratch_game}, a.uproject)
                print("scratch:", "; ".join(c.get("lines", [])))
            except SystemExit as e:
                print("scratch NOT cleaned (%s) - delete %s in the editor" % (e, scratch_game))

    for j in report:
        j.pop("_fixed", None)
        j.pop("old", None)
        print("%-9s %s" % (j.get("verdict"), j["texture"]))
        for key in ("note", "size", "now", "before", "source_rev", "source_by", "shift_k",
                    "fixed_png", "applied"):
            if key in j:
                print("            %-10s %s" % (key, j[key]))
    with open(os.path.join(work, "report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=1, default=str)
    print("report:", os.path.join(work, "report.json"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
