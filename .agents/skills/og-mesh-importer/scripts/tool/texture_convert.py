"""texture_convert - bring foreign texture sets into the OG project format.

Other projects pack differently. This reads a set, splits / reorders / renames
its maps, and writes the project's set:

    T_<Name>_D     basecolor RGB             (alpha removed)
    T_<Name>_H     height, greyscale         (when the source has one)
    T_<Name>_N     normal                    (byte copy unless a flip is needed)
    T_<Name>_SRO   R = spec + metal packed   (studio bands, same as MRO Packer)
                   G = roughness, B = AO     (copied exactly, no resample)

It reuses mro_packer for the R channel, backups, the metal-albedo gate and the
JSON decode record, so a texture written here decodes the same as one written by
MRO Packer. Nothing here re-implements packing.

Usage
-----
    python texture_convert.py SOURCE [SOURCE ...] --out DIR [options]

SOURCE is a folder or a .zip (zips are read in place, never extracted next to
themselves). Each texture set found becomes one output set.

    --profile NAME     source convention; default "auto" (see PROFILES)
    --out DIR          staging root; each set goes to DIR/<subfolder>/
    --layout L         "flat" | "per-set" (default) | "category/per-set"
    --category NAME    category folder for "category/per-set" (e.g. Brick)
    --rename OLD=NEW   rename a set (repeatable); OLD is the source base name
    --prefix T_        force a prefix; default keeps "T_"
    --color-suffix D   suffix for the colour map (_D default; _C allowed)
    --flip-green       force a normal-map green flip (OpenGL -> DirectX)
    --no-flip-check    skip the automatic handedness test
    --dry-run          report the plan, write nothing
    --json PATH        also write the report as JSON
    --manifest PATH    write a manifest the Unreal import step can read

Exit codes: 0 ok, 1 a set failed, 2 bad arguments / nothing found.
"""
import argparse
import io
import json
import os
import re
import shutil
import sys
import zipfile
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Dict, List, Optional

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import mro_packer as mp  # noqa: E402

TOOL = "texture_convert"
TOOL_VERSION = "1.0.0"
MANIFEST_VERSION = 1

# --------------------------------------------------------------------------- #
#  Source conventions
# --------------------------------------------------------------------------- #
# A profile says how a foreign set is laid out. The packed map's channel order
# is the part that differs most between projects; everything else is naming.
#
#   packed_order  which source map each channel of the packed texture holds,
#                 in R,G,B order. "metal" / "rough" / "ao" / "spec" / None.
#   height_in     where height lives: "color.A", a separate map, or None.
PROFILES = {
    # Megascans-style ORM: Occlusion, Roughness, Metal
    # ARM (AO, Roughness, Metal - Unreal/Quixel naming) is the same order as ORM.
    # It used to fall through to the MRA default and get unpacked backwards.
    "orm": dict(packed_tokens=("orm", "arm"), packed_order=("ao", "rough", "metal"),
                height_in="separate"),
    # Metal, Roughness, AO - the brick sets this tool was written for
    "mra": dict(packed_tokens=("mra",), packed_order=("metal", "rough", "ao"),
                height_in="color.A"),
    # Roughness, Metal, AO
    "rma": dict(packed_tokens=("rma",), packed_order=("rough", "metal", "ao"),
                height_in="separate"),
    # Already our layout - pass through, re-checking the bands
    "sro": dict(packed_tokens=("sro", "mro"), packed_order=("spec", "rough", "ao"),
                height_in="separate"),
}

# Suffix -> role. Matched on the LAST underscore token, case-insensitive.
ROLE_SUFFIX = {
    "c": "color", "d": "color", "bc": "color", "basecolor": "color",
    "albedo": "color", "diffuse": "color", "color": "color", "col": "color",
    "n": "normal", "nrm": "normal", "normal": "normal", "norm": "normal",
    "h": "height", "height": "height", "disp": "height", "displacement": "height",
    "mra": "packed", "orm": "packed", "rma": "packed", "sro": "packed",
    "mro": "packed", "arm": "packed",
    "r": "rough", "rough": "rough", "roughness": "rough",
    "ao": "ao", "occlusion": "ao",
    "m": "metal", "metal": "metal", "metallic": "metal", "metalness": "metal",
    "s": "spec", "spec": "spec", "specular": "spec",
}

