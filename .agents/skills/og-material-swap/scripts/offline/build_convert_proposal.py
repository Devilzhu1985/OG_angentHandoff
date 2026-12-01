"""Offline: build the per-MI conversion proposal for the Atrium review copies.

Inputs : atrium/convert_state.json (own overrides of every MI + chain parents)
         atrium/em_roots.json      (old master parameter defaults)
         atrium/review_layout.json (which mesh each MI is shown on)
Output : atrium/convert_proposal.json + atrium/report/convert_proposal_atrium.csv

Decisions (Hong, 2026-11-18 "按默认"): category by light type only; Perlin masks
dropped + flagged; extreme brightness -> type category + flagged; group C skipped;
OK! (cat 10) only flagged; auto A/B report on.
"""
import csv
import json
import os
import re

HERE = os.environ.get("OG_SWAP_WORK") or os.getcwd()   # job folder; contains atrium/-style subfolder
SUB = os.environ.get("OG_SWAP_SUB", "atrium")
A = os.path.join(HERE, SUB)
ST = json.load(open(os.path.join(A, "convert_state.json"), encoding="utf-8"))["items"]
RD = json.load(open(os.path.join(A, "em_roots.json"), encoding="utf-8"))["mats"]
LAY = json.load(open(os.path.join(A, "review_layout.json"), encoding="utf-8"))

NEW = "/Game/OG2/IMMOArts/Materials/02_MasterMaterials/M_Emissive_Lit_Simple.M_Emissive_Lit_Simple"
COPY_ROOT = os.environ.get("OG_SWAP_COPY_ROOT", "/Game/Developers/hongczhu/EmissiveSwap_Atrium/Copies").rstrip("/")
SRO = "Surface map(R: Spec & Metalness ;G: Roughness ; B: AO)"
A_ROOTS = ("M_EV_Scene_Emissive", "M_EV_Scene_Emissive1")
B_ROOTS = ("LDtemp_M_EmissiveMaster", "m_EmissiveLight_01_01", "M_PureEmissive", "M_Glow", "M_Env_Base")
JUNK = ("T_skin_H", "T_Simple_D", "T_Simple_E", "T_Simple_N", "T_Simple_M", "DefaultOpacity")
PERLIN = ("T_Perlin_Noise_M",)
CAT = {0: "Custom", 1: "Candle/Match", 2: "40W Incandescent", 3: "60W Inc / 9W LED", 4: "100W Inc / 15W LED",
       5: "4ft Fluorescent", 6: "Car Low Beam", 7: "Car High Beam / LED", 8: "LED Street Light",
       9: "Industrial High-Bay", 10: "Stadium Floodlight"}
RULES = [  # (regex, category, intensity or None=sign formula, rule id)
    (r"FloodLight|Floodlight", 9, 1.0, "floodlight"),
    (r"StopLight|TrafficLight", 3, 1.0, "traffic"),
    (r"StreetLamp|WharfLight|LightPole", 8, 1.0, "streetlamp"),
    (r"Subway|Tunnel|Fluoresc|Tube|Ceiling", 5, 1.0, "tube"),
    (r"IndustrialLighting|ReflectorLamp", 2, 1.0, "industrial"),
    (r"Bulb|Lamp|Lantern|lamp", 7, 1.0, "bulb"),
    (r"Screen|Monitor|TV|LCD|Vending|Kiosk|Paykiosk", 2, 1.0, "screen"),
    (r"FakeInterior|FakeWindow|WinLight|Window|Glass|shopfront|Shopfront", 2, 1.0, "window"),
    (r"Signboard_Light|Sign_Light|_Light_\d|Light_\d|MI_Light|Light\b|_Light|Light$", 2, 1.0, "light_sign"),
    (r"Sign|Plate|Notice|Board|Neon|Adv|Banner|Entrance", 1, None, "sign"),
]


def short(p):
    return (p or "").split(".")[0].rsplit("/", 1)[-1]


def pkg(p):
    return (p or "").split(".")[0]


def rootname(v):
    return short(v["chain"][-1]) if v.get("chain") else ""


def effective(mi):
    """per kind: master defaults <- overrides from the top-most parent MI down to `mi`.
    Kinds are kept apart because names collide (old master has BaseColor vector AND texture)."""
    v = ST[mi]
    root = pkg(v["chain"][-1])
    d = RD.get(root, {})
    eff = {"s": dict(d.get("scalars") or {}), "v": dict(d.get("vectors") or {}),
           "t": dict(d.get("textures") or {}), "w": dict(d.get("switches") or {})}
    chain = [ST.get(pkg(c)) for c in reversed(v["chain"][:-1])] + [v]
    for pv in chain:
        if pv:
            eff["s"].update(pv.get("scalars") or {})
            eff["v"].update(pv.get("vectors") or {})
            eff["t"].update(pv.get("textures") or {})
            eff["w"].update(pv.get("static_switches") or {})
    return eff


_ovp = os.path.join(A, "brightness_overrides.json")
OVR = {k: v for k, v in json.load(open(_ovp, encoding="utf-8")).items() if not k.startswith("_")} if os.path.exists(_ovp) else {}

