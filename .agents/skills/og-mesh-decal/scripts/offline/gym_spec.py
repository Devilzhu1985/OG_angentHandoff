"""Offline: the card list ("spec") for one mesh-decal job -> gym/gym_spec.json.
Selection (job.json): verdicts in `include` (default hard + borderline) + `add`, minus `drop`.
Per card: CNR decal MI -> M_Masked_Simple_POM parameters (consumed by atlas_build, which bakes them):
  BaseColor Map/Tint, Normal Map/NormalIntensity direct; MRO (Metal R / Rough G / AO B) -> SRO slot with constant
  specular 0.5; no MRO -> Roughness Control (r, r, 1); opacity = edges.json mask (Opacity Map or BaseColor alpha) +
  one-hot OpacityMapChannel; 'UV - Adjust' -> UV_Transform (tile.xy, offset.zw).
Card size: long side = job card_long_cm (default 100), aspect from the texture region the decal shows.
Surface (gym placement only): floor for road / ground names, wall for the rest.
Names: <root>/Mesh/<mesh_prefix><short_name>, shared MI <root>/MI/<mi_name>."""
import json
import os

from mdcommon import WORK, J, job, pick_fit, short_name

FLOOR = ("WellLid", "Manhole", "Pothole", "RoadPatch", "ConcretePatch", "Puddle", "RubbishDebris", "Gutter", "Drain")


def main():
    jb = job()
    root = jb.get("root", "/Game/Developers/hongczhu/MeshDecal_Pilot").rstrip("/")
    prefix = jb.get("mesh_prefix", "SM_Props_Common_MeshDecal_")
    mi_name = jb.get("mi_name", "MI_Props_Common_MeshDecal_Atlas01")
    long_cm = float(jb.get("card_long_cm", 100.0))
    include = set(jb.get("include", ["hard", "borderline"]))
    drop, add = set(jb.get("drop", [])), set(jb.get("add", []))
    floor_words = tuple(jb.get("floor_words", FLOOR))
    sv, st, e = J("survey.json"), J("mi_static.json"), J("edges.json")
    full = {k.split("/")[-1]: k for k in sv["mis"]}
    names = sorted((n for n, r in e.items() if (r["verdict"] in include or n in add) and n not in drop
                    and r.get("mask_tex")), key=lambda n: (e[n]["verdict"] != "hard", n))
    out, missing = [], []
    for n in names:
        try:
            fit = pick_fit(n)
        except FileNotFoundError:
            missing.append(n)
            continue
        mi = full[n]
        v, sw = sv["mis"][mi], st["mis"].get(mi, {}).get("switch", {})
        t, s, vec = v["tex"], v["scal"], v["vec"]
        r = e[n]
        cnr = r["root"] == "M_DBufferDecal_CNR"
        tex, vecs, scal = {}, {}, {"MetalnessThreshold": 0.2}
        base = t.get("BaseColor Map") or t.get("BaseColor")
        if base:
            tex["BaseColor Map"] = base
        nrm = t.get("NormalMap") or t.get("Normal")
        if nrm and (sw.get("UseNormalMap", True) or not cnr):      # switches only exist on the CNR master
            tex["Normal Map"] = nrm
            scal["NormalIntensity"] = s.get("NormalIntensity", 1.0)
        mro = t.get("MRO Map") or t.get("MRO")
        if mro and sw.get("Use MRO map", not cnr):
            tex["Surface map(R: Spec & Metalness ;G: Roughness ; B: AO)"] = mro
            vecs["Specular Control"] = [0.5, 0.5, 1.0, 0.0]
        else:
            rr = s.get("Roughness", 0.5)
            vecs["Roughness Control"] = [rr, rr, 1.0, 0.0]
            vecs["Specular Control"] = [0.5, 0.5, 1.0, 0.0]
        if vec.get("BaseColor Tint"):
            vecs["BaseColorTint"] = vec["BaseColor Tint"]
        tex["Opacity Map"] = r["mask_tex"]
        ch = [0.0, 0.0, 0.0, 0.0]
        ch["RGBA".index(r["mask_ch"])] = 1.0
        vecs["OpacityMapChannel"] = ch
        if sw.get("OpacityMap Invert"):
            vecs["Opacity Control"] = [1.0, 0.0, 1.0, 0.0]
        if r.get("uv"):
            vecs["UV_Transform"] = r["uv"]
        W, H = fit["region_px"]
        k = long_cm / max(W, H)
        sm = jb.get("rename", {}).get(n) or prefix + short_name(n)
        out.append({"name": n, "verdict": r["verdict"], "orig_mi": mi,
                    "surface": "floor" if any(w in n for w in floor_words) else "wall",
                    "sm": sm, "mesh": "%s/Mesh/%s" % (root, sm), "new_mi": "%s/MI/%s" % (root, mi_name),
                    "w_cm": round(W * k, 2), "h_cm": round(H * k, 2), "tris": len(fit["faces"]),
                    "tex": tex, "vec": vecs, "scal": scal, "notes": r.get("notes", [])})
    sms = [x["sm"] for x in out]
    dup = sorted({x for x in sms if sms.count(x) > 1})
    if dup:
        raise SystemExit("name collision after short_name(): %s - set job.json 'rename' {MI: SM_name}" % dup)
    os.makedirs(os.path.join(WORK, "gym"), exist_ok=True)
    json.dump(out, open(os.path.join(WORK, "gym", "gym_spec.json"), "w", encoding="utf-8"), indent=1)
    print("cards %d (floor %d, wall %d), missing fit: %s" % (
        len(out), sum(x["surface"] == "floor" for x in out), sum(x["surface"] == "wall" for x in out), missing))


if __name__ == "__main__":
    main()
