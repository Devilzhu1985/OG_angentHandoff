"""Mesh Importer - the host side: find meshes and their textures, name them,
convert foreign sets, and write a manifest for ue_import_mesh.py.

Nothing here touches Unreal or Perforce. What it does:

  * reads what the user dropped - folders, zips, zips inside zips
  * finds every FBX, glTF and GLB, and every texture set (texture_convert
    does the map roles). A glTF / GLB becomes an FBX through gltf_to_fbx and
    brings its own textures: its material says which is which
  * pairs the rest up: a texture set belongs to the mesh whose name it starts with
  * suggests SM_ / T_ / MI_ names from the project's own convention
  * converts foreign sets (ORM / MRA / RMA / loose R+AO+M) into _D/_N/_H/_SRO
  * copies the rest unchanged, and writes a manifest the editor can consume

The pairing is the only guesswork in here, and it is reported: every set says
which mesh it was matched to and why, so a wrong guess is visible before the
tool runs rather than after.
"""
import io
import os
import re
import shutil
import zipfile
from dataclasses import dataclass, field, replace
from types import SimpleNamespace
from typing import Dict, List, Optional, Tuple

import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:               # frozen exe: modules sit in _MEIPASS
    sys.path.insert(0, HERE)

import gltf_to_fbx as g2f               # noqa: E402
import mesh_formats as mf              # noqa: E402
import numpy as np                     # noqa: E402
from PIL import Image                  # noqa: E402

import mro_packer as mp                # noqa: E402
import texture_convert as tc           # noqa: E402

TOOL = "MeshImporter"
TOOL_VERSION = "1.0.6"
MANIFEST_VERSION = 1

FBX_EXTS = (".fbx",)
GLTF_EXTS = (".gltf", ".glb")
# Unreal imports these itself; their textures are paired by name.
NATIVE_EXTS = mf.NATIVE
# Same folder, same name: the same mesh twice. Best source first.
MODEL_EXTS = mf.PRIORITY
# Files a mesh needs beside it: glTF buffers, OBJ material libraries.
SIDECAR_EXTS = (".bin", ".mtl")
# texture_convert knows which image formats it can read; reuse its lists.
IMG_EXTS = tuple(tc.IMG_EXTS)
UNSUPPORTED_IMG = tuple(getattr(tc, "UNSUPPORTED_IMG", ()))

# env_mesh_rules.py. A glTF states its size, so this can warn before importing.
MAX_TRIANGLES = 327675
# Nothing bigger than this reaches Unreal. Longest side, in pixels.
MAX_TEXTURE_SIZE = 4096

MAX_ZIP_DEPTH = 3
NESTED_ZIP_MAX = 512 * 1024 * 1024     # a nested zip bigger than this is reported

# role -> suffix on the asset name. "packed" is filled in per set, because a
# set that already ships an _MRO keeps that name instead of being renamed.
SUFFIX = {"color": "_D", "normal": "_N", "height": "_H"}
ROLE_ORDER = ("color", "normal", "height", "packed")


# --------------------------------------------------------------------------- #
#  Data
# --------------------------------------------------------------------------- #
@dataclass
class TexSet:
    """One texture set - one material instance."""
    src: object                        # texture_convert.SourceSet
    key: str = ""                      # staging subfolder, unique
    base: str = ""                     # T_...
    mi: str = ""                       # MI_...
    dir: str = ""                      # /Game folder this set's textures land in
    profile: str = ""                  # forced packed layout; "" = from the file name
    flip_green: Optional[bool] = None  # None = measure against the height map
    slot: str = ""                     # material slot this set belongs on, if known
    oversize: bool = False             # a map is over MAX_TEXTURE_SIZE
    packed_suffix: str = "_SRO"
    needs_convert: bool = False
    staged: Dict[str, str] = field(default_factory=dict)   # role -> file to import
    include: bool = True
    warnings: List[str] = field(default_factory=list)

    @property
    def roles(self) -> str:
        out = []
        for r in ROLE_ORDER:
            if r == "packed":
                if self.src and "packed" in self.src.maps:
                    out.append(self.packed_suffix.lstrip("_"))
            elif self.src and r in self.src.maps:
                out.append(SUFFIX[r].lstrip("_"))
        return "+".join(out) or "-"

    @property
    def label(self) -> str:
        return self.src.base if self.src else self.base


