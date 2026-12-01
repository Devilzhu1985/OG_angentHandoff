"""Offline: classify every rendered object collected from LI_LA_KWC_Atrium_01
(objects.json from collect_objects.py) into emissive / not, group it, and dedupe
into unique (mesh + materials) combos for the review map.

    python classify_emissive_objects.py   -> atrium/report/emissive_objects*.csv
                                          -> atrium/review_layout.json
"""
import collections as C
import csv
import json
import os

HERE = os.environ.get("OG_SWAP_WORK") or os.getcwd()   # job folder; contains atrium/-style subfolder
SUB = os.environ.get("OG_SWAP_SUB", "atrium")
D = json.load(open(os.path.join(HERE, SUB, "objects.json"), encoding="utf-8"))
MATS, ROOTS, OBJS = D["materials"], D["roots"], D["objects"]
ALLOWED = "/Game/OG2/IMMOArts/Materials/"
OUT = os.path.join(HERE, SUB, "report")
os.makedirs(OUT, exist_ok=True)


def short(p):
    return (p or "").split(".")[0].rsplit("/", 1)[-1]


def black(c):
    return not c or max(c[:3]) <= 1e-4


def tex(v):
    return short(v) if isinstance(v, str) else ""


GROUP_NAME = {
    "A": "A old M_EV_Scene_Emissive -> M_Emissive_Lit_Simple (your CL)",
    "B": "B other opaque emissive master -> M_Emissive_Lit_Simple",
    "C": "C masked/decal/translucent emissive - no allowed target yet",
    "D": "D window / interior system",
    "OK": "OK already on approved master",
    "OKW": "OK approved fake-interior window (M_Window_FakeInterior)",
    "OFF": "OFF on approved emissive master but emission switched off (not glowing)",
    "OK!": "OK approved master but extreme category (9-10)",
    "V": "V vehicle/character (out of scope)",
    "X": "X check: emissive pin connected, unknown",
}


def classify(mp):
    """-> (emissive True/False/None, group, note) for one material."""
    m = MATS.get(mp)
    if not m or not m.get("root"):
        return False, None, "no root"
    r = ROOTS.get(m["root"], {})
    rn = short(m["root"])
    v = m.get("vals") or {}
    blend = str(r.get("blend_mode", ""))
    dom = str(r.get("material_domain", ""))
    unlit = "UNLIT" in str(r.get("shading_model", ""))
    opaque = "OPAQUE" in blend and "SURFACE" in dom
    allowed = m["root"].startswith(ALLOWED)

    if allowed:
        if rn in ("M_Emissive_Lit_Simple", "M_EV_Emissive_Unlit", "M_EV_TV_Emissive_Unlit"):
            on = v.get("EmissiveSwitch", 1.0) > 0 and not black(v.get("Emissive Color", [1, 1, 1]))
            cat = v.get("EmissiveCategory", 0)
            g = "OK!" if cat >= 9 else "OK"
            return (True, g, "cat %g I %.3g sw %g" % (cat, v.get("EmissiveIntensity", 1), v.get("EmissiveSwitch", 1))) if on \
                else (True, "OFF", "on emissive master, EmissiveSwitch 0")
        if rn == "M_Window_FakeInterior":
            return True, "OKW", "approved fake-interior window"
        if "/VFX/" in m["root"]:
            return False, None, "VFX"
        return False, None, ""

    # ---- legacy / third-party masters ----
    if rn in ("M_EV_Scene_Emissive", "M_EV_Scene_Emissive1"):
        mask = tex(v.get("EmissiveMask"))
        if mask in ("", "T_Simple_E") or black(v.get("EmissiveColor")):
            return False, None, "emissive master used as normal material (black mask)"
        b = v.get("EmissiveBrightness", 1.0)
        return True, "A", "b %g%s" % (b, " OFF" if b == 0 or v.get("TurnOffLight", 0) >= 1 else "")
    if rn.startswith("M_EV_Scene_Basic_Cutout"):
        mask = tex(v.get("EmissiveMask"))
        on = mask and mask not in ("T_Simple_E",) and v.get("EmissiveBrightness", 1) > 0 \
            and not black(v.get("EmissiveColor"))
        return (True, "C", "masked cutout, mask %s b %g" % (mask, v.get("EmissiveBrightness", 1))) if on else (False, None, "")
    if rn == "M_EV_Scene_Decal_Emissive":
        return True, "C", "emissive decal b %g" % v.get("EmissiveBrightness", 1)
    if rn == "M_EV_PuddleDecal":
        return (True, "C", "puddle decal power %g" % v.get("Emissive Power", 0)) if v.get("Emissive Power", 0) > 0 else (False, None, "")
    if rn in ("M_Env_Base", "M_Env_Glass_S", "M_Decal_CNR", "M_DBufferDecal_CNR", "M_Env_Building", "M_Env_BuildingMod"):
        if v.get("UseEmissive"):
            return True, ("B" if opaque else "C"), "PW UseEmissive cat %g I %g" % (v.get("EmissiveCatagory", 0), v.get("EmissiveIntensity", 0))
        return False, None, ""
    if rn == "M_NightBuilding":
        return (True, "D", "night building windows") if v.get("Light Emissive", 1) > 0 else (False, None, "")
    if rn in ("M_EV_Scene_Glass", "M_EV_Scene_Glass_Wet"):
        on = v.get("Emissivve", 0) > 0 and not black(v.get("Emissivve Color"))
        return (True, "C", "glass emissive") if on else (False, None, "")
    if rn == "M_Master_Mat":
        return (True, "B" if opaque else "C", "Emissive switch") if v.get("Emissive") else (False, None, "")
    if rn.startswith("m_BaseMaterial_"):
        return (True, "B" if opaque else "C", "TTP Emissive switch") if v.get("Emissive") and not black(v.get("Emissive Color")) else (False, None, "")
    if rn == "M_Env_Master_Opaque":
        return (True, "B", "Lucid Use Emissive") if v.get("Use Emissive") else (False, None, "")
    if rn == "MM_Basic_Rain":
        t = tex(v.get("Emissive"))
        return (True, "B", "Neon_Streets emissive %s" % t) if t and t != "TT_Default_Emissive" and v.get("Emissive Intensity", 1) > 0 else (False, None, "")
    if rn == "KB3D_Master_Standard":
        t = tex(v.get("emissive"))
        return (True, "B", "KB3D emissive %s" % t) if t and t != "kb3d_master_emissive" and v.get("emissive_mult", 1) > 0 else (False, None, "")
    if rn == "LDtemp_M_EmissiveMaster":
        return True, "B", "LD temp emissive x%g" % v.get("EmissiveMultiplier", 1)
    if rn == "M_PureEmissive":
        return True, "B", "dev pure emissive %g" % v.get("Emissive", 0)
    if rn == "M_Glow":
        return True, "B", "Dynomega glow boost %g" % v.get("Emissive Boost", 0)
    if rn.startswith("M_Veh_") or rn == "M_CarPaint_Master" or rn.startswith("M_Char"):
        on = (rn == "M_Veh_Light") or not black(v.get("EmissionColor"))
        return (True, "V", "vehicle/char") if on else (False, None, "")
    if unlit and "SURFACE" in dom:
        return True, "B" if opaque else "C", "unlit (self-lit)"
    if r.get("emissive_pin"):
        if rn in ("M_TrajectoryVisual", "M_BallHit_Decal", "M_PuttingTrajectorySpline", "M_TrajectorySpline"):
            return False, None, "golf gameplay"
        return None, "X", "emissive pin connected, no rule"
    return False, None, ""


