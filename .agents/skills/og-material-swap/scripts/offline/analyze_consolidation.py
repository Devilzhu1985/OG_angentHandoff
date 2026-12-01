"""Offline: which of the converted emissive MIs can be consolidated.

"Solid colour" = converted MI with no texture at all (only colours + category).
Two MIs are merge-able when, on M_Emissive_Lit_Simple:
  - same EmissiveSwitch, and
  - absolute emissive luminance within +-0.5 EV
        L = lerp(cat_min, cat_max, I) * luminance(Emissive Color)   (MPC_Global values)
  - emissive colour chroma within dE 10 (CIE76 on the colour normalised to max=1)
  - base tint within dE 10 (normalised) and its luminance within +-0.5 EV
Representative per cluster: an EXISTING approved Lit_Simple MI if one matches
(material-count rule: reuse first), else the most-used member.

Writes atrium/report/consolidation_atrium.csv + prints a summary.
"""
import collections as C
import csv
import json
import math
import os

HERE = os.environ.get("OG_SWAP_WORK") or os.getcwd()   # job folder; contains atrium/-style subfolder
SUB = os.environ.get("OG_SWAP_SUB", "atrium")
A = os.path.join(HERE, SUB)
P = json.load(open(os.path.join(A, "convert_proposal.json")))
FAM = json.load(open(os.path.join(A, "litsimple_family.json"), encoding="utf-8"))["mis"]
USERS = json.load(open(os.path.join(A, "src_users.json"), encoding="utf-8"))["items"]
LAY = json.load(open(os.path.join(A, "review_layout.json")))

MPC = {1: (0.16, 0.48), 2: (12.73, 14.32), 3: (25.46, 27.06), 4: (47.43, 54.11), 5: (81.49, 98.68),
       6: (22.28, 47.75), 7: (63.66, 127.32), 8: (133.69, 716.2), 9: (445.63, 1527.89), 10: (1629.75, 7639.44)}
W = (0.2126, 0.7152, 0.0722)
EV_TOL, DE_TOL = 0.5, 10.0


def short(p):
    return (p or "").split(".")[0].rsplit("/", 1)[-1]


def lum(c):
    return sum(w * x for w, x in zip(W, c[:3]))