IMG_EXTS = (".png", ".tga", ".tif", ".tiff", ".bmp", ".jpg", ".jpeg")
# Image formats people do drop in that Pillow can't read here - reported, not
# silently ignored.
UNSUPPORTED_IMG = (".exr", ".psd", ".psb", ".hdr", ".dds", ".webp", ".tx")
# mro_packer's backup files (T_X_SRO_backup_20261027-....png) are never inputs.
BACKUP_MARK = "_backup_"
# Zips inside zips are read from memory: cap depth and size. FAB downloads nest
# one level deep, with sub-zips up to ~1.2 GB of EXR you don't want anyway.
MAX_ZIP_DEPTH = 3
NESTED_ZIP_MAX = 512 * 1024 * 1024

# The project's texture rule (env_texture_rules.py) for anything under a
# *Texture* path. S_Textures is not covered by it today, but the names this tool
# produces satisfy it anyway, so a set can be moved to a validated folder later.
NAME_RULE = re.compile(r"^T_.*_(([DANMROHET]{1,3})|(Mask)|(SRO))$", re.I)


# --------------------------------------------------------------------------- #
#  Data
# --------------------------------------------------------------------------- #
@dataclass
class SourceFile:
    """One map, wherever it lives: a plain file, a zip member, or a member of a
    zip inside a zip (`chain` = the inner zip names, outermost first)."""
    label: str                 # what to show the user
    path: str                  # file path, or the outermost zip path
    member: Optional[str] = None   # zip member name, if inside a zip
    chain: tuple = ()              # inner zips between `path` and `member`

    def read_bytes(self) -> bytes:
        if self.member is None:
            with open(self.path, "rb") as f:
                return f.read()
        with zipfile.ZipFile(self.path) as z:
            for inner in self.chain:
                z = zipfile.ZipFile(io.BytesIO(z.read(inner)))
            return z.read(self.member)

    def open_image(self) -> Image.Image:
        im = Image.open(io.BytesIO(self.read_bytes()))
        im.load()
        return im

    @property
    def ext(self) -> str:
        return os.path.splitext(self.member or self.path)[1].lower()


@dataclass
class SourceSet:
    base: str                              # source base name, e.g. T_Brick_RunningBond_01
    origin: str                            # folder or zip it came from
    maps: Dict[str, SourceFile] = field(default_factory=dict)   # role -> file
    extra: List[str] = field(default_factory=list)              # ignored files
    profile: str = ""
    where: str = ""        # location inside what was dropped, e.g. "Sub1" or "pack.zip/Textures"
    key: str = ""          # unique per set: container + folder + base
    converted_by: str = "" # set when this is already an earlier conversion's output


@dataclass
class Plan:
    """What converting one set will do. Built before anything is written."""
    src: SourceSet
    out_base: str
    out_dir: str
    outputs: Dict[str, str] = field(default_factory=dict)   # suffix -> path
    notes: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    flip_green: bool = False
    flip_reason: str = ""


# --------------------------------------------------------------------------- #
#  Discovery
# --------------------------------------------------------------------------- #
def _role_of(name: str):
    stem = os.path.splitext(os.path.basename(name))[0]
    parts = stem.split("_")
    if len(parts) < 2:
        return None, stem
    role = ROLE_SUFFIX.get(parts[-1].lower())
    return role, "_".join(parts[:-1])