meshes = {}
for it in LAY:
    for mp in it["mats"]:
        if mp:
            meshes.setdefault(pkg(mp), []).append(short(it.get("mesh")))


def category(mi, name_only=False):
    name = short(mi)
    for hay in ([name] if name_only else [name, mi] + meshes.get(mi, [])):
        for rx, cat, inten, rid in RULES:
            if re.search(rx, hay or ""):
                return cat, inten, rid, hay
    return 2, 1.0, "default", "-"


todo = sorted(k for k, v in ST.items() if rootname(v) in A_ROOTS + B_ROOTS)
todo_set = set(todo)
props, rows = [], []
for mi in todo:
    v = ST[mi]
    rn = rootname(v)
    e = effective(mi)
    S, V, T, flags, notes = {}, {}, {}, [], []
    tex = lambda k: short(e["t"].get(k)) if e["t"].get(k) else ""
    cat, inten, rid, why = category(mi, name_only=rn in B_ROOTS)

    if rn in A_ROOTS:
        b = float(e["s"].get("EmissiveBrightness", 1.0))
        if inten is None:
            inten = max(1.0, min(10.0, round(5.0 * b, 2)))
        off = b == 0 or float(e["s"].get("TurnOffLight", 0)) >= 1 or short(mi).endswith("_Off")
        ecol = e["v"].get("EmissiveColor") or [1, 1, 1, 0]
        em, bc, nm, mro = tex("EmissiveMask"), tex("BaseColor"), tex("Normal"), tex("MRO")
        black_mask = em in ("", "T_Simple_E")      # T_Simple_E is pure black (measured)
        if black_mask:
            off = True
            flags.append("no_emission_black_mask")
        if em and em not in JUNK + PERLIN:
            T["Emissive Map"] = e["t"]["EmissiveMask"]
        elif em in PERLIN:
            flags.append("perlin_dropped")
        elif em:
            notes.append("drop mask " + em)
        if bc and bc not in JUNK:
            T["BaseColor Map"] = e["t"]["BaseColor"]
            tint = [round(c * float(e["s"].get("BaseColorIntensity", 1.0)), 5) for c in (e["v"].get("BaseColor") or [1, 1, 1])[:3]]
            if tint != [1, 1, 1]:
                V["BaseColorTint"] = tint + [1.0]
        else:
            V["BaseColorTint"] = ecol[:3] + [1.0]
            if bc:
                notes.append("drop base " + bc)
        if nm and nm not in JUNK:
            T["Normal Map"] = e["t"]["Normal"]
            if float(e["s"].get("NormalStrength", 1.0)) != 1.0:
                S["NormalIntensity"] = float(e["s"]["NormalStrength"])
        if e["w"].get("Use MRO Map") and mro and mro not in JUNK:
            T[SRO] = e["t"]["MRO"]
            flags.append("MRO_in_SRO_slot")
        else:
            r = float(e["s"].get("Roughness", 1.0))
            V["Roughness Control"] = [r, r, 1.0, 0.0]
            V["Specular Control"] = [0.5, 0.5, 1.0, 0.0]
            V["AO Control"] = [1.0, 1.0, 1.0, 0.0]
        if float(e["s"].get("TOD Off", 0)) >= 1:
            notes.append("TOD Off -> global Emissive_TOD")
        if b > 500:
            flags.append("extreme_brightness_%g" % b)
        old_desc = "b %g" % b
    else:  # ---- group B ----
        off = False
        if rn == "m_EmissiveLight_01_01":
            ecol = e["v"].get("Color") or [1, 1, 1, 1]
            old_desc = "unlit Intensity %g" % float(e["s"].get("Intensity", 1))
            flags.append("unlit_to_lit")
        elif rn == "M_PureEmissive":
            ecol = e["v"].get("Color") or [1, 1, 1, 1]
            old_desc = "Emissive %g" % float(e["s"].get("Emissive", 1))
        elif rn == "M_Glow":
            ecol = e["v"].get("Color") or [1, 1, 1, 1]
            old_desc = "Emissive Boost %g" % float(e["s"].get("Emissive Boost", 1))
        elif rn == "LDtemp_M_EmissiveMaster":
            ecol = e["v"].get("GlowColor") or [1, 1, 1, 1]
            t = e["t"].get("EmissiveTextureOn")
            if t and short(t) not in JUNK:
                T["Emissive Map"] = t
            old_desc = "x%g" % float(e["s"].get("EmissiveMultiplier", 1))
        elif rn == "M_Env_Base":
            ecol = e["v"].get("EmissiveColor") or [1, 1, 1, 1]
            cat = int(float(e["s"].get("EmissiveCatagory", 1)))
            inten = float(e["s"].get("EmissiveIntensity", 0))
            rid, why = "pw_carry_category", "PW EmissiveCatagory"
            if e["w"].get("UseBaseColor as EmissiveMap") and e["t"].get("BaseColor Map"):
                T["Emissive Map"] = e["t"]["BaseColor Map"]
            if e["t"].get("BaseColor Map"):
                T["BaseColor Map"] = e["t"]["BaseColor Map"]
            if e["t"].get("NormalMap"):
                T["Normal Map"] = e["t"]["NormalMap"]
            if e["w"].get("Use MRO map") and e["t"].get("MRO Map"):
                T[SRO] = e["t"]["MRO Map"]
                flags.append("MRO_in_SRO_slot")
            if any(e["w"].get(k) for k in ("UseEmissive_ColorVariation", "UseEmissive_BrightnessRandom", "UseEmissive_DesaturationRandom")):
                notes.append("PW emissive random variation not ported")
            old_desc = "PW cat %g I %g" % (cat, inten)
        if "BaseColor Map" not in T:
            V["BaseColorTint"] = ecol[:3] + [1.0]
        if rn != "M_Env_Base":
            V["Roughness Control"] = [1.0, 1.0, 1.0, 0.0]
            V["Specular Control"] = [0.5, 0.5, 1.0, 0.0]
            V["AO Control"] = [1.0, 1.0, 1.0, 0.0]

    ov = OVR.get("%s@%s" % (short(mi), rn)) or OVR.get(short(mi))
    if ov:
        notes.append("manual: cat %s I %s -> cat %d I %g" % (cat, inten, ov["category"], ov["intensity"]))
        cat, inten, rid = ov["category"], ov["intensity"], "manual_override"
    if inten is None:            # sign rule hit by a group-B MI: no old brightness scale to map
        inten = 5.0
    S["EmissiveCategory"] = float(cat)
    S["EmissiveIntensity"] = float(inten)
    S["EmissiveSwitch"] = 0.0 if off else 1.0
    if off and "no_emission_black_mask" not in flags:
        flags.append("light_off")
    V["Emissive Color"] = list(ecol[:3]) + [1.0]

    parent_src = pkg(v["chain"][0])
    parent = (COPY_ROOT + parent_src[len("/Game"):] + "." + short(parent_src)) if parent_src in todo_set else NEW
    dst = COPY_ROOT + mi[len("/Game"):]
    props.append({"src": mi, "dst": dst, "parent": parent, "parent_is_copy": parent != NEW,
                  "old_root": rn, "scalars": S, "vectors": V, "textures": T,
                  "category": int(cat), "intensity": inten, "rule": rid, "matched": why,
                  "flags": flags, "notes": notes, "old": old_desc})
    rows.append([short(mi), rn, old_desc, "%d %s" % (cat, CAT.get(int(cat), "?")), inten, rid,
                 "on" if not off else "OFF", "; ".join(flags), "; ".join(notes),
                 " | ".join("%s=%s" % (k[:12], short(x)) for k, x in T.items()),
                 short(parent), mi, dst])