@dataclass
class MeshSet:
    """One FBX, and the texture sets that belong to it."""
    key: str
    fbx: str                           # file on disk (extracted if it came from a zip)
    fbx_name: str
    mesh: str = ""                     # SM_...
    mesh_dir: str = ""
    tex_dir: str = ""
    mi_dir: str = ""
    sets: List[TexSet] = field(default_factory=list)
    include: bool = True
    warnings: List[str] = field(default_factory=list)
    note: str = ""
    notes: List[str] = field(default_factory=list)   # what a conversion decided
    custom: bool = False               # renamed by hand: leave the names alone
    rotation: Optional[Tuple[float, float, float]] = None   # import rotation, for OBJ
    up: str = ""                       # OBJ only: "Y" or "Z", which way is up in the file
    source: str = ""                   # the file the user dropped, before conversion

    @property
    def active(self) -> bool:
        """Goes into this import. Unticking every texture set of a mesh
        skips the mesh too: it must not import bare."""
        return self.include and (not self.sets or any(t.include for t in self.sets))

    @property
    def base(self) -> str:
        return self.mesh[3:] if self.mesh.startswith("SM_") else self.mesh


# --------------------------------------------------------------------------- #
#  Small helpers
# --------------------------------------------------------------------------- #
_NONALNUM = re.compile(r"[^A-Za-z0-9]+")
_TRAILING_NUM = re.compile(r"^(.*?)[_-]?(\d+)$")


def _slug(text: str) -> str:
    """Keep the word breaks: Chopsticks_02 must not become Chopsticks02."""
    return _NONALNUM.sub("_", text or "").strip("_")


def clean_token(text: str) -> str:
    return _NONALNUM.sub("", text or "")


def type_token_for(root: str) -> str:
    """Props / Buildings / ... guessed from the asset root, editable in the UI."""
    for seg in (root or "").replace("\\", "/").split("/"):
        low = seg.lower()
        if low.startswith("prop"):
            return "Props"
        if low.startswith("building"):
            return "Buildings"
    return "Props"


def suggest_mesh_name(fbx_stem: str, type_token: str, category: str,
                      number: str = "01") -> str:
    """SM_<Type>_<Category>_<Name>[_nn] - the shape SM_Props_Kitchen_Bowl_01."""
    n = _slug(fbx_stem)
    up = n.upper()
    if up.startswith("SM_"):                      # SM_Bowl -> Bowl
        n = n[3:]
    elif up.startswith("SK_"):
        n = n[3:]
    if not n:
        n = "Asset"
    if number and not _TRAILING_NUM.match(n):
        n = n + "_" + clean_token(number)
    parts = [p for p in (clean_token(type_token), clean_token(category), n) if p]
    return "SM_" + "_".join(parts)


def derive_tex_base(mesh: str) -> str:
    return "T_" + (mesh[3:] if mesh.startswith("SM_") else mesh)


def derive_mi_name(tex_base: str) -> str:
    return "MI_" + (tex_base[2:] if tex_base.startswith("T_") else tex_base)


def safe_key(text: str) -> str:
    return _NONALNUM.sub("_", text or "set").strip("_") or "set"