def _collect(source: str, skipped: Optional[List[str]] = None,
             exclude: Optional[List[str]] = None) -> List[SourceFile]:
    """Every image map under `source`: a folder (walked recursively), a zip
    (including zips inside it), or a single image file.

    `skipped` collects what was found but can't be used, with the reason, so
    nothing disappears silently. `exclude` are folders never to walk into
    (the staging folder - otherwise last run's output is picked up as input).
    """
    skipped = skipped if skipped is not None else []
    excl = {os.path.normcase(os.path.abspath(e)) for e in (exclude or []) if e}
    files: List[SourceFile] = []
    root = os.path.abspath(source)

    def rel(p):
        r = os.path.relpath(p, os.path.dirname(root))
        return r.replace(os.sep, "/")

    def from_zip(zpath, z, chain, label_prefix, depth):
        for info in sorted(z.infolist(), key=lambda i: i.filename.lower()):
            m = info.filename
            low = m.lower()
            if m.endswith("/") or "__macosx" in low or os.path.basename(m).startswith("."):
                continue
            if low.endswith(IMG_EXTS):
                if BACKUP_MARK in os.path.basename(low):
                    continue
                files.append(SourceFile(label="%s/%s" % (label_prefix, m), path=zpath,
                                        member=m, chain=tuple(chain)))
            elif low.endswith(".zip"):
                where = "%s/%s" % (label_prefix, m)
                if depth >= MAX_ZIP_DEPTH:
                    skipped.append("%s - zip nested too deep, extract it first" % where)
                elif info.file_size > NESTED_ZIP_MAX:
                    skipped.append("%s - nested zip is %.1f GB, extract it first"
                                   % (where, info.file_size / 1e9))
                else:
                    try:
                        inner = zipfile.ZipFile(io.BytesIO(z.read(m)))
                    except (zipfile.BadZipFile, OSError) as e:
                        skipped.append("%s - unreadable zip (%s)" % (where, e))
                        continue
                    from_zip(zpath, inner, chain + [m], where, depth + 1)
            elif low.endswith(UNSUPPORTED_IMG):
                skipped.append("%s/%s - %s isn't supported, export PNG/TGA/TIF"
                               % (label_prefix, m, os.path.splitext(low)[1]))

    def from_zip_file(p):
        try:
            with zipfile.ZipFile(p) as z:
                from_zip(p, z, [], rel(p), 1)
        except (zipfile.BadZipFile, OSError) as e:
            skipped.append("%s - unreadable zip (%s)" % (rel(p), e))

    def from_file(p):
        low = p.lower()
        name = os.path.basename(p)
        if BACKUP_MARK in name.lower() or name.startswith("."):
            return
        if low.endswith(IMG_EXTS):
            files.append(SourceFile(label=rel(p), path=p))
        elif low.endswith(".zip"):
            from_zip_file(p)
        elif low.endswith(UNSUPPORTED_IMG):
            skipped.append("%s - %s isn't supported, export PNG/TGA/TIF"
                           % (rel(p), os.path.splitext(low)[1]))

    if os.path.isdir(root):
        for d, dirs, fs in os.walk(root):
            # Sorted and pruned in place: deterministic order, and never into
            # the staging folder, hidden folders, or Mac resource forks.
            dirs[:] = sorted(x for x in dirs
                             if not x.startswith((".", "__"))
                             and os.path.normcase(os.path.join(d, x)) not in excl)
            for f in sorted(fs, key=str.lower):
                from_file(os.path.join(d, f))
    elif os.path.isfile(root):
        from_file(root)
    return files


def _location(sf: SourceFile) -> str:
    """Folder the map sits in, as shown to the user ('Sub1', 'pack.zip/Textures')."""
    return os.path.dirname(sf.label).replace("\\", "/")


def discover(sources: List[str], exclude: Optional[List[str]] = None,
             skipped: Optional[List[str]] = None) -> List[SourceSet]:
    """Group maps into sets. A set = same base name in the same folder (or the
    same folder inside the same zip). Two sets with one name in different
    folders stay two sets; the caller decides what to call them."""
    sets: Dict[str, SourceSet] = {}
    order = []
    for src in sources:
        origin = os.path.abspath(src)
        for sf in _collect(src, skipped, exclude):
            role, base = _role_of(sf.member or sf.path)
            container = "|".join((os.path.normcase(sf.path),) + tuple(sf.chain)) \
                if sf.member else ""
            folder = os.path.dirname(sf.member) if sf.member else \
                os.path.normcase(os.path.dirname(sf.path))
            key = "%s|%s|%s" % (container, folder, base.lower())
            if key not in sets:
                sets[key] = SourceSet(base=base, origin=origin, where=_location(sf), key=key)
                order.append(key)
            s = sets[key]
            if role is None:
                s.extra.append(sf.label)
            elif role in s.maps:
                s.extra.append(sf.label + "  (duplicate %s)" % role)
            else:
                s.maps[role] = sf
    # A "set" with only one unrecognised file is noise, not an asset.
    out = [sets[k] for k in order if sets[k].maps]
    for s in out:
        s.converted_by = _converted_by(s)
    return out


def _converted_by(s: SourceSet) -> str:
    """'' or the tool that wrote this set. A folder dropped in often contains an
    earlier conversion's output next to the sources (out/Brick/...); those maps
    are already in our format and must not be converted a second time.
    Recognised by the sidecar this tool / MRO Packer write next to the SRO."""
    pk = s.maps.get("packed")
    if pk is None or pk.member is not None:
        return ""
    side = os.path.join(os.path.dirname(pk.path), mp.LOG_NAME)
    try:
        with open(side, encoding="utf-8") as f:
            rec = json.load(f).get(os.path.basename(pk.path), {})
    except (OSError, ValueError):
        return ""
    if rec.get("converted"):
        return rec["converted"].get("tool", TOOL)
    if rec.get("decode"):
        return "MRO Packer"
    return ""