def real(mp):
    """MaterialInstanceDynamic (construction-script) -> its parent asset."""
    m = MATS.get(mp)
    if m and m["class"] == "MaterialInstanceDynamic" and m["chain"]:
        return m["chain"][0]
    return mp


def disp(mp):
    m = MATS.get(mp)
    if m and m["class"] == "MaterialInstanceDynamic":
        return "MID(%s)" % short(m["chain"][0] if m["chain"] else "?")
    return short(mp)


# make sure every MID parent exists as a material entry (inherits the MID's resolved values)
for mp, m in list(MATS.items()):
    if m["class"] == "MaterialInstanceDynamic" and m["chain"] and m["chain"][0] not in MATS:
        MATS[m["chain"][0]] = dict(m, **{"class": "MaterialInstanceConstant", "chain": m["chain"][1:],
                                       "from_mid": True})

mat_cls = {mp: classify(mp) for mp in MATS}

# ---- spatial sanity: nested-LI objects must sit near the Atrium itself ----
ANCHOR = os.environ.get("OG_SWAP_ANCHOR", "LI_LA_KWC_Atrium_01")   # level whose bounds limit nested-LI objects ("" = off)
atr = [o["loc"] for o in OBJS if ANCHOR and o["world"].endswith(ANCHOR)]
if atr:
    lo = [min(p[i] for p in atr) - 5000 for i in range(3)]
    hi = [max(p[i] for p in atr) + 5000 for i in range(3)]
    inside = lambda p: all(lo[i] <= p[i] <= hi[i] for i in range(3))
else:
    inside = lambda p: True

rows, outside = [], 0
for o in OBJS:
    if not inside(o["loc"]):
        outside += 1
        continue
    o = dict(o, mats_disp=[disp(m) if m else None for m in (o.get("mats") or [])],
             mats=[real(m) if m else None for m in (o.get("mats") or [])])
    slots = []
    for i, mp in enumerate(o["mats"]):
        if not mp:
            continue
        e, g, note = mat_cls.get(mp, (False, None, ""))
        if e is None or e:
            slots.append((i, mp, g, note))
    if not slots:
        continue
    order = "A B C D X V OK! OK OKW OFF".split()
    grp = sorted({s[2] for s in slots}, key=lambda g: order.index(g))[0]
    rows.append(dict(o, emissive_slots=slots, group=grp))

