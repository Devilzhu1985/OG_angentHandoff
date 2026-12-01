"""[runs INSIDE Unreal] READ-ONLY material-parent audit of a World Partition map.

Uses the Asset Registry only (no map loading, no asset loading, saves nothing).
Walks: map package + its __ExternalActors__/__ExternalObjects__ packages ->
hard package dependencies (recursively, through meshes / BPs / Niagara /
level instances ...) -> every Material / MaterialInstance reached -> resolves
each MI's parent chain to its root Material.
A second pass adds one soft-reference hop (soft-only results are flagged).

params: map="/Game/.../L_HK_Map", allowed="/Game/OG2/IMMOArts/Materials",
        out_path="<json on disk>"  (full report; only a summary is returned)
"""
import json
import time
from collections import deque

import unreal

MAT_CLASSES = {"Material"}
NO_EXPAND_PREFIX = ("Texture", "Sound", "Anim", "Font", "SubsurfaceProfile",
                    "MaterialParameterCollection", "PhysicalMaterial", "CurveFloat",
                    "CurveLinearColor", "MaterialFunction", "SpecularProfile")


def _is_mi(cls):
    return "MaterialInstance" in cls


def run(result_file=None, map="/Game/OG2/IMMOArts/Maps/World_Map/L_HK_Map",
        allowed="/Game/OG2/IMMOArts/Materials", out_path="", **_):
    t_start = time.time()
    ar = unreal.AssetRegistryHelpers.get_asset_registry()
    out = {"ok": True, "lines": [], "assets": [], "unexpected_add": []}
    allowed_pref = allowed.rstrip("/") + "/"

    hard = unreal.AssetRegistryDependencyOptions(
        include_soft_package_references=False, include_hard_package_references=True,
        include_searchable_names=False, include_soft_management_references=False,
        include_hard_management_references=False)
    soft = unreal.AssetRegistryDependencyOptions(
        include_soft_package_references=True, include_hard_package_references=False,
        include_searchable_names=False, include_soft_management_references=False,
        include_hard_management_references=False)

    info_cache = {}

    def info(pkg):
        """(class, object_path, extra) of the main asset in a package."""
        if pkg in info_cache:
            return info_cache[pkg]
        ads = ar.get_assets_by_package_name(pkg) or []
        if not ads:
            r = ("<missing>", pkg, {})
        else:
            # prefer the asset named like the package
            short = pkg.rsplit("/", 1)[-1]
            ad = next((a for a in ads if str(a.asset_name) == short), ads[0])
            cls = str(ad.asset_class_path.asset_name)
            extra = {}
            tags = ()
            if cls in MAT_CLASSES or _is_mi(cls):
                tags = ("Parent", "BlendMode", "ShadingModel", "ShadingModels",
                        "MaterialDomain", "TwoSided")
            for tag in tags:
                try:
                    okv = unreal.AssetRegistryHelpers.get_tag_value(ad, tag)
                    if isinstance(okv, tuple):
                        ok, v = okv
                    else:
                        ok, v = (okv is not None and okv != ""), okv
                    if ok and v:
                        extra[tag] = str(v)
                except Exception:
                    pass
            r = (cls, str(ad.package_name) + "." + str(ad.asset_name), extra)
        info_cache[pkg] = r
        return r

    def deps(pkg, opt):
        return [str(d) for d in (ar.get_dependencies(pkg, opt) or [])
                if not str(d).startswith("/Script/")]

    def world_side_pkgs(world_pkg):
        rel = world_pkg[len("/Game"):] if world_pkg.startswith("/Game/") else None
        res = []
        if rel is None:
            mount = "/" + world_pkg.split("/")[1]
            rel = world_pkg[len(mount):]
        else:
            mount = "/Game"
        for sub in ("__ExternalActors__", "__ExternalObjects__"):
            for ad in ar.get_assets_by_path(mount + "/" + sub + rel, True) or []:
                res.append(str(ad.package_name))
        return res

    # ---------------- BFS ----------------
    seeds = [map] + world_side_pkgs(map)
    out["lines"].append("seed packages: %d" % len(seeds))
    via = {}            # pkg -> first referencer
    hard_set = set()
    referencers = {}    # material/MI pkg -> set(referencer pkgs)
    worlds = {map}

    def bfs(start, opt_list, reached, tag_soft):
        q = deque(start)
        while q:
            p = q.popleft()
            cls, _, _ = info(p)
            if cls in MAT_CLASSES:
                continue                    # root material - stop
            if cls.startswith(NO_EXPAND_PREFIX):
                continue
            nexts = []
            if _is_mi(cls):
                nexts = [d for d in deps(p, hard)
                         if info(d)[0] in MAT_CLASSES or _is_mi(info(d)[0])
                         or info(d)[0] == "ObjectRedirector"]
            else:
                for o in opt_list:
                    nexts += deps(p, o)
                if cls == "World" and p not in worlds:
                    worlds.add(p)
                    nexts += world_side_pkgs(p)
            for d in nexts:
                dc = info(d)[0]
                if dc in MAT_CLASSES or _is_mi(dc):
                    referencers.setdefault(d, set()).add(p)
                if d not in reached:
                    reached.add(d)
                    via.setdefault(d, p)
                    q.append(d)

    for s in seeds:
        hard_set.add(s)
    bfs(seeds, [hard], hard_set, False)
    out["lines"].append("hard closure: %d pkgs (%.1fs)" % (len(hard_set), time.time() - t_start))

    # one soft hop from everything hard-reached (except materials), then hard closure again
    all_set = set(hard_set)
    soft_front = []
    for p in list(hard_set):
        cls = info(p)[0]
        if cls in MAT_CLASSES or _is_mi(cls) or cls.startswith(NO_EXPAND_PREFIX):
            continue
        for d in deps(p, soft):
            if d not in all_set:
                all_set.add(d)
                via.setdefault(d, p)
                soft_front.append(d)
                dc = info(d)[0]
                if dc in MAT_CLASSES or _is_mi(dc):
                    referencers.setdefault(d, set()).add(p)
    bfs(soft_front, [hard], all_set, True)
    out["lines"].append("with 1 soft hop: %d pkgs (%.1fs)" % (len(all_set), time.time() - t_start))

    # ---------------- resolve chains ----------------
    def resolve_redirect(p):
        seen = set()
        while info(p)[0] == "ObjectRedirector" and p not in seen:
            seen.add(p)
            ds = deps(p, hard)
            if not ds:
                break
            p = ds[0]
        return p

    def parent_of(mi_pkg):
        extra = info(mi_pkg)[2]
        cand = []
        if extra.get("Parent"):
            v = extra["Parent"]
            # tag looks like  /Script/Engine.Material'/Game/x/M.M'  or  /Game/x/M.M
            if "'" in v:
                v = v.split("'")[1]
            cand = [v.split(".")[0]]
            src = "tag"
        else:
            cand = [d for d in deps(mi_pkg, hard)
                    if info(d)[0] in MAT_CLASSES or _is_mi(info(d)[0])
                    or info(d)[0] == "ObjectRedirector"]
            src = "deps"
        cand = [resolve_redirect(c) for c in cand]
        cand = [c for c in cand if info(c)[0] in MAT_CLASSES or _is_mi(info(c)[0])]
        if not cand:
            return None, src, 0
        return cand[0], src, len(cand)

    mats = [p for p in all_set if info(p)[0] in MAT_CLASSES or _is_mi(info(p)[0])]
    mi_rows = {}
    roots = {}

    def area(p):
        if p.startswith(allowed_pref):
            return "ALLOWED"
        if p.startswith("/Engine/"):
            return "Engine"
        if p.startswith("/Game/OG2/"):
            return "Game/OG2(other)"
        if p.startswith("/Game/"):
            return "Game(other)"
        return "Plugin:" + p.split("/")[1]

    def chain_root(p):
        chain = [p]
        flags = []
        cur = p
        for _ in range(32):
            cls = info(cur)[0]
            if cls in MAT_CLASSES:
                return cur, chain, flags
            par, src, n = parent_of(cur)
            if src == "deps" and n > 1:
                flags.append("ambiguous_parent@" + cur)
            if par is None:
                flags.append("NO_PARENT@" + cur)
                return None, chain, flags
            if par in chain:
                flags.append("cycle")
                return None, chain, flags
            chain.append(par)
            cur = par
        flags.append("too_deep")
        return None, chain, flags

    for p in sorted(mats):
        cls, obj, extra = info(p)
        root, chain, flags = chain_root(p)
        users = sorted(referencers.get(p, set()))
        user_cls = {}
        for u in users:
            c = info(u)[0]
            user_cls[c] = user_cls.get(c, 0) + 1
        row = {"class": cls, "root": root, "chain": chain, "flags": flags,
               "soft_only": p not in hard_set, "area": area(p),
               "n_users": len(users), "user_classes": user_cls,
               "sample_users": users[:5], "via": via.get(p)}
        mi_rows[p] = row
        rkey = root or "<UNRESOLVED>"
        r = roots.setdefault(rkey, {"area": area(rkey) if root else "UNRESOLVED",
                                    "class": info(rkey)[0] if root else None,
                                    "tags": info(rkey)[2] if root else {},
                                    "instances": [], "direct_use": False,
                                    "n_users_total": 0, "soft_only": True})
        if p == root:
            r["direct_use"] = r["direct_use"] or bool(users)
        else:
            r["instances"].append(p)
        r["n_users_total"] += len(users)
        r["soft_only"] = r["soft_only"] and row["soft_only"]

    # example "how does it get into the map" chain for each root
    def trace(p, n=8):
        t = [p]
        cur = p
        for _ in range(n):
            nxt = via.get(cur)
            if not nxt:
                break
            t.append(nxt)
            cur = nxt
        return t

    for rk, r in roots.items():
        sample = r["instances"][0] if r["instances"] else rk
        r["example_trace"] = [(x, info(x)[0]) for x in trace(sample)]
        r["n_instances"] = len(r["instances"])

    # summary
    by_area = {}
    for rk, r in roots.items():
        a = r["area"]
        s = by_area.setdefault(a, {"roots": 0, "instances": 0, "soft_only_roots": 0})
        s["roots"] += 1
        s["instances"] += r["n_instances"]
        s["soft_only_roots"] += int(r["soft_only"])
    out["summary"] = {
        "packages_hard": len(hard_set), "packages_with_soft": len(all_set),
        "worlds_walked": sorted(worlds),
        "materials_and_instances": len(mats),
        "roots": len(roots), "by_area": by_area,
        "parent_from_tag": sum(1 for p in mats if info(p)[2].get("Parent")),
        "seconds": round(time.time() - t_start, 1),
    }
    report = {"params": {"map": map, "allowed": allowed}, "summary": out["summary"],
              "roots": roots, "materials": mi_rows}
    if out_path:
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(report, f, default=str, indent=1)
        out["out_path"] = out_path
    if result_file:
        with open(result_file, "w", encoding="utf-8") as f:
            json.dump(out, f, default=str)
    return out