def detect_profile(s: SourceSet, forced: str = "auto") -> str:
    if forced and forced != "auto":
        return forced
    packed = s.maps.get("packed")
    if packed is None:
        return "loose"
    tok = os.path.splitext(os.path.basename(packed.member or packed.path))[0] \
        .split("_")[-1].lower()
    for name, p in PROFILES.items():
        if tok in p["packed_tokens"]:
            return name
    return "mra"


# --------------------------------------------------------------------------- #
#  Naming
# --------------------------------------------------------------------------- #
def project_base(src_base: str, renames: Dict[str, str], prefix: str = "T_") -> str:
    """Project base name. An explicit rename wins; otherwise the source base
    with the prefix forced, since these sets come from projects that already
    use T_<Name>."""
    if src_base in renames:
        b = renames[src_base]
    else:
        b = src_base
    if not b.startswith(prefix):
        b = prefix + (b[2:] if b[:2].lower() == "t_" else b)
    return b


def out_dir_for(root: str, layout: str, base: str, category: str) -> str:
    set_folder = base[2:] if base.startswith("T_") else base
    if layout == "flat":
        return root
    if layout == "category/per-set":
        return os.path.join(root, category or "Uncategorised", set_folder)
    return os.path.join(root, set_folder)


# --------------------------------------------------------------------------- #
#  Normal-map handedness
# --------------------------------------------------------------------------- #
def normal_handedness(normal_rgb: np.ndarray, height: np.ndarray):
    """Which way green points, measured against the height map.

    UE expects DirectX (Y-). A normal map built from a height field has its
    red/green slopes correlated with the height gradient; the sign of the green
    correlation tells the convention. Needs a real height map: with no height,
    or a flat one, there is nothing to measure and the result is None.

    Returns (verdict, corr_x, corr_y). verdict "dx" / "gl" / None.
    """
    if height is None or float(height.std()) < 1e-3:
        return None, 0.0, 0.0
    h = height[::2, ::2].astype(np.float32)
    n = normal_rgb[::2, ::2, :2].astype(np.float32) * 2.0 - 1.0
    dhdx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * 0.5
    dhdy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * 0.5

    def corr(a, b):
        a = a.ravel() - a.mean()
        b = b.ravel() - b.mean()
        d = float(np.sqrt((a * a).sum() * (b * b).sum()))
        return float((a * b).sum() / d) if d > 0 else 0.0

    cx = corr(n[..., 0], -dhdx)
    cy = corr(n[..., 1], dhdy)
    # Too weak to call: a stylised or hand-painted normal may not follow the
    # height at all. Guessing would flip a correct map.
    if abs(cx) < 0.2 or abs(cy) < 0.2:
        return None, cx, cy
    s = 1.0 if cx > 0 else -1.0          # height may be stored as depth
    return ("gl" if cy * s > 0 else "dx"), cx, cy


# --------------------------------------------------------------------------- #
#  Planning
# --------------------------------------------------------------------------- #
def default_subdir(args, base: str) -> str:
    """Subfolder a set lands in under args.out, from the layout alone."""
    rel = os.path.relpath(out_dir_for(args.out, args.layout, base, args.category), args.out)
    return "" if rel == "." else rel


def plan_set(s: SourceSet, args, base: Optional[str] = None,
             subdir: Optional[str] = None, profile: Optional[str] = None) -> Plan:
    """Plan one set. `base`, `subdir` and `profile` override the defaults for
    this set only - the GUI edits them per row; the CLI leaves them None."""
    s.profile = profile if profile and profile != "auto" else detect_profile(s, args.profile)
    base = base or project_base(s.base, args.renames, args.prefix)
    if subdir is None:
        out_dir = out_dir_for(args.out, args.layout, base, args.category)
    else:
        out_dir = os.path.join(args.out, *[x for x in re.split(r"[\\/]+", subdir) if x])
    p = Plan(src=s, out_base=base, out_dir=out_dir)

    color_suffix = "_" + args.color_suffix.lstrip("_")
    if "color" in s.maps:
        p.outputs["color"] = os.path.join(out_dir, base + color_suffix + ".png")
    if "normal" in s.maps:
        p.outputs["normal"] = os.path.join(out_dir, base + "_N.png")

    prof = PROFILES.get(s.profile)
    has_h = ("height" in s.maps) or (prof and prof["height_in"] == "color.A"
                                      and "color" in s.maps)
    if has_h:
        p.outputs["height"] = os.path.join(out_dir, base + "_H.png")
    if "packed" in s.maps or any(k in s.maps for k in ("rough", "ao", "metal", "spec")):
        p.outputs["sro"] = os.path.join(out_dir, base + "_SRO.png")

    for k, path in p.outputs.items():
        stem = os.path.splitext(os.path.basename(path))[0]
        if not NAME_RULE.match(stem):
            p.warnings.append("%s does not pass the project texture name rule" % stem)
        if os.path.exists(path):
            p.notes.append("%s exists - backed up before it is replaced"
                           % os.path.basename(path))
    if "color" not in s.maps:
        p.warnings.append("no colour map")
    if "normal" not in s.maps:
        p.warnings.append("no normal map")
    if s.profile == "loose" and "sro" not in p.outputs:
        p.warnings.append("no packed map and no roughness/AO - no SRO written")
    for e in s.extra:
        p.notes.append("ignored: %s" % e)
    return p


