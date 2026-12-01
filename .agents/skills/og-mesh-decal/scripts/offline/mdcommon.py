"""Shared helpers for the og-mesh-decal offline scripts.
WORK  = job work dir (all data: survey.json, tex_png/, fit_96/, atlas/, gym/ ...) - env MD_WORK, else cwd.
JOB   = <WORK>/job.json (see job_template.json)."""
import json
import os
import re

SCRIPTS = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(os.path.dirname(SCRIPTS))
LIBS = os.path.join(SKILL, "_libs")              # cv2 + mapbox_earcut (md.py setup)
WORK = os.path.abspath(os.environ.get("MD_WORK") or os.getcwd())


def job():
    p = os.path.join(WORK, "job.json")
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {}


def J(name):
    return json.load(open(os.path.join(WORK, name), encoding="utf-8"))


def pick_fit(name, budget=None, big_budget=None):
    """fitted outline for one decal MI: the small-budget fit unless it overshot (complex outline) -> large budget."""
    j = job()
    b = budget or j.get("tri_budget", 96)
    bb = big_budget or j.get("tri_budget_big", 400)
    small = os.path.join(WORK, "fit_%d" % b, name + ".json")
    big = os.path.join(WORK, "fit_%d" % bb, name + ".json")
    if os.path.exists(small):
        d = json.load(open(small))
        if len(d["faces"]) <= b * 1.1 or not os.path.exists(big):
            return d
    return json.load(open(big))


def short_name(mi):
    """MI_Common_Decal_WellLid_04 -> WellLid_04, MI_SampleScene_Decal__Decal_LeakD -> LeakD, MI_Common_Decal_03 -> Common_03."""
    n = mi[3:] if mi.startswith("MI_") else mi
    for p in ("SampleScene_Decal__Decal_", "SampleScene_Decal_", "Common_Decal_", "Decal_"):
        if n.startswith(p):
            n = n[len(p):]
            break
    if re.fullmatch(r"\d+", n):
        n = "Common_" + n
    return n


class Page:
    """MaxRects page (best short side fit), no rotation. Same packer as og-type-c-atlas."""

    def __init__(self, pid, size, free=None):
        self.id, self.size = pid, size
        self.free = free if free is not None else [[0, 0, size, size]]

    def insert(self, w, h):
        best = None
        for x, y, fw, fh in self.free:
            if w <= fw and h <= fh:
                score = (min(fw - w, fh - h), max(fw - w, fh - h))
                if best is None or score < best[0]:
                    best = (score, x, y)
        if best is None:
            return None
        x, y = best[1], best[2]
        self._split([x, y, w, h])
        return [x, y, w, h]

    def _split(self, r):
        x, y, w, h = r
        nf = []
        for f in self.free:
            fx, fy, fw, fh = f
            if x >= fx + fw or x + w <= fx or y >= fy + fh or y + h <= fy:
                nf.append(f)
                continue
            if x > fx:
                nf.append([fx, fy, x - fx, fh])
            if x + w < fx + fw:
                nf.append([x + w, fy, fx + fw - x - w, fh])
            if y > fy:
                nf.append([fx, fy, fw, y - fy])
            if y + h < fy + fh:
                nf.append([fx, y + h, fw, fy + fh - y - h])
        nf = [a for i, a in enumerate(nf) if a[2] > 0 and a[3] > 0 and not any(
            j != i and b[0] <= a[0] and b[1] <= a[1] and b[0] + b[2] >= a[0] + a[2] and b[1] + b[3] >= a[1] + a[3]
            and (b != a or j < i) for j, b in enumerate(nf))]
        self.free = nf
