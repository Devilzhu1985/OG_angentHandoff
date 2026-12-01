"""Mesh formats beyond FBX and glTF, for Mesh Importer.

Three routes, picked per extension:

  native   FBX and OBJ. Unreal reads them itself. OBJ has no axis or unit info;
           its textures are named in the .mtl next to it.
  gltf     glTF / GLB. gltf_to_fbx, no Blender needed.
  blender  USD / USDA / USDC / USDZ, Alembic, STL, PLY, DAE, .blend. Blender
           (found on this machine, never bundled) reads the file and writes a
           glTF, which then takes the glTF route - so materials, textures,
           metallicFactor and normal direction are handled exactly the same.

Measured, not assumed (UE 5.8.3, Blender 5.2.1, 2026-10-30):
  * UE's OBJ import keeps the file's numbers as centimetres and puts OBJ Y
    along -Y: a Y-up OBJ lies on its back. import_rotation roll +90 stands it
    up (Y -> Z). TCom's ruin OBJ: 361 x 140 x 138 file units = cm.
  * But not every OBJ is Y-up: that same TCom scan is Z-up (its own preview and
    its face normals agree), and rolling it laid it on its side. OBJ has no
    field that says which, so the artist picks it per row - Y by default.
  * Interchange OBJ creates materials it is told not to. The importer deletes
    them (in memory) and uses its own MIs.
  * UE's own glTF and USD importers are switched off in this project, so they
    can't be the route.
  * FAB's usdz normal is the green-flipped twin of its glTF one, and Blender's
    export tangents say OpenGL: flipping it gives the glTF's DirectX map.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Dict, List, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

NATIVE = (".fbx", ".obj")
GLTF = (".gltf", ".glb")
BLENDER = (".usd", ".usda", ".usdc", ".usdz", ".abc", ".stl", ".ply", ".dae", ".blend")
ALL = NATIVE + GLTF + BLENDER
# Same folder + same name means the same mesh twice: earliest here wins.
PRIORITY = (".fbx", ".gltf", ".glb", ".usdz", ".usd", ".usdc", ".usda", ".obj", ".abc",
            ".blend", ".dae", ".ply", ".stl")

# Formats that need software the user may not have, said plainly.
UNSUPPORTED = {
    ".max": "3ds Max scene - export FBX from Max",
    ".ma": "Maya scene - export FBX from Maya", ".mb": "Maya scene - export FBX from Maya",
    ".c4d": "Cinema 4D scene - export FBX from C4D",
    ".3ds": "old 3ds Max format - export FBX instead",
    ".skp": "SketchUp - export FBX instead", ".ztl": "ZBrush tool - export FBX or OBJ",
    ".zpr": "ZBrush project - export FBX or OBJ", ".spp": "Substance Painter project",
    ".sbsar": "Substance material, not a mesh", ".x3d": "export FBX instead",
}

BLENDER_TIMEOUT = 1800
# Blender asks before it finds out a file is too much. Over this, say so first.
BLENDER_WARN_BYTES = 2 * 1024 ** 3

# The axis that points up in an OBJ, and the import roll that stands it up
# in UE. Y-up is the common case (Maya, Max export, Blender default, ZBrush);
# scanned assets are often Z-up.
UP_AXES = ("Y", "Z")
OBJ_ROTATION = {"Y": (90.0, 0.0, 0.0), "Z": None}
OBJ_Y_UP_ROTATION = OBJ_ROTATION["Y"]


def route(ext: str) -> str:
    ext = ext.lower()
    if ext in NATIVE:
        return "native"
    if ext in GLTF:
        return "gltf"
    if ext in BLENDER:
        return "blender"
    return ""


# --------------------------------------------------------------------------- #
#  Blender
# --------------------------------------------------------------------------- #
def _version_key(path: str) -> Tuple[int, ...]:
    m = re.search(r"Blender\s*([\d.]+)", path, re.I)
    return tuple(int(x) for x in m.group(1).split(".") if x.isdigit()) if m else (0,)


def find_blender(preferred: str = "") -> Optional[str]:
    """blender.exe: the one the user picked, else the newest in the usual places."""
    if preferred and os.path.isfile(preferred):
        return preferred
    hits = []
    for base in (os.environ.get("ProgramFiles", r"C:\Program Files"),
                 os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                 os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs")):
        root = os.path.join(base, "Blender Foundation")
        try:
            for d in os.listdir(root):
                p = os.path.join(root, d, "blender.exe")
                if os.path.isfile(p):
                    hits.append(p)
        except OSError:
            pass
    steam = os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                         "Steam", "steamapps", "common", "Blender", "blender.exe")
    if os.path.isfile(steam):
        hits.append(steam)
    w = shutil.which("blender")
    if w:
        hits.append(w)
    return max(hits, key=_version_key) if hits else None


class ConvertError(Exception):
    """Can't convert this file. The message is meant for the artist."""