# --------------------------------------------------------------------------- #
#  Conversion
# --------------------------------------------------------------------------- #
def _u8(arr_f32):
    return np.clip(np.rint(arr_f32 * 255.0), 0, 255).astype(np.uint8)


def _write_png(img: Image.Image, path: str, backup: bool, keep: int) -> Optional[str]:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    bak = None
    if os.path.exists(path) and backup:
        bak = mp.make_backup(path, keep)
    mp.atomic_write(img, path)
    return bak


def convert_set(p: Plan, args, st: "mp.PackSettings", keep_images: bool = False) -> dict:
    s = p.src
    prof = PROFILES.get(s.profile)
    res = {"set": s.base, "out_base": p.out_base, "out_dir": p.out_dir,
           "profile": s.profile, "written": {}, "backups": {}, "checks": {},
           "notes": list(p.notes), "warnings": list(p.warnings)}

    # ---- colour + height ------------------------------------------------- #
    color_im = s.maps["color"].open_image() if "color" in s.maps else None
    color_rgb = height = height16 = None
    if color_im is not None:
        rgba = np.asarray(color_im.convert("RGBA"))
        color_rgb = rgba[..., :3]
        if prof and prof["height_in"] == "color.A":
            if color_im.mode in ("RGBA", "LA"):
                height = rgba[..., 3]
                if int(height.min()) == int(height.max()):
                    res["warnings"].append(
                        "colour alpha is constant %d - no height in it"
                        % int(height.min()))
                    height = None
            else:
                res["warnings"].append("profile expects height in colour alpha, "
                                       "but the colour map has no alpha")
    if "height" in s.maps:
        him = s.maps["height"].open_image()
        if him.mode in ("I;16", "I;16B", "I;16L", "I"):
            # Keep 16-bit height as 16-bit: it is the one map where the extra
            # precision is visible (stair-stepping in displacement / POM).
            height16 = np.asarray(him, dtype=np.uint16)
            height = (height16 >> 8).astype(np.uint8)   # 8-bit copy, for the checks
        else:
            height = np.asarray(him.convert("L"))

    # ---- normal ----------------------------------------------------------- #
    normal_im = s.maps["normal"].open_image() if "normal" in s.maps else None
    flip = bool(args.flip_green)
    if normal_im is not None and not args.flip_green and not args.no_flip_check:
        h_for_test = height if height is not None else None
        verdict, cx, cy = normal_handedness(
            np.asarray(normal_im.convert("RGB")).astype(np.float32) / 255.0,
            None if h_for_test is None else h_for_test.astype(np.float32) / 255.0)
        res["checks"]["normal_handedness"] = {
            "verdict": verdict, "corr_x": round(cx, 3), "corr_y": round(cy, 3)}
        if verdict == "gl":
            flip = True
            res["notes"].append("normal is OpenGL (Y+) - green flipped for UE")
        elif verdict is None:
            res["notes"].append("normal handedness not measurable - left as is")

    # ---- packed / loose channels -> SRO ------------------------------------ #
    chans = {}
    if "packed" in s.maps:
        pk = np.asarray(s.maps["packed"].open_image().convert("RGB"))
        order = prof["packed_order"] if prof else PROFILES["mra"]["packed_order"]
        for i, role in enumerate(order):
            if role:
                chans[role] = pk[..., i]
    for role in ("rough", "ao", "metal", "spec"):
        if role in s.maps and role not in chans:
            chans[role] = np.asarray(s.maps[role].open_image().convert("L"))

    sro_img = None
    metal_f = None
    if "sro" in p.outputs:
        sizes = {k: v.shape for k, v in chans.items()}
        target = max(sizes.values(), key=lambda t: t[0] * t[1]) if sizes else None
        if target is None:
            res["warnings"].append("no channels for the SRO")
        else:
            h, w = target
            f = {}
            defaults = []
            for role in ("metal", "spec", "rough", "ao"):
                if role in chans:
                    a = chans[role].astype(np.float32) / 255.0
                    if a.shape != target:
                        a, was = mp.match_size(a, target)
                        res["notes"].append("%s resampled %dx%d -> %dx%d"
                                            % (role, was[0], was[1], w, h))
                    f[role] = a
                else:
                    f[role] = np.full(target, mp.ASSEMBLE_DEFAULTS[role], np.float32)
                    defaults.append(role)
            # Same packing path as MRO Packer's Build. A constant input has no
            # range to fit, so auto-range is off for it: otherwise it lands on
            # the band floor rather than mid-band.
            pst = replace(st.resolved(), out_channel="R", link_split=False)
            if "spec" in defaults or float(f["spec"].std()) < 1e-6:
                pst = replace(pst, spec_auto_range=False, spec_in_lo=0.0, spec_in_hi=1.0)
            if "metal" in defaults or float(f["metal"].std()) < 1e-6:
                pst = replace(pst, metal_auto_range=False, metal_in_lo=0.0, metal_in_hi=1.0)
            packed, stats = mp.pack_channel(f["metal"], f["spec"], pst)
            ranges = mp.resolve_ranges(f["metal"], f["spec"], pst)[:2]
            metal_f = f["metal"]

            out = np.empty((h, w, 3), np.uint8)
            out[..., 0] = _u8(packed)
            # G and B are copied, not round-tripped through float: a 0..255 ->
            # float -> 0..255 trip is exact in theory and the copy makes it
            # exact in fact, which is what the test asserts.
            out[..., 1] = chans["rough"] if ("rough" in chans and chans["rough"].shape == target) \
                else _u8(f["rough"])
            out[..., 2] = chans["ao"] if ("ao" in chans and chans["ao"].shape == target) \
                else _u8(f["ao"])
            sro_img = Image.fromarray(out, "RGB")
            res["sro"] = {"defaults": defaults, "stats": stats,
                          "ranges": ranges, "settings": pst}
            for d in defaults:
                res["notes"].append("no %s source - default %s used"
                                    % (d, mp.ASSEMBLE_DEFAULTS[d]))

    # ---- metal-albedo gate, before any write ------------------------------- #
    # Same gate as MRO Packer, on the metal signal actually packed. For the
    # brick sets that is a constant 0, so the honest verdict is NO METAL.
    if metal_f is not None and color_rgb is not None and st.check_albedo:
        bc = color_rgb.astype(np.float32) / 255.0
        if bc.shape[:2] != metal_f.shape:
            bc, _ = mp.match_size(bc, metal_f.shape)
        src = (s.maps["packed"].label if "packed" in s.maps
               else s.maps["metal"].label if "metal" in s.maps else "none (metal = 0)")
        try:
            res["albedo"] = mp.albedo_gate(st, metal_f, bc, mask_source=src)
        except mp.AlbedoError as e:
            res["error"] = "ALBEDO FAIL: %s" % e
            return res

    if keep_images:
        # For the GUI preview: the exact pixels each output would get, so the
        # thumbnails are of the result, not of the source.
        imgs = {}
        if color_rgb is not None:
            imgs["color"] = color_rgb
        if height is not None:
            imgs["height"] = height
        if normal_im is not None:
            n = np.asarray(normal_im.convert("RGB"))
            if flip:
                n = n.copy()
                n[..., 1] = 255 - n[..., 1]
            imgs["normal"] = n
        if sro_img is not None:
            imgs["sro"] = np.asarray(sro_img)
        res["images"] = imgs

    if args.dry_run:
        res["dry"] = True
        return res

    # ---- write -------------------------------------------------------------- #
    os.makedirs(p.out_dir, exist_ok=True)

    def emit(key, img):
        path = p.outputs[key]
        bak = _write_png(img, path, st.backup, st.keep_backups)
        res["written"][key] = path
        if bak:
            res["backups"][key] = bak

    if color_rgb is not None and "color" in p.outputs:
        emit("color", Image.fromarray(np.ascontiguousarray(color_rgb), "RGB"))
    if "height" in p.outputs:
        if height16 is not None:
            emit("height", Image.fromarray(height16))   # uint16 -> I;16
        elif height is not None:
            emit("height", Image.fromarray(np.ascontiguousarray(height), "L"))
        else:
            res["warnings"].append("planned _H but no height data found - skipped")
            p.outputs.pop("height")
    if normal_im is not None and "normal" in p.outputs:
        if flip:
            a = np.asarray(normal_im.convert("RGB")).copy()
            a[..., 1] = 255 - a[..., 1]
            emit("normal", Image.fromarray(a, "RGB"))
        elif s.maps["normal"].ext == ".png" and normal_im.mode == "RGB":
            # Already a plain RGB PNG: byte copy, never re-encoded.
            path = p.outputs["normal"]
            os.makedirs(os.path.dirname(path), exist_ok=True)
            if os.path.exists(path) and st.backup:
                res["backups"]["normal"] = mp.make_backup(path, st.keep_backups)
            with open(path, "wb") as fh:
                fh.write(s.maps["normal"].read_bytes())
            res["written"]["normal"] = path
        else:
            # Drop an unused alpha (the brick normals carry a constant 255).
            emit("normal", normal_im.convert("RGB"))
    if sro_img is not None:
        emit("sro", sro_img)
        _stamp_sidecar(p, res, st)
    return res