# --------------------------------------------------------------------------- #
#  Staging: folders stay where they are, zips are unpacked
# --------------------------------------------------------------------------- #
def _extract_zip(zf, dest: str, chain: Tuple[str, ...], files: List[dict],
                 skipped: List[str]) -> None:
    """Unpack every mesh / image member. Nested zips are unpacked too."""
    try:
        names = zf.namelist()
    except Exception as e:
        skipped.append("%s: unreadable zip (%s)" % ("/".join(chain) or "zip", e))
        return
    for name in names:
        if name.endswith("/"):
            continue
        parts = name.replace("\\", "/").split("/")
        if ".." in parts or ":" in parts[0]:
            skipped.append("%s/%s: unsafe path in zip" % ("/".join(chain), name))
            continue
        low = name.lower()
        if low.endswith(".zip"):
            if len(chain) >= MAX_ZIP_DEPTH:
                skipped.append("%s/%s: zip nested too deep" % ("/".join(chain), name))
                continue
            try:
                info = zf.getinfo(name)
            except KeyError:
                continue
            if info.file_size > NESTED_ZIP_MAX:
                skipped.append("%s/%s: nested zip too large (%d MB)"
                               % ("/".join(chain), name, int(info.file_size // 1048576)))
                continue
            try:
                # Read it out first: a ZipFile over zf.open() dies the moment
                # that stream closes. Own folder, so two inner zips can't
                # overwrite each other's files.
                sub = os.path.join(dest, safe_key(os.path.splitext(parts[-1])[0]))
                with zipfile.ZipFile(io.BytesIO(zf.read(name))) as inner:
                    _extract_zip(inner, sub, chain + (name,), files, skipped)
            except Exception as e:
                skipped.append("%s/%s: %s" % ("/".join(chain), name, e))
            continue
        if not (low.endswith(MODEL_EXTS) or low.endswith(SIDECAR_EXTS)
                or low.endswith(IMG_EXTS) or low.endswith(UNSUPPORTED_IMG)
                or low.endswith(tuple(mf.UNSUPPORTED))):
            continue
        out = os.path.join(dest, *parts)
        os.makedirs(os.path.dirname(out), exist_ok=True)
        try:
            with zf.open(name) as src, open(out, "wb") as dst:
                shutil.copyfileobj(src, dst)
        except Exception as e:
            skipped.append("%s/%s: %s" % ("/".join(chain), name, e))
            continue
        files.append({"path": out, "rel": os.path.dirname(name).replace("\\", "/"),
                      "name": os.path.basename(name),
                      "label": "/".join(chain + (name,))})


def stage_sources(sources: List[str], staging_root: str) -> Tuple[List[str], List[str],
                                                                  List[str]]:
    """Return (folders to scan, single model files, skipped notes).

    Folders and single models are read in place - a .gltf needs the .bin and
    images beside it. Zips are unpacked into `staging_root` and that folder is
    returned instead. Everything downstream only deals with plain files.
    """
    roots, loose, skipped = [], [], []
    for s in sources or []:
        if os.path.isdir(s):
            roots.append(s)
        elif os.path.isfile(s) and s.lower().endswith(".zip"):
            dest = os.path.join(staging_root, "_zip",
                                safe_key(os.path.splitext(os.path.basename(s))[0]))
            shutil.rmtree(dest, ignore_errors=True)   # last run's files are not input
            os.makedirs(dest, exist_ok=True)
            files = []
            try:
                with zipfile.ZipFile(s) as zf:
                    _extract_zip(zf, dest, (os.path.basename(s),), files, skipped)
            except Exception as e:
                skipped.append("%s: %s" % (s, e))
                continue
            if not files:
                skipped.append("%s: no mesh or image files inside" % s)
                continue
            roots.append(dest)
        elif os.path.isfile(s) and s.lower().endswith(MODEL_EXTS):
            loose.append(s)
        else:
            ext = os.path.splitext(s)[1].lower()
            skipped.append("%s: %s" % (os.path.basename(s), mf.UNSUPPORTED.get(
                ext, "not a folder, zip or supported mesh file")))
    return roots, loose, skipped


def _walk_models(roots: List[str], loose: List[str], skipped: List[str]) -> List[dict]:
    """Every model file, one per folder + name: the FBX wins over a glTF of the
    same name, a .gltf over a .glb."""
    found = list(loose)
    for root in roots:
        for dirpath, _dirs, names in os.walk(root):
            found.extend(os.path.join(dirpath, n) for n in sorted(names)
                         if n.lower().endswith(MODEL_EXTS))
            for n in sorted(names):
                why = mf.UNSUPPORTED.get(os.path.splitext(n)[1].lower())
                if why:
                    skipped.append("%s: %s" % (n, why))
    best = {}
    for p in found:
        p = os.path.normpath(p)
        d, n = os.path.split(p)
        stem, ext = os.path.splitext(n)
        key = (os.path.normcase(d), stem.lower())
        rec = {"path": p, "dir": os.path.normcase(d), "stem": stem, "name": n,
               "ext": ext.lower()}
        old = best.get(key)
        if old is None:
            best[key] = rec
        elif old["path"].lower() != p.lower():
            keep, drop = sorted((old, rec), key=lambda r: MODEL_EXTS.index(r["ext"]))
            best[key] = keep
            skipped.append("%s: same mesh as %s - used that one" % (drop["name"], keep["name"]))
    return list(best.values())


# --------------------------------------------------------------------------- #
#  Pairing
# --------------------------------------------------------------------------- #
def _common_prefix_len(a: str, b: str) -> int:
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    return n


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def pair(fbxs: List[dict], sets: List[object]) -> Tuple[Dict[str, List[object]],
                                                        List[Tuple[object, str]]]:
    """Texture set -> mesh. Returns (mesh path -> [sets], unpaired + reason).
    Keyed by path: two folders can each hold a Mesh.fbx."""
    groups: Dict[str, List[object]] = {f["path"]: [] for f in fbxs}
    unpaired: List[Tuple[object, str]] = []
    for s in sets:
        maps = getattr(s, "maps", {}) or {}
        path = None
        for role in ROLE_ORDER:
            if role in maps:
                path = maps[role].path
                break
        sdir = os.path.normcase(os.path.dirname(path)) if path else ""
        sb = _norm(getattr(s, "base", ""))
        pool = [f for f in fbxs if f["dir"] == sdir] or fbxs
        best, score = None, 0
        for f in pool:
            fb = _norm(f["stem"])
            if not fb:
                continue
            overlap = _common_prefix_len(sb, fb)
            # an exact match wins; otherwise the mesh name has to be most of
            # the shared prefix, and at least 4 characters of it.
            if overlap == len(fb) or overlap == len(sb):
                sc = overlap + 1000
            else:
                sc = overlap
            if overlap >= 4 and sc > score:
                best, score = f, sc
        if best is None:
            if len(fbxs) == 1:
                best = fbxs[0]
                s.extra_note = "matched to the only mesh in the drop"
            else:
                unpaired.append((s, "no mesh name matches '%s'" % getattr(s, "base", "?")))
                continue
        groups[best["path"]].append(s)
    return groups, unpaired


# --------------------------------------------------------------------------- #
#  Discover
# --------------------------------------------------------------------------- #
def _from_blender(model: dict, key: str, staging_root: str, claimed: set,
                  skipped: List[str], blender: Optional[str]) -> Optional[MeshSet]:
    """USD / Alembic / STL / PLY / .blend: Blender writes a glTF, then the
    glTF route does the rest."""
    if not blender:
        skipped.append("%s: needs Blender to read %s files - install Blender, or point "
                       "the tool at blender.exe" % (model["name"], model["ext"]))
        return None
    if os.path.getsize(model["path"]) > mf.BLENDER_WARN_BYTES:
        skipped.append("%s: %.1f GB is too large to convert - export a lighter version"
                       % (model["name"], os.path.getsize(model["path"]) / 1024 ** 3))
        return None
    out_dir = os.path.join(staging_root, "_blender", key)
    shutil.rmtree(out_dir, ignore_errors=True)
    try:
        rep = mf.blender_to_gltf(model["path"], out_dir, model["stem"], blender)
    except mf.ConvertError as e:
        skipped.append("%s: %s" % (model["name"], e))
        return None
    claimed.update(os.path.normcase(p) for p in rep.get("images", []))
    as_gltf = dict(model, path=rep["gltf"], name=model["name"], ext=".gltf")
    ms = _from_gltf(as_gltf, key, staging_root, claimed, skipped, name=model["stem"])
    if ms is not None:
        ms.source = model["path"]
        ms.notes.insert(0, "read by Blender (%d mesh(es), %d triangles)"
                        % (rep.get("meshes", 0), rep.get("triangles", 0)))
        for m in rep.get("procedural") or []:
            ms.notes.append("material %s is procedural - no textures to import" % m)
    return ms


def set_up_axis(ms: MeshSet, axis: str) -> None:
    """Which way is up in an OBJ. Other formats say so themselves."""
    if axis not in mf.UP_AXES:
        raise ValueError(axis)
    ms.up = axis
    ms.rotation = mf.OBJ_ROTATION[axis]


def _from_obj(model: dict, key: str, claimed: set) -> MeshSet:
    """An OBJ goes to Unreal as is. Its .mtl names the textures it uses."""
    ms = MeshSet(key=key, fbx=model["path"], fbx_name=model["name"], source=model["path"])
    set_up_axis(ms, "Y")
    info = mf.scan_obj(model["path"])
    ms.notes.append("OBJ: Y-up assumed - if it lies on its side, set up = Z; 1 unit = 1 cm")
    if info["libs"] and not info["maps"]:
        ms.notes.append("OBJ: material library %s not found or has no maps"
                        % ", ".join(info["libs"]))
    for i, name in enumerate(info["materials"] or list(info["maps"])):
        found = info["maps"].get(name) or {}
        maps = {}
        for role, p in found.items():
            if os.path.isfile(p) and p.lower().endswith(IMG_EXTS):
                maps[role] = tc.SourceFile(label=os.path.basename(p), path=p)
        if not maps:
            continue
        claimed.update(os.path.normcase(os.path.normpath(f.path)) for f in maps.values())
        src = tc.SourceSet(base=safe_key(name), origin=model["path"], maps=maps,
                           where=model["name"], key="%s|%d" % (key, i))
        src.profile = tc.detect_profile(src, "auto")
        ts = TexSet(src=src, key="%s_%s" % (key, safe_key(name)), slot=name,
                    needs_convert=src.profile != "sro")
        if "color" not in maps:
            ts.warnings.append("no colour map")
        if "normal" not in maps:
            ts.warnings.append("no normal map")
        ms.sets.append(ts)
    return ms


def _from_gltf(model: dict, key: str, staging_root: str, claimed: set,
               skipped: List[str], name: str = "") -> Optional[MeshSet]:
    """A glTF / GLB as a MeshSet: converted FBX plus one texture set per material."""
    out_dir = os.path.join(staging_root, "_gltf", key)
    shutil.rmtree(out_dir, ignore_errors=True)
    try:
        conv = g2f.convert(model["path"], out_dir, name or model["stem"])
    except g2f.GltfError as e:
        skipped.append("%s: %s" % (model["name"], e))
        return None
    claimed.update(os.path.normcase(p) for p in conv["images"])
    ms = MeshSet(key=key, fbx=conv["fbx"], fbx_name=os.path.basename(conv["fbx"]),
                 source=model["path"])
    ms.notes.extend(conv["notes"])
    if conv["triangles"] > MAX_TRIANGLES:
        ms.warnings.append("%s: %d triangles - over the %d cap"
                           % (model["name"], conv["triangles"], MAX_TRIANGLES))
    for i, slot in enumerate(conv["slots"]):
        ms.notes.extend(slot["notes"])
        maps = {role: tc.SourceFile(label=os.path.basename(slot[k]), path=slot[k])
                for role, k in (("color", "color"), ("normal", "normal"), ("packed", "orm"))
                if slot[k]}
        if not maps:
            ms.notes.append("material %s has no textures - no MI made for it" % slot["name"])
            continue
        src = tc.SourceSet(base=slot["name"], origin=model["path"], maps=maps,
                           where=model["name"], key="%s|%d" % (key, i))
        ts = TexSet(src=src, key="%s_%s" % (key, safe_key(slot["name"])),
                    profile="orm" if "packed" in maps else "",
                    flip_green=slot["flip_green"] if "normal" in maps else None,
                    slot=slot["name"], needs_convert=True, packed_suffix="_SRO")
        if "color" not in maps:
            ts.warnings.append("no colour map")
        if "normal" not in maps:
            ts.warnings.append("no normal map")
        ms.sets.append(ts)
    if not ms.sets:
        ms.warnings.append("no textures in this file")
        ms.note = "mesh only - no MI will be made"
    return ms


def discover(sources: List[str], staging_root: str,
             skipped: Optional[List[str]] = None,
             blender: Optional[str] = None) -> Tuple[List[MeshSet], List[str]]:
    """Everything dropped in, as MeshSets. `skipped` collects human reasons.
    `blender` is blender.exe, for the formats only Blender reads; None = look."""
    skipped = [] if skipped is None else skipped
    roots, loose, zip_skips = stage_sources(sources, staging_root)
    skipped.extend(zip_skips)
    if not roots and not loose:
        return [], skipped

    models = _walk_models(roots, loose, skipped)
    if blender is None and any(mf.route(m["ext"]) == "blender" for m in models):
        blender = mf.find_blender()
    gltf_sets, claimed = [], set()
    for i, m in enumerate(models):
        kind = mf.route(m["ext"])
        ms = None
        if kind == "gltf":
            ms = _from_gltf(m, "m%03d" % i, staging_root, claimed, skipped)
        elif kind == "blender":
            ms = _from_blender(m, "m%03d" % i, staging_root, claimed, skipped, blender)
        elif m["ext"] == ".obj":
            ms = _from_obj(m, "m%03d" % i, claimed)
            if not ms.sets:             # no .mtl maps: pair by name, like an FBX
                ms = None
        if ms is not None:
            gltf_sets.append(ms)
    done = {os.path.normcase(m.source) for m in gltf_sets}
    fbxs = [m for m in models if m["ext"] in NATIVE_EXTS
            and os.path.normcase(m["path"]) not in done]

    sets, tc_skips = [], []
    try:
        sets = tc.discover(roots, skipped=tc_skips) if roots else []
    except Exception as e:                      # never lose the meshes over this
        skipped.append("texture scan failed: %s" % e)
    skipped.extend(tc_skips)
    # A glTF's images are already spoken for: they must not become a second,
    # name-matched set, or be reported as matching nothing.
    for s in sets:
        s.maps = {r: f for r, f in s.maps.items()
                  if f.member or os.path.normcase(os.path.normpath(f.path)) not in claimed}
    sets = [s for s in sets if s.maps]

    if not fbxs and not gltf_sets:
        if not models:
            skipped.append("no mesh file found in %s" % ", ".join(roots + loose))
        return [], skipped

    groups, unpaired = pair(fbxs, sets) if fbxs else ({}, [(s, "no mesh to match it to")
                                                           for s in sets])
    for s, why in unpaired:
        skipped.append("%s: %s" % (getattr(s, "base", "?"), why))

    out = list(gltf_sets)
    native = {os.path.normcase(f["path"]) for f in fbxs}
    for i, f in enumerate(models):
        if os.path.normcase(f["path"]) not in native:
            continue
        ms = MeshSet(key="m%03d" % i, fbx=f["path"], fbx_name=f["name"], source=f["path"])
        if f["ext"] == ".obj":
            set_up_axis(ms, "Y")
            ms.notes.append("OBJ: Y-up assumed - if it lies on its side, set up = Z; "
                            "1 unit = 1 cm")
        ms.tex_dir = ""
        for s in groups.get(f["path"], []):
            ts = TexSet(src=s, key="%s_%s" % (ms.key, safe_key(getattr(s, "base", "set"))))
            prof = getattr(s, "profile", "") or tc.detect_profile(s, "auto")
            # sro/mro are already the project's packed map; orm/mra/rma and
            # loose channels have to go through the packer.
            if prof in ("orm", "mra", "rma"):
                ts.needs_convert = True
                ts.packed_suffix = "_SRO"
            elif prof == "loose":
                ts.needs_convert = True
                ts.packed_suffix = "_SRO"
            elif prof == "sro":
                # already the project's packed map - keep whatever it is called
                stem = os.path.splitext(os.path.basename(s.maps["packed"].path))[0]
                tok = stem.rsplit("_", 1)[-1].upper()
                ts.packed_suffix = ("_" + tok) if tok in ("MRO", "SRO", "ORM", "RMA") else "_SRO"
            if "color" not in s.maps:
                ts.warnings.append("no colour map")
            if "normal" not in s.maps:
                ts.warnings.append("no normal map")
            ms.sets.append(ts)
        if not ms.sets:
            ms.warnings.append("no texture set matched this mesh")
            ms.note = "mesh only - no MI will be made"
        out.append(ms)
    out.sort(key=lambda m: m.key)
    _mark_oversize(out)
    return out, skipped


# --------------------------------------------------------------------------- #
#  Naming
# --------------------------------------------------------------------------- #
def apply_names(sets: List[MeshSet], type_token: str, category: str,
                number: str, renumber: bool = True, force: bool = False) -> None:
    """Fill in SM_ / T_ / MI_ names. A set renamed by hand keeps its names
    unless `force`, which is the "Reset names" button."""
    for ms in sets:
        if ms.custom and not force:
            continue
        ms.custom = False
        stem = os.path.splitext(ms.fbx_name)[0]
        if renumber or not ms.mesh:
            ms.mesh = suggest_mesh_name(stem, type_token, category, number)
        multi = len(ms.sets) > 1
        for i, ts in enumerate(ms.sets):
            tb = derive_tex_base(ms.mesh)
            if multi:
                tb = "%s_%s" % (tb, chr(ord("A") + i))
            if renumber or not ts.base:
                ts.base = tb
            if renumber or not ts.mi:
                ts.mi = derive_mi_name(ts.base)


def problem(ms: MeshSet, tex_dir: str, mi_dir: str) -> str:
    """Why this row cannot be imported as it stands ("" = fine)."""
    if not ms.active:
        return ""
    if not ms.mesh.startswith("SM_"):
        return "mesh name must start with SM_"
    if not ms.mesh_dir:
        return "no mesh folder"
    for ts in ms.sets:
        if not ts.include:
            continue
        if not ts.base.startswith("T_"):
            return "%s: texture base must start with T_" % ts.base
        if not (ts.dir or tex_dir):
            return "%s: no texture folder" % ts.base
        if not ts.mi.startswith("MI_"):
            return "%s: MI name must start with MI_" % ts.mi
        if not mi_dir:
            return "%s: no MI folder" % ts.mi
        for role, path in ts.staged.items():
            if not os.path.isfile(path):
                return "%s: %s is missing" % (ts.base, role)
    return ""


# --------------------------------------------------------------------------- #
#  The 4K limit
# --------------------------------------------------------------------------- #
def target_size(w: int, h: int, limit: Optional[int] = None) -> Optional[Tuple[int, int]]:
    """(w, h) to scale to, or None if it already fits. The longest side lands
    on the limit, and both sides stay multiples of 4 (env_texture_rules.py)."""
    limit = limit or MAX_TEXTURE_SIZE
    if max(w, h) <= limit:
        return None
    k = limit / float(max(w, h))
    return max(4, int(round(w * k / 4.0)) * 4), max(4, int(round(h * k / 4.0)) * 4)


def _image_size(sf) -> Optional[Tuple[int, int]]:
    """Reads the header only, so a scan doesn't load every 8K map."""
    try:
        if sf.member is None:
            with Image.open(sf.path) as im:
                return im.size
        return sf.open_image().size
    except Exception:
        return None


def _box(a, size) -> np.ndarray:
    """Area average, the same filter a mip uses. One band at a time: Pillow
    premultiplies RGBA when resizing, which wipes colour wherever alpha is 0,
    and alpha can be the height map here."""
    return np.asarray(Image.fromarray(np.asarray(a, np.float32)).resize(size, Image.BOX))


def _u8(a) -> np.ndarray:
    return np.clip(np.rint(a), 0, 255).astype(np.uint8)


def _srgb_band(band, size) -> np.ndarray:
    """Averaged in linear light, as UE's mips are. In sRGB, fine detail would
    come out darker than it is."""
    lut = np.asarray(mp.srgb_to_linear(np.arange(256, dtype=np.float32) / 255.0), np.float32)
    v = np.clip(_box(lut[band], size), 0.0, 1.0)
    return _u8(255.0 * np.where(v <= 0.0031308, v * 12.92, 1.055 * v ** (1 / 2.4) - 0.055))


def _packed_red(band, size) -> np.ndarray:
    """R of an _SRO / _MRO holds two value bands. Averaging across them gives
    values in the gap, or spec read as metal. Each new pixel takes the band
    covering most of its area, and averages only the pixels in that band."""
    split = float(mp.PackSettings().decode_threshold()) * 255.0
    r = np.asarray(band, np.float32)
    upper = (r >= split).astype(np.float32)
    share = _box(upper, size)
    high = _box(r * upper, size) / np.maximum(share, 1e-6)
    low = _box(r * (1.0 - upper), size) / np.maximum(1.0 - share, 1e-6)
    return _u8(np.where(share >= 0.5, high, low))


def _normal(rgb, size) -> np.ndarray:
    v = [_box(rgb[..., i].astype(np.float32) / 127.5 - 1.0, size) for i in range(3)]
    n = np.stack(v, -1)
    length = np.linalg.norm(n, axis=-1, keepdims=True)
    flat = length[..., 0] < 1e-5
    n = n / np.maximum(length, 1e-5)
    n[flat] = (0.0, 0.0, 1.0)
    return _u8((n + 1.0) * 127.5)


def scale_map(sf, kind: str, size: Tuple[int, int], out: str) -> None:
    """Write `sf` at `size`. kind: color / normal / packed / plain."""
    im = sf.open_image()
    os.makedirs(os.path.dirname(out), exist_ok=True)
    if im.mode in ("I", "I;16", "I;16L", "I;16B", "F"):      # keep 16-bit height 16-bit
        a = _box(np.asarray(im, np.float32), size)
        Image.fromarray(np.clip(np.rint(a), 0, 65535).astype(np.uint16)).save(out)
        return
    alpha = im.mode in ("RGBA", "LA", "PA") or "transparency" in im.info
    if kind == "normal":
        data = np.asarray(im.convert("RGB"))
        Image.fromarray(_normal(data, size)).save(out)
        return
    mode = "L" if im.mode in ("L", "1") else "RGBA" if alpha else "RGB"
    data = np.asarray(im.convert(mode))
    if mode == "L":
        Image.fromarray(_u8(_box(data, size))).save(out)
        return
    bands = []
    for i in range(data.shape[2]):
        if kind == "color" and i < 3:
            bands.append(_srgb_band(data[..., i], size))
        elif kind == "packed" and i == 0:
            bands.append(_packed_red(data[..., 0], size))
        else:
            bands.append(_u8(_box(data[..., i], size)))
    Image.fromarray(np.stack(bands, -1)).save(out)


def _smaller_source(ts: "TexSet", folder: str, log=None):
    """The set's source with anything over the limit shrunk first. Packing has
    to happen after this: it means the packed R is never resampled. File stems
    are kept, because the name is what says ORM from MRA."""
    maps = {}
    for role, sf in ts.src.maps.items():
        size, want = _image_size(sf), None
        if size:
            want = target_size(*size)
        if want is None:
            maps[role] = sf
            continue
        stem = os.path.splitext(os.path.basename(sf.member or sf.path))[0]
        p = os.path.join(folder, stem + ".png")
        scale_map(sf, role if role in ("color", "normal") else "plain", want, p)
        if log:
            log("%s: %dx%d -> %dx%d" % (sf.label, size[0], size[1], want[0], want[1]))
        maps[role] = tc.SourceFile(label=sf.label, path=p)
    return replace(ts.src, maps=maps)


def _mark_oversize(sets: List["MeshSet"]) -> None:
    for ms in sets:
        for ts in ms.sets:
            sizes = [_image_size(f) for f in ts.src.maps.values()]
            ts.oversize = any(s and target_size(*s) for s in sizes)


# --------------------------------------------------------------------------- #
#  Prepare: convert what needs it, copy what does not
# --------------------------------------------------------------------------- #
def _tc_args(staging_root: str, color_suffix: str) -> SimpleNamespace:
    return SimpleNamespace(profile="auto", out=staging_root, layout="flat",
                           category="", renames={}, prefix="T_",
                           color_suffix=color_suffix, flip_green=False,
                           no_flip_check=False, dry_run=False)


def _pack_settings() -> "mp.PackSettings":
    st = mp.PackSettings()
    try:
        st = replace(st, backup=False)
    except Exception:
        pass
    return st


def prepare(sets: List[MeshSet], staging_root: str, color_suffix: str = "D",
            log=None) -> List[str]:
    """Produce the files ue_import_mesh will import.

    Foreign sets go through texture_convert; everything else is copied into
    staging with the final asset name. Returns problems found.
    """
    problems = []
    args = _tc_args(staging_root, color_suffix)
    stt = _pack_settings()
    for ms in sets:
        if not ms.active:
            continue
        for ts in ms.sets:
            if not ts.include:
                continue
            out_dir = os.path.join(staging_root, ts.key)
            os.makedirs(out_dir, exist_ok=True)
            ts.staged = {}
            if ts.needs_convert:
                a = args
                if ts.flip_green is not None:    # known from the file, don't measure
                    a = SimpleNamespace(**vars(args))
                    a.flip_green, a.no_flip_check = ts.flip_green, True
                small = os.path.join(out_dir, "_small")
                try:
                    plan = tc.plan_set(_smaller_source(ts, small, log), a, base=ts.base,
                                       subdir=ts.key, profile=ts.profile or None)
                    res = tc.convert_set(plan, a, stt)
                except Exception as e:
                    problems.append("%s: conversion failed (%s)" % (ts.base, e))
                    continue
                finally:
                    shutil.rmtree(small, ignore_errors=True)
                if res.get("error"):             # e.g. the metal-albedo gate
                    problems.append("%s: %s" % (ts.base, res["error"]))
                    continue
                for role, path in (res.get("written") or {}).items():
                    if role == "sro":
                        want = os.path.join(out_dir, ts.base + ts.packed_suffix + ".png")
                        if os.path.abspath(want) != os.path.abspath(path):
                            if os.path.exists(want):
                                os.remove(want)
                            os.replace(path, want)
                            path = want
                    if os.path.isfile(path):
                        ts.staged[role] = path
                for w in (res.get("warnings") or []):
                    ts.warnings.append(w)
                if not ts.staged:
                    problems.append("%s: conversion wrote nothing" % ts.base)
            else:
                for role in ROLE_ORDER:
                    sf = ts.src.maps.get(role) if ts.src else None
                    if sf is None:
                        continue
                    ext = os.path.splitext(sf.path)[1].lower()
                    if ext in UNSUPPORTED_IMG:
                        ts.warnings.append("%s is %s - convert it first" % (sf.label, ext))
                        continue
                    suffix = ts.packed_suffix if role == "packed" else SUFFIX.get(role)
                    if not suffix:
                        continue
                    want = os.path.join(out_dir, ts.base + suffix + ext)
                    size = _image_size(sf)
                    goal = target_size(*size) if size else None
                    try:
                        if goal:
                            want = os.path.splitext(want)[0] + ".png"
                            scale_map(sf, {"color": "color", "normal": "normal",
                                           "packed": "packed"}.get(role, "plain"), goal, want)
                            if log:
                                log("%s: %dx%d -> %dx%d" % (sf.label, size[0], size[1],
                                                            goal[0], goal[1]))
                        elif os.path.abspath(want) != os.path.abspath(sf.path):
                            if os.path.exists(want):
                                os.remove(want)
                            shutil.copy2(sf.path, want)
                    except Exception as e:
                        problems.append("%s: %s" % (ts.base, e))
                        continue
                    ts.staged["sro" if role == "packed" else role] = want
            # The rule, checked on what will actually be imported.
            for role in list(ts.staged):
                with Image.open(ts.staged[role]) as im:
                    w, h = im.size
                if max(w, h) > MAX_TEXTURE_SIZE:
                    problems.append("%s: %s is %dx%d, over the %d limit - not importing"
                                    % (ts.base, role, w, h, MAX_TEXTURE_SIZE))
            if log:
                log("%s -> %s  (%s)" % (ts.label, ts.base,
                                        ", ".join(sorted(ts.staged)) or "nothing"))
    return problems


# --------------------------------------------------------------------------- #
#  Manifest
# --------------------------------------------------------------------------- #
def manifest(sets: List[MeshSet], opts: Dict[str, object]) -> dict:
    out = {"tool": TOOL, "version": TOOL_VERSION, "manifest_version": MANIFEST_VERSION,
           "options": dict(opts), "sets": []}
    for ms in sets:
        if not ms.active:
            continue
        entry = {"key": ms.key, "mesh": ms.mesh, "mesh_dir": ms.mesh_dir,
                 "fbx": ms.fbx, "textures": [], "mi": [],
                 "rotation": list(ms.rotation) if ms.rotation else None}
        for index, ts in enumerate(ms.sets):
            if not ts.include:
                continue
            entry["textures"].append({
                "key": ts.key, "base": ts.base, "dir": (ts.dir or ms.tex_dir),
                "packed_suffix": ts.packed_suffix,
                "files": {k: v for k, v in ts.staged.items()}})
            entry["mi"].append({"key": ts.key, "name": ts.mi, "dir": ms.mi_dir,
                                "base": ts.base, "packed_suffix": ts.packed_suffix,
                                "slot": ts.slot, "index": index})
        out["sets"].append(entry)
    return out


def write_manifest(sets: List[MeshSet], opts: Dict[str, object], path: str) -> str:
    data = manifest(sets, opts)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        import json
        json.dump(data, f, indent=2)
    return path


def summary_lines(sets: List[MeshSet]) -> List[str]:
    L = []
    for ms in sets:
        if not ms.active:
            continue
        L.append("%s   <- %s" % (ms.mesh, ms.fbx_name))
        for ts in ms.sets:
            if not ts.include:
                continue
            L.append("    %s  %s  ->  MI %s%s" % (
                ts.base, ts.roles, ts.mi,
                "  (convert)" if ts.needs_convert else ""))
    return L