# Hong 2026-11-18: MIs whose emissive slot is empty (black mask) are just using the
# emissive master as a normal material -> not part of the emissive swap.
excluded = [p for p in props if "no_emission_black_mask" in p["flags"]]
props = [p for p in props if "no_emission_black_mask" not in p["flags"]]
rows = [r for r in rows if "no_emission_black_mask" not in r[7]]
kept = {p["src"] for p in props}
for p in props:
    if p["parent_is_copy"]:
        psrc = "/Game" + p["parent"].split(".")[0][len(COPY_ROOT):]
        if psrc not in kept:          # parent was excluded -> child goes straight to the master
            p["parent"], p["parent_is_copy"] = NEW, False
            p["notes"].append("original parent %s not converted (no emission); copy parented to master, values flattened" % short(psrc))
json.dump([{"src": p["src"], "dst": p["dst"]} for p in excluded], open(os.path.join(A, "convert_excluded.json"), "w"), indent=1)
print("excluded (no emission):", [short(p["src"]) for p in excluded])

_cm = os.path.join(A, "consolidation_map.json")
MERGE = json.load(open(_cm))["merge"] if os.path.exists(_cm) else {}
for p in props:
    p["merged_into"] = MERGE.get(p["src"])
    if p["parent_is_copy"]:
        psrc = "/Game" + p["parent"].split(".")[0][len(COPY_ROOT):]
        if psrc in MERGE:
            p["parent"], p["parent_is_copy"] = NEW, False
            p["notes"].append("parent %s merged away -> copy parented to master (full value set)" % short(psrc))

# parents first (copies can only point at copies that already exist)
props.sort(key=lambda p: p["parent_is_copy"])
json.dump(props, open(os.path.join(A, "convert_proposal.json"), "w"), indent=1)
with open(os.path.join(A, "report", "convert_proposal_atrium.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["mi", "old_root", "old", "new_category", "intensity", "rule", "switch", "flags", "notes",
                "textures", "new_parent", "src", "copy"])
    w.writerows(rows)
print(len(props), "MIs to convert;", sum(p["parent_is_copy"] for p in props), "child copies")
import collections as C
print("cats", sorted(C.Counter(p["category"] for p in props).items()))
print("rules", C.Counter(p["rule"] for p in props).most_common())
print("flags", C.Counter(f.split("_%")[0] for p in props for f in p["flags"]).most_common())
print("skipped (not A/B root):", sorted(short(k) + " <" + rootname(v) for k, v in ST.items() if k not in todo_set))