def _stamp_sidecar(p: Plan, res: dict, st) -> None:
    out = p.outputs["sro"]
    folder = os.path.dirname(out)
    log = mp.read_backup_log(folder)
    rec = log.get(os.path.basename(out), {})
    info = res["sro"]
    rec["decode"] = mp.decode_record(info["settings"], info["ranges"])
    rec["written"] = datetime.now().isoformat(timespec="seconds")
    rec["converted"] = {
        "tool": "%s %s" % (TOOL, TOOL_VERSION),
        "source_set": p.src.base,
        "profile": p.src.profile,
        "sources": {k: v.label for k, v in p.src.maps.items()},
        "defaults": info["defaults"],
        "outputs": {k: os.path.basename(v) for k, v in p.outputs.items()},
    }
    if "albedo" in res:
        mp.stamp_albedo(rec, res["albedo"])
    if res["backups"].get("sro"):
        rec["latest_backup"] = os.path.basename(res["backups"]["sro"])
    log[os.path.basename(out)] = rec
    mp.write_backup_log(folder, log)


# --------------------------------------------------------------------------- #
#  Reporting
# --------------------------------------------------------------------------- #
def report(plans: List[Plan], results: List[dict], dry: bool) -> str:
    L = []
    L.append("=" * 72)
    L.append("%s %s   %s   %d set(s)" % (TOOL, TOOL_VERSION,
                                          "DRY RUN" if dry else "WRITE", len(plans)))
    L.append("=" * 72)
    for p, r in zip(plans, results):
        s = p.src
        L.append("")
        L.append("[%s] %s  ->  %s" % (s.profile.upper(), s.base, p.out_base))
        L.append("    from   %s" % s.origin)
        L.append("    to     %s" % p.out_dir)
        for role in ("color", "height", "normal", "packed", "rough", "ao", "metal", "spec"):
            if role in s.maps:
                L.append("    in     %-7s %s" % (role, s.maps[role].label))
        if s.profile in PROFILES:
            order = PROFILES[s.profile]["packed_order"]
            L.append("    packed %s = R:%s G:%s B:%s" % (s.profile.upper(), *order))
        for k in ("color", "height", "normal", "sro"):
            if k in p.outputs:
                what = {
                    "color": "colour RGB (alpha dropped)",
                    "height": "height (from colour alpha)" if "height" not in s.maps
                    else "height",
                    "normal": "normal",
                    "sro": "R spec+metal  G rough  B AO",
                }[k]
                L.append("    out    %-36s %s" % (os.path.basename(p.outputs[k]), what))
        chk = r.get("checks", {}).get("normal_handedness")
        if chk:
            L.append("    check  normal %s  (corr x %+.2f, y %+.2f)"
                     % ({"dx": "DirectX - UE native", "gl": "OpenGL - green flipped",
                         None: "not measurable"}[chk["verdict"]],
                        chk["corr_x"], chk["corr_y"]))
        if "sro" in r:
            st = r["sro"]["stats"]
            L.append("    check  SRO.R %s..%s (PS %d..%d)   bands: metal PS 180-255, "
                     "spec PS 115-140"
                     % (round(st["min"], 3), round(st["max"], 3),
                        round(st["min"] * 255), round(st["max"] * 255)))
        alb = r.get("albedo")
        if alb is not None:
            L.append("    check  albedo %s" % mp.albedo_verdict(alb))
        for n in r.get("notes", []):
            L.append("    note   %s" % n)
        for w in r.get("warnings", []):
            L.append("    !!     %s" % w)
        if r.get("error"):
            L.append("    ERROR  %s" % r["error"])
    L.append("")
    if dry:
        L.append("dry run - nothing was written")
    return "\n".join(L)