def blender_to_gltf(src: str, out_dir: str, stem: str, blender: str,
                    timeout: int = BLENDER_TIMEOUT) -> Dict:
    """Run Blender in the background: src -> out_dir/<stem>.gltf.
    Returns Blender's report: {meshes, triangles, images, procedural}."""
    script = os.path.join(getattr(sys, "_MEIPASS", HERE), "blender_export.py")
    if not os.path.isfile(script):
        raise ConvertError("blender_export.py is missing next to the tool")
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, stem + ".gltf")
    fd, report = tempfile.mkstemp(prefix="blender_", suffix=".json", dir=out_dir)
    os.close(fd)
    os.remove(report)
    cmd = [blender, "--background", "--factory-startup", "--python", script, "--",
           src, out, report]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, errors="replace",
                           timeout=timeout, creationflags=_CREATE_NO_WINDOW)
    except subprocess.TimeoutExpired:
        raise ConvertError("Blender took over %d minutes - is the file very large?"
                           % (timeout // 60))
    except OSError as e:
        raise ConvertError("couldn't start Blender (%s)" % e)
    if not os.path.isfile(report):
        tail = (r.stdout or "")[-400:].strip().splitlines()
        raise ConvertError("Blender stopped without a result (exit %s)%s" % (
            r.returncode, (": " + tail[-1]) if tail else ""))
    with open(report, encoding="utf-8") as f:
        rep = json.load(f)
    os.remove(report)
    if not rep.get("ok"):
        raise ConvertError("Blender couldn't read it - %s" % rep.get("error", "unknown error"))
    rep["gltf"] = out
    return rep


# --------------------------------------------------------------------------- #
#  OBJ
# --------------------------------------------------------------------------- #
def _tokens(line: str) -> List[str]:
    return line.split()


def _map_path(args: List[str]) -> str:
    """The file at the end of a map_* line, after any -options."""
    out, skip = [], 0
    for i, a in enumerate(args):
        if skip:
            skip -= 1
            continue
        if a.startswith("-") and not out:
            skip = {"-o": 3, "-s": 3, "-t": 3, "-mm": 2}.get(a, 1)
            continue
        out.append(a)
    return " ".join(out)


def read_mtl(path: str) -> Dict[str, Dict[str, str]]:
    """{material: {role: image path}} - only the maps this tool uses."""
    roles = {"map_kd": "color", "map_bump": "normal", "bump": "normal", "norm": "normal",
             "map_kn": "normal", "map_pr": "rough", "map_pm": "metal", "map_ka": "ao",
             "map_d": None}
    out, cur = {}, None
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                t = _tokens(line)
                if not t:
                    continue
                key = t[0].lower()
                if key == "newmtl":
                    cur = " ".join(t[1:]) or "material"
                    out.setdefault(cur, {})
                elif cur is not None and key in roles and roles[key] and len(t) > 1:
                    p = _map_path(t[1:]).replace("\\", "/")
                    full = os.path.normpath(os.path.join(os.path.dirname(path), p))
                    if not os.path.isfile(full):
                        alt = os.path.join(os.path.dirname(path), os.path.basename(p))
                        full = alt if os.path.isfile(alt) else full
                    out[cur].setdefault(roles[key], full)
    except OSError:
        return {}
    return out


def scan_obj(path: str, max_bytes: int = 8 * 1024 ** 2) -> Dict:
    """Material libraries and names an OBJ uses. Reads the head and tail only:
    a photogrammetry OBJ can be 20 GB, and mtllib / usemtl sit at the ends."""
    libs, mats = [], []
    size = os.path.getsize(path)
    chunks = []
    with open(path, "rb") as f:
        chunks.append(f.read(max_bytes))
        if size > 2 * max_bytes:
            f.seek(size - max_bytes)
            chunks.append(f.read())
        elif size > max_bytes:
            chunks.append(f.read())
    for chunk in chunks:
        for raw in chunk.splitlines():
            if raw[:6] not in (b"mtllib", b"usemtl"):
                continue
            line = raw.decode("utf-8", "replace").strip()
            t = line.split(None, 1)
            if len(t) < 2:
                continue
            if t[0] == "mtllib":
                libs.append(t[1].strip())
            elif t[0] == "usemtl" and t[1].strip() not in mats:
                mats.append(t[1].strip())
    folder = os.path.dirname(path)
    found = {}
    for lib in libs:
        p = os.path.join(folder, lib.replace("\\", "/"))
        if not os.path.isfile(p):
            p = os.path.join(folder, os.path.basename(lib))
        if os.path.isfile(p):
            for k, v in read_mtl(p).items():
                found.setdefault(k, v)
    return {"libs": libs, "materials": mats, "maps": found, "bytes": size,
            "partial": size > 2 * max_bytes}