# ---- dedupe into unique combos ----
uniq = C.OrderedDict()
for r in rows:
    key = (r.get("mesh") or ("DECAL:" + str(r.get("decal_size"))), tuple(r.get("mats") or []))
    u = uniq.get(key)
    n = r.get("n_inst", 1) if r["comp_class"].endswith("InstancedStaticMeshComponent") else 1
    if not u:
        uniq[key] = u = {"group": r["group"], "mesh": r.get("mesh"), "comp_class": r["comp_class"],
                         "decal_size": r.get("decal_size"), "mats": list(r.get("mats") or []),
                         "emissive_slots": r["emissive_slots"], "count": 0, "actors": [],
                         "worlds": C.Counter()}
    u["count"] += n
    u["worlds"][short(r["world"])] += n
    if len(u["actors"]) < 5:
        u["actors"].append("%s (%s) @%s" % (r["actor"], short(r["world"]), r["loc"]))

order = "A B C D X V OK! OK OKW OFF".split()
U = sorted(uniq.values(), key=lambda u: (order.index(u["group"]), short(u["mesh"]) if u["mesh"] else "~"))

# ---- CSVs ----
with open(os.path.join(OUT, "emissive_objects_v2.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["id", "group", "group_desc", "object (mesh / decal)", "component", "count_in_map", "emissive_slots",
                "emissive_material(s)", "old_root(s)", "note", "all_slot_materials", "worlds", "example_actors"])
    for i, u in enumerate(U, 1):
        u["id"] = "E%03d" % i
        w.writerow([u["id"], u["group"], GROUP_NAME[u["group"]],
                    short(u["mesh"]) if u["mesh"] else "Decal %s" % u["decal_size"], u["comp_class"], u["count"],
                    ",".join(str(s[0]) for s in u["emissive_slots"]),
                    " | ".join(short(s[1]) for s in u["emissive_slots"]),
                    " | ".join(sorted({short(MATS[s[1]]["root"]) for s in u["emissive_slots"]})),
                    " | ".join(sorted({s[3] for s in u["emissive_slots"] if s[3]})),
                    " | ".join(short(m) for m in u["mats"]),
                    "; ".join("%s x%d" % kv for kv in u["worlds"].most_common()),
                    " ; ".join(u["actors"])])
with open(os.path.join(OUT, "emissive_object_placements_v2.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["group", "world", "actor", "actor_class", "component", "mesh", "n_inst", "location",
                "emissive_materials", "actor_path"])
    for r in rows:
        w.writerow([r["group"], short(r["world"]), r["actor"], r["actor_class"], r["comp"], short(r.get("mesh")),
                    r.get("n_inst", ""), r["loc"], " | ".join(short(s[1]) for s in r["emissive_slots"]), r["actor_path"]])

# ---- layout for the review map ----
# convert proposal: src package -> copy object path
CONV = {}
_pp = os.path.join(HERE, SUB, "convert_proposal.json")
if os.path.exists(_pp):
    for p in json.load(open(_pp)):
        CONV[p["src"]] = p
SKIP_IN_MAP = ("OKW", "OFF")


def conv_info(mats):
    out, info = [], []
    for mp in mats:
        p = CONV.get((mp or "").split(".")[0])
        if p:
            k = CONV.get(p.get("merged_into") or "") or p
            out.append(k["dst"] + "." + k["dst"].rsplit("/", 1)[-1])
            info.append({"slot_mi": short(mp), "cat": p["category"], "I": p["intensity"],
                         "switch": p["scalars"].get("EmissiveSwitch", 1), "old": p["old"],
                         "flags": p["flags"], "notes": p["notes"],
                         "merged_into": short(p["merged_into"]) if p.get("merged_into") else None,
                         "keep_cat": k["category"], "keep_I": k["intensity"]})
        else:
            out.append(mp)
    return (out, info) if info else (None, None)


layout = [{"id": u["id"], "group": u["group"], "group_desc": GROUP_NAME[u["group"]], "mesh": u["mesh"],
           "decal_size": u["decal_size"], "comp_class": u["comp_class"], "mats": u["mats"],
           "emissive": [short(s[1]) for s in u["emissive_slots"]],
           "note": " | ".join(sorted({s[3] for s in u["emissive_slots"] if s[3]})), "count": u["count"]}
          for u in U if u["group"] not in SKIP_IN_MAP]
for it in layout:
    it["mats_conv"], it["conv_info"] = conv_info(it["mats"])
json.dump(layout, open(os.path.join(HERE, SUB, "review_layout.json"), "w"), indent=1)

print("objects outside Atrium bounds skipped:", outside)
print("emissive placements:", len(rows), " unique combos:", len(U))
print("placements by group:", C.Counter(r["group"] for r in rows))
print("unique by group    :", C.Counter(u["group"] for u in U))
print("unknown (X) roots  :", sorted({short(MATS[s[1]]["root"]) for u in U if u["group"] == "X" for s in u["emissive_slots"]}))