def manifest(plans: List[Plan], results: List[dict], root: str) -> dict:
    """What the Unreal import step needs: which files, which suffix, and where
    each set sits relative to the staging root - the import mirrors that
    subfolder under the /Game destination the user picks."""
    sets = []
    for p, r in zip(plans, results):
        if r.get("error"):
            continue
        files = r["written"] or (p.outputs if r.get("dry") else {})
        rel = os.path.relpath(p.out_dir, root)
        sets.append({
            "base": p.out_base,
            "staged_dir": p.out_dir,
            "rel_dir": "" if rel == "." else rel.replace("\\", "/"),
            "files": {k: v for k, v in files.items()},
            "source": p.src.base,
        })
    return {"tool": TOOL, "version": TOOL_VERSION,
            "manifest_version": MANIFEST_VERSION,
            "written": datetime.now().isoformat(timespec="seconds"),
            "sets": sets}


# --------------------------------------------------------------------------- #
#  CLI
# --------------------------------------------------------------------------- #
def build_parser():
    ap = argparse.ArgumentParser(prog=TOOL, description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("sources", nargs="+", help="folders and/or .zip files")
    ap.add_argument("--out", required=True, help="staging root")
    ap.add_argument("--profile", default="auto",
                    choices=["auto"] + sorted(PROFILES))
    ap.add_argument("--layout", default="per-set",
                    choices=["flat", "per-set", "category/per-set"])
    ap.add_argument("--category", default="")
    ap.add_argument("--rename", action="append", default=[], metavar="OLD=NEW")
    ap.add_argument("--prefix", default="T_")
    ap.add_argument("--color-suffix", default="D", choices=["D", "C"])
    ap.add_argument("--flip-green", action="store_true")
    ap.add_argument("--no-flip-check", action="store_true")
    ap.add_argument("--no-backup", action="store_true")
    ap.add_argument("--albedo-warn-only", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--json", metavar="PATH")
    ap.add_argument("--manifest", metavar="PATH")
    ap.add_argument("--version", action="version",
                    version="%s %s (mro_packer %s)" % (TOOL, TOOL_VERSION, mp.APP_VERSION))
    return ap


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    args.renames = {}
    for r in args.rename:
        if "=" not in r:
            print("bad --rename %r, expected OLD=NEW" % r, file=sys.stderr)
            return 2
        o, n = r.split("=", 1)
        args.renames[o.strip()] = n.strip()
    args.out = os.path.abspath(args.out)

    for s in args.sources:
        if not (os.path.isdir(s) or (os.path.isfile(s) and zipfile.is_zipfile(s))):
            print("not a folder or zip: %s" % s, file=sys.stderr)
            return 2

    sets = discover(args.sources)
    if not sets:
        print("no texture sets found", file=sys.stderr)
        return 2

    st = mp.PackSettings()
    st = replace(st, backup=not args.no_backup,
                 albedo_block=not args.albedo_warn_only)

    plans = [plan_set(s, args) for s in sets]
    dupes = {}
    for p in plans:
        dupes.setdefault(p.out_base.lower(), []).append(p.src.base)
    clash = {k: v for k, v in dupes.items() if len(v) > 1}
    if clash:
        for k, v in clash.items():
            print("two source sets map to the same output %s: %s" % (k, v),
                  file=sys.stderr)
        return 2

    results, rc = [], 0
    for p in plans:
        try:
            r = convert_set(p, args, st)
        except Exception as e:
            r = {"set": p.src.base, "error": "%s: %s" % (type(e).__name__, e),
                 "written": {}, "notes": [], "warnings": [], "checks": {}}
        if r.get("error"):
            rc = 1
        results.append(r)

    print(report(plans, results, args.dry_run))

    if args.json:
        def _safe(o):
            if isinstance(o, (np.floating, np.integer)):
                return o.item()
            if hasattr(o, "__dataclass_fields__"):
                return {k: getattr(o, k) for k in o.__dataclass_fields__}
            return str(o)
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump({"plans": [{"src": p.src.base, "out": p.out_base,
                                  "outputs": p.outputs} for p in plans],
                       "results": results}, f, indent=2, default=_safe)
    if args.manifest:
        with open(args.manifest, "w", encoding="utf-8") as f:
            json.dump(manifest(plans, results, args.out), f, indent=2)
        print("manifest: %s" % args.manifest)
    return rc


if __name__ == "__main__":
    sys.exit(main())