def lab(c):
    m = max(c[:3]) or 1.0
    r, g, b = [x / m for x in c[:3]]
    X = (0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047
    Y = 0.2126 * r + 0.7152 * g + 0.0722 * b
    Z = (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883
    f = lambda t: t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116
    return (116 * f(Y) - 16, 500 * (f(X) - f(Y)), 200 * (f(Y) - f(Z)))


def de(a, b):
    return math.dist(lab(a), lab(b))


def emis_lum(cat, I, col):
    if cat == 0:
        return I * lum(col)               # custom: intensity is the value
    lo, hi = MPC.get(int(cat), (1, 1))
    return (lo + (hi - lo) * I) * lum(col)


def ev(a, b):
    return abs(math.log2((a + 1e-6) / (b + 1e-6)))


def sig(scal, vec, tex):
    return {"cat": float(scal.get("EmissiveCategory", 0.0)), "I": float(scal.get("EmissiveIntensity", 1.0)),
            "sw": float(scal.get("EmissiveSwitch", 1.0)),
            "ecol": (vec.get("Emissive Color") or [1, 1, 1, 1])[:3],
            "tint": (vec.get("BaseColorTint") or [1, 1, 1, 1])[:3],
            "rough": (vec.get("Roughness Control") or [0.008, 1, 1, 0])[:2],
            "solid": not any(v for v in tex.values())}


def same(a, b):
    if a["sw"] != b["sw"]:
        return False
    if a["sw"] == 0:                      # both off -> only the lit look matters
        return de(a["tint"], b["tint"]) < DE_TOL and ev(lum(a["tint"]), lum(b["tint"])) < EV_TOL
    return (ev(emis_lum(a["cat"], a["I"], a["ecol"]), emis_lum(b["cat"], b["I"], b["ecol"])) < EV_TOL
            and de(a["ecol"], b["ecol"]) < DE_TOL
            and de(a["tint"], b["tint"]) < DE_TOL
            and ev(lum(a["tint"]), lum(b["tint"])) < EV_TOL)


# ---- converted MIs ----
place = C.Counter()
for it in LAY:
    for mp in it["mats"]:
        if mp:
            place[mp.split(".")[0]] += it["count"]
conv = []
for p in P:
    s = sig(p["scalars"], p["vectors"], p["textures"])
    u = USERS.get(p["src"], {})
    conv.append(dict(s, src=p["src"], name=short(p["src"]), old_root=p["old_root"], flags=p["flags"],
                     placed_atrium=place.get(p["src"], 0), refs_total=u.get("n_refs", 0),
                     via_mesh=len(u.get("mesh_slot", [])), via_actor=len(u.get("actor", [])) + u.get("actor_more", 0),
                     via_bp=len(u.get("bp", [])), child_mis=len(u.get("child_mi", []))))
solid = [c for c in conv if c["solid"]]

# ---- existing approved, textureless Lit_Simple MIs (reuse candidates) ----
exist = []
for k, v in FAM.items():
    if v["parent"] and "M_Emissive_Lit_Simple" not in v["parent"]:
        continue                          # only direct children: clean signatures
    s = sig(v["scalars"], v["vectors"], v["textures"])
    if s["solid"]:
        exist.append(dict(s, src=k, name=short(k), refs_total=v["n_refs"]))

# ---- greedy clustering: most used first ----
solid.sort(key=lambda c: (-c["placed_atrium"], c["name"]))
clusters = []
for c in solid:
    for cl in clusters:
        if all(same(c, m) for m in cl["members"]):
            cl["members"].append(c)
            break
    else:
        clusters.append({"members": [c]})
for cl in clusters:
    ref = cl["members"][0]
    match = [e for e in exist if all(same(e, m) for m in cl["members"])]
    match.sort(key=lambda e: -e["refs_total"])
    cl["reuse"] = match[0] if match else None
    cl["keep"] = cl["reuse"]["name"] if match else ref["name"]

rows = []
for i, cl in enumerate(sorted(clusters, key=lambda c: -len(c["members"])), 1):
    for m in cl["members"]:
        rows.append({"cluster": "C%02d" % i, "cluster_size": len(cl["members"]),
                     "target": cl["keep"] + (" (existing approved)" if cl["reuse"] else " (keep one copy)"),
                     "mi": m["name"], "old_root": m["old_root"], "cat": int(m["cat"]), "I": m["I"], "switch": m["sw"],
                     "emissive_color": [round(x, 3) for x in m["ecol"]], "tint": [round(x, 3) for x in m["tint"]],
                     "emissive_lum": round(emis_lum(m["cat"], m["I"], m["ecol"]), 3),
                     "placed_in_atrium": m["placed_atrium"], "refs_total": m["refs_total"],
                     "via_mesh_default": m["via_mesh"], "via_actor_override": m["via_actor"], "via_bp": m["via_bp"],
                     "child_mis": m["child_mis"], "flags": ";".join(m["flags"]), "src": m["src"]})
out = os.path.join(A, "report", "consolidation_atrium.csv")
with open(out, "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
    w.writeheader()
    w.writerows(rows)

multi = [c for c in clusters if len(c["members"]) > 1 or c["reuse"]]
saved = sum(len(c["members"]) - (0 if c["reuse"] else 1) for c in multi)
print("converted MIs: %d, solid colour (no textures): %d, textured: %d" % (len(conv), len(solid), len(conv) - len(solid)))
print("existing approved textureless Lit_Simple MIs: %d" % len(exist))
print("clusters: %d  -> merge-able clusters: %d, MIs removable: %d" % (len(clusters), len(multi), saved))
for i, cl in enumerate(sorted(clusters, key=lambda c: -len(c["members"])), 1):
    ms = cl["members"]
    print("C%02d n=%d -> %-44s | %s" % (i, len(ms), cl["keep"] + (" [EXISTING]" if cl["reuse"] else ""),
                                       ", ".join("%s(cat%d I%g sw%g, x%d)" % (m["name"], m["cat"], m["I"], m["sw"], m["placed_atrium"]) for m in ms)))
print("textured (not merged here):", sorted(c["name"] for c in conv if not c["solid"]))
