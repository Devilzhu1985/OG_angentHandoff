"""Offline: turn L_HK_Map_material_audit.json into bucketed CSVs.

    python analyze_audit.py [audit.json] [out_dir]
"""
import csv
import collections as C
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "L_HK_Map_material_audit.json")
OUT = sys.argv[2] if len(sys.argv) > 2 else os.path.join(HERE, "report")
os.makedirs(OUT, exist_ok=True)

r = json.load(open(SRC, encoding="utf-8"))
roots, mats = r["roots"], r["materials"]
MATCLS = {"Material", "MaterialInstanceConstant", "MaterialInstanceDynamic", "ObjectRedirector"}

# ---- bucket rules (first match wins), applied to the ROOT path + family usage ----
SYSTEM = ("/UltraDynamicSky/", "/FluidFlux", "/PhotonWater/", "/Landmass/", "/Niagara/",
          "/LVTArcadeContentLibrary/", "/LightCraft/", "/PCG/", "/HairStrands/",
          "/LightingRealtimeFracture/", "/AnimationSharing/", "/Paper2D/", "/BuildingGenerator/",
          "/DynomegaTimeOfDay/", "/LEDScreenAndBillboardToolkit/", "/TileBasedMinimap")
GENERATED = ("/Imposters/", "FlattenMaterial", "/HLOD/")
DEVONLY = ("/BlockoutToolsPlugin/", "/Developers/", "/EditorResources/", "/Test_Cases/",
           "/Debug/", "/MapTemplates/", "WorldGridMaterial", "DefaultMaterial",
           "BasicShapeMaterial", "/Whitebox/", "/OG2Golf/")
CHAR = ("/Char", "/Head/", "/Hair/", "/Eye/", "/Outfit", "/AI_NPC_Material/", "/Weapon",
        "/3C/", "/Combat/", "M_Char_")
VEH = ("/Vehicle",)
FX = ("/Effect/", "/VFX/", "/FX/", "/PostEffect/", "/PostProcess/")
UI = ("/UI/", "/UMG/", "Minimap")


def family(root):
    rr = roots[root]
    return [root] + rr["instances"] if root != "<UNRESOLVED>" else rr["instances"]


def usage(root):
    u = C.Counter()
    for m in family(root):
        if m not in mats:
            continue
        for c, n in mats[m]["user_classes"].items():
            if c not in MATCLS:
                u[c] += n
    return u


def bucket(root, rr, u):
    if root == "<UNRESOLVED>":
        return "0_BROKEN_no_parent"
    if rr["area"] == "ALLOWED":
        return "OK"
    p = root
    if any(k in p for k in GENERATED):
        return "5_GENERATED_regenerate"
    if any(k in p for k in DEVONLY):
        return "6_DEV_BLOCKOUT_replace_or_exclude"
    if any(k in p for k in SYSTEM) or rr["area"].startswith("Plugin:") or rr["area"] == "Engine":
        return "4_SYSTEM_whitelist"
    if any(k in p for k in UI) or u.get("WidgetBlueprint") or u.get("PaperSprite"):
        return "3_OUT_OF_SCOPE_UI"
    if any(k in p for k in CHAR) or (u.get("SkeletalMesh", 0) > u.get("StaticMesh", 0)):
        return "3_OUT_OF_SCOPE_CHAR"
    if any(k in p for k in VEH):
        return "3_OUT_OF_SCOPE_VEHICLE"
    if any(k in p for k in FX) or (u.get("NiagaraSystem", 0) and not u.get("StaticMesh")):
        return "3_OUT_OF_SCOPE_FX"
    if p.startswith("/Game/OG2/IMMOArts/MaterialLibrary/"):
        return "1_LEGACY_IMMO_MATLIB"
    return "2_THIRDPARTY_OR_LOCAL_MASTER"


rows = []
for root, rr in roots.items():
    u = usage(root)
    b = bucket(root, rr, u)
    placed = sum(n for c, n in u.items() if c not in ("StaticMesh", "SkeletalMesh", "Blueprint",
                                                       "NiagaraSystem", "WidgetBlueprint",
                                                       "PaperSprite", "World", "GeometryCollection",
                                                       "EditorUtilityBlueprint"))
    rows.append({
        "bucket": b, "root": root, "area": rr["area"],
        "domain": rr["tags"].get("MaterialDomain", ""), "blend": rr["tags"].get("BlendMode", ""),
        "shading": rr["tags"].get("ShadingModel", ""), "two_sided": rr["tags"].get("TwoSided", ""),
        "n_instances": rr["n_instances"], "soft_only": rr["soft_only"],
        "users_static_mesh": u.get("StaticMesh", 0), "users_placed_actor_override": placed,
        "users_skeletal": u.get("SkeletalMesh", 0), "users_blueprint": u.get("Blueprint", 0),
        "users_niagara": u.get("NiagaraSystem", 0), "users_hlod": u.get("WorldPartitionHLOD", 0),
        "top_user_classes": "; ".join("%s=%d" % kv for kv in u.most_common(4)),
        "example_trace": " <- ".join("%s[%s]" % (x[0].rsplit("/", 1)[-1], x[1])
                                     for x in rr["example_trace"]),
    })
rows.sort(key=lambda x: (x["bucket"], -x["n_instances"], -x["users_static_mesh"]))

with open(os.path.join(OUT, "roots.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
    w.writeheader()
    w.writerows(rows)

rb = {x["root"]: x["bucket"] for x in rows}
mrows = []
for p, m in mats.items():
    root = m["root"] or "<UNRESOLVED>"
    if p == root:
        continue
    mrows.append({"bucket": rb.get(root, "?"), "material_instance": p, "class": m["class"],
                  "parent": m["chain"][1] if len(m["chain"]) > 1 else "",
                  "root": root, "chain_depth": len(m["chain"]) - 1,
                  "flags": "; ".join(m["flags"]), "soft_only": m["soft_only"],
                  "n_users": m["n_users"],
                  "user_classes": "; ".join("%s=%d" % kv for kv in m["user_classes"].items())})
mrows.sort(key=lambda x: (x["bucket"], x["root"], x["material_instance"]))
with open(os.path.join(OUT, "instances.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=list(mrows[0].keys()))
    w.writeheader()
    w.writerows(mrows)

# summary
s = C.OrderedDict()
for x in rows:
    d = s.setdefault(x["bucket"], {"roots": 0, "roots_hard": 0, "instances": 0, "sm_users": 0,
                                   "placed_users": 0})
    d["roots"] += 1
    d["roots_hard"] += int(not x["soft_only"])
    d["instances"] += x["n_instances"]
    d["sm_users"] += x["users_static_mesh"]
    d["placed_users"] += x["users_placed_actor_override"]
for k in sorted(s):
    print("%-36s %s" % (k, s[k]))
print("MID assets saved on disk:", sum(1 for m in mats.values() if m["class"] == "MaterialInstanceDynamic"))
print("deep chains (>2):", sum(1 for x in mrows if x["chain_depth"] > 2))
json.dump(s, open(os.path.join(OUT, "summary.json"), "w"), indent=1)
