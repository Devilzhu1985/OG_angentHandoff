"""glTF / GLB -> FBX, for Mesh Importer. numpy + Pillow only, no Blender.

Why convert at all: this engine build ships the Interchange glTF translator but
has it switched off (Interchange.FeatureFlags.Import.GLTF = false), and that is
a project-wide editor setting - not something a tool should flip. FBX is the
path that is already proven here, so a glTF is rewritten as an FBX and the rest
of the import does not know the difference.

What a glTF carries that a file name does not, and this module keeps:

* WHICH texture is which, per material - read from the material, not guessed
  from "_orm" in a name.
* metallicFactor / roughnessFactor. FAB's glTF ORMs have blue = 255 everywhere
  and rely on metallicFactor 0 to mean "not metal". Packing the texture alone
  turns a concrete staircase into solid metal.
* The direction green points. The glTF spec says image-up (OpenGL), but FAB's
  conversion flips the image and V without flipping green, so its maps point
  image-down. The TANGENT attribute says which: green follows the bitangent.
  Measured on FAB 13438 against its height map, the two agree on both variants.

UVs: glTF has V running down from the top-left, FBX has V running up. The FBX
gets 1 - v and UE flips it back on import, so the glTF's own images line up
exactly. Mixing this mesh with another variant's images would not: FAB's "high"
(FBX) images are upside down relative to its glTF ones.
"""
import base64
import json
import os
import re
import struct
import urllib.parse

import numpy as np
from PIL import Image

Image.MAX_IMAGE_PIXELS = None

M_TO_CM = 100.0          # glTF is metres; the FBX declares centimetres
WRAP = 96                # values per line in the ASCII FBX

_COMPONENT = {5120: ("i1", 1), 5121: ("u1", 1), 5122: ("<i2", 2), 5123: ("<u2", 2),
              5125: ("<u4", 4), 5126: ("<f4", 4)}
_COUNT = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}
_NORM_DIV = {5120: 127.0, 5121: 255.0, 5122: 32767.0, 5123: 65535.0}

# Required extensions that only add data this tool can ignore safely.
_HARMLESS = {"KHR_materials_unlit", "KHR_materials_emissive_strength", "KHR_mesh_quantization",
             "KHR_materials_ior", "KHR_materials_specular"}
_MIME_EXT = {"image/png": ".png", "image/jpeg": ".jpg"}


class GltfError(Exception):
    """This file can't be converted. The message is written for the artist."""


# --------------------------------------------------------------------------- #
#  Reading
# --------------------------------------------------------------------------- #
def _read_glb(path):
    with open(path, "rb") as f:
        data = f.read()
    if len(data) < 20 or data[:4] != b"glTF":
        raise GltfError("not a GLB file")
    version = struct.unpack_from("<I", data, 4)[0]
    if version != 2:
        raise GltfError("GLB version %d - only glTF 2.0 is supported" % version)
    pos, j, bin_chunk = 12, None, b""
    while pos + 8 <= len(data):
        size, kind = struct.unpack_from("<I4s", data, pos)
        body = data[pos + 8:pos + 8 + size]
        if kind == b"JSON":
            j = json.loads(body.decode("utf-8"))
        elif kind == b"BIN\x00":
            bin_chunk = body
        pos += 8 + size
    if j is None:
        raise GltfError("GLB has no JSON chunk")
    return j, bin_chunk


def _data_uri(uri):
    head, _, body = uri.partition(",")
    return base64.b64decode(body) if ";base64" in head else urllib.parse.unquote_to_bytes(body)


def _load(path):
    """(json, [buffer bytes], folder relative URIs resolve against)."""
    folder = os.path.dirname(os.path.abspath(path))
    if path.lower().endswith(".glb"):
        j, bin_chunk = _read_glb(path)
    else:
        try:
            with open(path, encoding="utf-8-sig") as f:
                j = json.load(f)
        except ValueError as e:
            raise GltfError("not valid glTF JSON (%s)" % e)
        bin_chunk = b""
    version = str((j.get("asset") or {}).get("version", ""))
    if not version.startswith("2"):
        raise GltfError("glTF version %s - only 2.0 is supported" % (version or "unknown"))
    blocked = [e for e in j.get("extensionsRequired", []) if e not in _HARMLESS
               and e != "KHR_texture_transform"]
    if blocked:
        raise GltfError("needs %s, which isn't supported - export it again without "
                        "compression" % ", ".join(blocked))
    buffers = []
    for b in j.get("buffers", []):
        uri = b.get("uri")
        if uri is None:
            buffers.append(bin_chunk)
        elif uri.startswith("data:"):
            buffers.append(_data_uri(uri))
        else:
            p = os.path.join(folder, urllib.parse.unquote(uri))
            if not os.path.isfile(p):
                raise GltfError("missing %s next to the glTF" % uri)
            with open(p, "rb") as f:
                buffers.append(f.read())
    return j, buffers, folder


def _accessor(j, buffers, index):
    a = j["accessors"][index]
    if "sparse" in a:
        raise GltfError("sparse accessors aren't supported")
    fmt, size = _COMPONENT[a["componentType"]]
    n = _COUNT.get(a["type"])
    if n is None:
        raise GltfError("unexpected accessor type %s" % a["type"])
    count = a["count"]
    if "bufferView" not in a:
        return np.zeros((count, n), np.float32)
    v = j["bufferViews"][a["bufferView"]]
    offset = v.get("byteOffset", 0) + a.get("byteOffset", 0)
    elem = size * n
    stride = v.get("byteStride") or elem
    if stride < elem:
        raise GltfError("broken buffer view")
    buf = buffers[v.get("buffer", 0)]
    if stride == elem:
        out = np.frombuffer(buf, fmt, count * n, offset).reshape(count, n).copy()
    else:
        # Interleaved: pick the bytes out. A record dtype sized to the stride
        # would read past the end of the buffer on the last vertex.
        raw = np.frombuffer(buf, np.uint8, stride * (count - 1) + elem, offset)
        picks = np.arange(count)[:, None] * stride + np.arange(elem)
        out = np.frombuffer(raw[picks].tobytes(), fmt).reshape(count, n).copy()
    if a.get("normalized") and a["componentType"] in _NORM_DIV:
        out = np.maximum(out.astype(np.float64) / _NORM_DIV[a["componentType"]], -1.0)
    return out


def _node_matrix(n):
    if "matrix" in n:
        return np.array(n["matrix"], np.float64).reshape(4, 4).T     # column major
    t = n.get("translation", (0, 0, 0))
    x, y, z, w = n.get("rotation", (0, 0, 0, 1))
    s = n.get("scale", (1, 1, 1))
    r = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                  [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                  [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    m = np.eye(4)
    m[:3, :3] = r * np.array(s, np.float64)
    m[:3, 3] = t
    return m


def _mesh_nodes(j):
    """(mesh index, world matrix) for every node of the scene."""
    nodes = j.get("nodes", [])
    scenes = j.get("scenes", [])
    if scenes:
        roots = scenes[j.get("scene", 0)].get("nodes", [])
    else:
        children = {c for n in nodes for c in n.get("children", [])}
        roots = [i for i in range(len(nodes)) if i not in children]
    stack = [(i, np.eye(4)) for i in reversed(roots)]
    while stack:
        i, parent = stack.pop()
        n = nodes[i]
        world = parent @ _node_matrix(n)
        if "mesh" in n:
            yield n["mesh"], world
        for c in reversed(n.get("children", [])):
            stack.append((c, world))


def _triangles(prim, j, buffers, count):
    mode = prim.get("mode", 4)
    if "indices" in prim:
        idx = _accessor(j, buffers, prim["indices"]).ravel().astype(np.int64)
    else:
        idx = np.arange(count, dtype=np.int64)
    if mode == 4:
        return idx[:len(idx) // 3 * 3].reshape(-1, 3)
    if mode == 5:                                             # strip
        t = np.stack([idx[:-2], idx[1:-1], idx[2:]], 1)
        t[1::2] = t[1::2][:, [1, 0, 2]]
        return t
    if mode == 6:                                             # fan
        return np.stack([np.full(len(idx) - 2, idx[0]), idx[1:-1], idx[2:]], 1)
    return None


def _smooth_normals(p, tri):
    n = np.zeros_like(p)
    face = np.cross(p[tri[:, 1]] - p[tri[:, 0]], p[tri[:, 2]] - p[tri[:, 0]])
    for c in range(3):
        np.add.at(n, tri[:, c], face)
    return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)


def _green_votes(p, n, t, uv, tri):
    """(down, total): triangles whose bitangent runs along +V, which is
    image-down. Green follows the bitangent, so `down` means DirectX."""
    e1 = p[tri[:, 1]] - p[tri[:, 0]]
    e2 = p[tri[:, 2]] - p[tri[:, 0]]
    d1 = uv[tri[:, 1]] - uv[tri[:, 0]]
    d2 = uv[tri[:, 2]] - uv[tri[:, 0]]
    det = d1[:, 0] * d2[:, 1] - d1[:, 1] * d2[:, 0]
    keep = np.abs(det) > 1e-12
    dp_dv = (d1[keep, 0:1] * e2[keep] - d2[keep, 0:1] * e1[keep]) / det[keep, None]
    v0 = tri[keep, 0]
    bitangent = np.cross(n[v0], t[v0, :3]) * t[v0, 3:4]
    return int(((bitangent * dp_dv).sum(1) > 0).sum()), int(len(dp_dv))


def _gather(j, buffers):
    """Every primitive baked into one mesh, in centimetres."""
    pos, nrm, uv0, uv1, tris, mats = [], [], [], [], [], []
    base = 0
    slots = []                      # glTF material index per slot; None = no material
    votes = {}                      # slot -> [down, total]
    notes = []
    meshes = j.get("meshes", [])
    for mesh_i, world in _mesh_nodes(j):
        linear = world[:3, :3]
        cofactor = np.linalg.inv(linear).T
        mirrored = np.linalg.det(linear) < 0
        for prim in meshes[mesh_i].get("primitives", []):
            attrs = prim.get("attributes", {})
            if "POSITION" not in attrs:
                continue
            local = _accessor(j, buffers, attrs["POSITION"]).astype(np.float64)
            tri = _triangles(prim, j, buffers, len(local))
            if tri is None or not len(tri):
                notes.append("skipped a non-triangle primitive")
                continue
            if "JOINTS_0" in attrs:
                notes.append("skinned mesh - imported as a static mesh in its bind pose")
            m = prim.get("material")
            if m not in slots:
                slots.append(m)
            slot = slots.index(m)

            if "NORMAL" in attrs:
                local_n = _accessor(j, buffers, attrs["NORMAL"]).astype(np.float64)
            else:
                local_n = _smooth_normals(local, tri)
            if "TEXCOORD_0" in attrs:
                uv = _accessor(j, buffers, attrs["TEXCOORD_0"]).astype(np.float64)
                if "TANGENT" in attrs:
                    down, total = _green_votes(local, local_n,
                                               _accessor(j, buffers, attrs["TANGENT"]).astype(
                                                   np.float64), uv, tri)
                    v = votes.setdefault(slot, [0, 0])
                    v[0] += down
                    v[1] += total
            else:
                uv = np.zeros((len(local), 2))
            second = (_accessor(j, buffers, attrs["TEXCOORD_1"]).astype(np.float64)
                      if "TEXCOORD_1" in attrs else None)

            world_n = local_n @ cofactor.T
            world_n /= np.maximum(np.linalg.norm(world_n, axis=1, keepdims=True), 1e-12)
            if mirrored:                       # a negative scale turns faces inside out
                tri = tri[:, [0, 2, 1]]
            pos.append((local @ linear.T + world[:3, 3]) * M_TO_CM)
            nrm.append(world_n)
            uv0.append(uv)
            uv1.append(second)
            tris.append(tri + base)
            mats.append(np.full(len(tri), slot, np.int64))
            base += len(local)
    if not pos:
        raise GltfError("no triangle mesh in the file")
    has_second = all(u is not None for u in uv1)
    return dict(pos=np.concatenate(pos), nrm=np.concatenate(nrm), uv0=np.concatenate(uv0),
                uv1=np.concatenate(uv1) if has_second else None,
                tri=np.concatenate(tris), mat=np.concatenate(mats),
                slots=slots, votes=votes, notes=sorted(set(notes)))


# --------------------------------------------------------------------------- #
#  FBX (ASCII 7.4)
# --------------------------------------------------------------------------- #
# Letters, digits and _ only: the importer matches instances to slots by this
# name, and Unreal sanitises anything else on the way in.
_NAME_BAD = re.compile(r'[^A-Za-z0-9_]+')


def _name(text, fallback):
    return (_NAME_BAD.sub("_", text or "").strip("_") or fallback)[:64]


def _array(f, label, values, indent, fmt):
    v = np.asarray(values).ravel()
    f.write('%s%s: *%d {\n%s\ta: ' % (indent, label, len(v), indent))
    pad = ",\n%s\t" % indent
    lines = []
    for i in range(0, len(v), WRAP):
        lines.append(",".join(fmt % x for x in v[i:i + WRAP].tolist()))
    f.write(pad.join(lines))
    f.write('\n%s}\n' % indent)


def _layer_uv(f, index, name, uv, tri):
    """FBX V runs up, glTF V runs down."""
    flipped = np.stack([uv[:, 0], 1.0 - uv[:, 1]], 1)
    f.write('\t\tLayerElementUV: %d {\n\t\t\tVersion: 101\n\t\t\tName: "%s"\n'
            '\t\t\tMappingInformationType: "ByPolygonVertex"\n'
            '\t\t\tReferenceInformationType: "IndexToDirect"\n' % (index, name))
    _array(f, "UV", flipped, "\t\t\t", "%.7f")
    _array(f, "UVIndex", tri, "\t\t\t", "%d")
    f.write('\t\t}\n')


def write_fbx(path, geo, name, material_names):
    pos, inverse = np.unique(np.round(geo["pos"], 5), axis=0, return_inverse=True)
    inverse = np.asarray(inverse).ravel()         # numpy 2 keeps the input's shape here
    tri = geo["tri"]
    corners = inverse[tri].copy()
    corners[:, 2] = -corners[:, 2] - 1            # FBX ends each polygon on ~index
    name = _name(name, "Mesh")
    GEO, MODEL, MAT = 1000000, 2000000, 3000000
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write('; FBX 7.4.0 project file\n; Written by Mesh Importer from glTF\n\n'
                'FBXHeaderExtension:  {\n\tFBXHeaderVersion: 1003\n\tFBXVersion: 7400\n'
                '\tCreator: "Mesh Importer"\n}\n')
        f.write('GlobalSettings:  {\n\tVersion: 1000\n\tProperties70:  {\n')
        for key, kind, value in (("UpAxis", "int", 1), ("UpAxisSign", "int", 1),
                                 ("FrontAxis", "int", 2), ("FrontAxisSign", "int", 1),
                                 ("CoordAxis", "int", 0), ("CoordAxisSign", "int", 1),
                                 ("OriginalUpAxis", "int", 1), ("OriginalUpAxisSign", "int", 1)):
            f.write('\t\tP: "%s", "%s", "Integer", "",%d\n' % (key, kind, value))
        f.write('\t\tP: "UnitScaleFactor", "double", "Number", "",1\n'
                '\t\tP: "OriginalUnitScaleFactor", "double", "Number", "",1\n\t}\n}\n')
        f.write('Definitions:  {\n\tVersion: 100\n\tCount: %d\n' % (3 + len(material_names)))
        for kind, n in (("GlobalSettings", 1), ("Geometry", 1), ("Model", 1),
                        ("Material", len(material_names))):
            f.write('\tObjectType: "%s" {\n\t\tCount: %d\n\t}\n' % (kind, n))
        f.write('}\nObjects:  {\n\tGeometry: %d, "Geometry::%s", "Mesh" {\n' % (GEO, name))
        _array(f, "Vertices", pos, "\t\t", "%.5f")
        _array(f, "PolygonVertexIndex", corners, "\t\t", "%d")
        f.write('\t\tGeometryVersion: 124\n\t\tLayerElementNormal: 0 {\n\t\t\tVersion: 101\n'
                '\t\t\tName: ""\n\t\t\tMappingInformationType: "ByPolygonVertex"\n'
                '\t\t\tReferenceInformationType: "Direct"\n')
        _array(f, "Normals", geo["nrm"][tri], "\t\t\t", "%.6f")
        f.write('\t\t}\n')
        _layer_uv(f, 0, "UVMap", geo["uv0"], tri)
        layers = ["LayerElementNormal", "LayerElementMaterial", "LayerElementUV"]
        if geo["uv1"] is not None:
            _layer_uv(f, 1, "UVMap1", geo["uv1"], tri)
        f.write('\t\tLayerElementMaterial: 0 {\n\t\t\tVersion: 101\n\t\t\tName: ""\n'
                '\t\t\tMappingInformationType: "ByPolygon"\n'
                '\t\t\tReferenceInformationType: "IndexToDirect"\n')
        _array(f, "Materials", geo["mat"], "\t\t\t", "%d")
        f.write('\t\t}\n\t\tLayer: 0 {\n\t\t\tVersion: 100\n')
        for t in layers:
            f.write('\t\t\tLayerElement:  {\n\t\t\t\tType: "%s"\n\t\t\t\tTypedIndex: 0\n'
                    '\t\t\t}\n' % t)
        f.write('\t\t}\n')
        if geo["uv1"] is not None:
            f.write('\t\tLayer: 1 {\n\t\t\tVersion: 100\n\t\t\tLayerElement:  {\n'
                    '\t\t\t\tType: "LayerElementUV"\n\t\t\t\tTypedIndex: 1\n\t\t\t}\n\t\t}\n')
        f.write('\t}\n\tModel: %d, "Model::%s", "Mesh" {\n\t\tVersion: 232\n'
                '\t\tProperties70:  {\n\t\t\tP: "DefaultAttributeIndex", "int", "Integer", "",0\n'
                '\t\t}\n\t\tShading: T\n\t\tCulling: "CullingOff"\n\t}\n' % (MODEL, name))
        for i, m in enumerate(material_names):
            f.write('\tMaterial: %d, "Material::%s", "" {\n\t\tVersion: 102\n'
                    '\t\tShadingModel: "phong"\n\t\tMultiLayer: 0\n\t}\n' % (MAT + i, m))
        f.write('}\nConnections:  {\n\tC: "OO",%d,0\n\tC: "OO",%d,%d\n' % (MODEL, GEO, MODEL))
        for i in range(len(material_names)):
            f.write('\tC: "OO",%d,%d\n' % (MAT + i, MODEL))
        f.write('}\n')


# --------------------------------------------------------------------------- #
#  Materials -> texture files
# --------------------------------------------------------------------------- #
def _image_file(j, buffers, folder, tex_index, out_dir):
    """Path of the image behind a texture, unpacking embedded ones to out_dir."""
    tex = j.get("textures", [])[tex_index]
    src = tex.get("source")
    if src is None:
        raise GltfError("a texture has no plain image source (WebP / KTX aren't supported)")
    img = j["images"][src]
    uri = img.get("uri")
    if uri and not uri.startswith("data:"):
        p = os.path.join(folder, urllib.parse.unquote(uri))
        if not os.path.isfile(p):
            raise GltfError("missing texture %s" % uri)
        return os.path.normpath(p)
    if uri:
        head = uri.split(",", 1)[0]
        mime = head[5:].split(";")[0]
        data = _data_uri(uri)
    else:
        v = j["bufferViews"][img["bufferView"]]
        off = v.get("byteOffset", 0)
        data = bytes(buffers[v.get("buffer", 0)][off:off + v["byteLength"]])
        mime = img.get("mimeType", "")
    ext = _MIME_EXT.get(mime)
    if not ext:
        raise GltfError("embedded image type %s isn't supported" % (mime or "unknown"))
    p = os.path.join(out_dir, "image_%03d%s" % (src, ext))
    with open(p, "wb") as f:
        f.write(data)
    return p


def _orm_map(pbr, occ_ref, j, buffers, folder, out_dir, stem, notes):
    """A file whose R,G,B really are AO, roughness, metal - or None.

    Handed through untouched when the texture already says all that. Rebuilt
    when the factors change its meaning, or when AO lives elsewhere.
    """
    mr_ref = pbr.get("metallicRoughnessTexture")
    metal = float(pbr.get("metallicFactor", 1.0))
    rough = float(pbr.get("roughnessFactor", 1.0))
    if mr_ref is None and occ_ref is None:
        return None
    mr_path = _image_file(j, buffers, folder, mr_ref["index"], out_dir) if mr_ref else None
    occ_path = _image_file(j, buffers, folder, occ_ref["index"], out_dir) if occ_ref else None
    if mr_path and mr_path == occ_path and metal == 1.0 and rough == 1.0:
        return mr_path

    base = Image.open(mr_path or occ_path).convert("RGB")
    w, h = base.size
    src = np.asarray(base)
    out = np.empty((h, w, 3), np.uint8)
    if mr_path:
        out[..., 1] = np.clip(src[..., 1] * rough + 0.5, 0, 255).astype(np.uint8)
        out[..., 2] = np.clip(src[..., 2] * metal + 0.5, 0, 255).astype(np.uint8)
    else:
        out[..., 1] = int(round(255 * min(rough, 1.0)))
        out[..., 2] = int(round(255 * min(metal, 1.0)))
    if occ_path == mr_path:
        out[..., 0] = src[..., 0]
    elif occ_path:
        occ = Image.open(occ_path).convert("RGB")
        if occ.size != (w, h):
            occ = occ.resize((w, h), Image.BILINEAR)
        out[..., 0] = np.asarray(occ)[..., 0]
    else:
        out[..., 0] = 255
    if metal == 0.0 and mr_path:
        notes.append("metallicFactor 0: blue of the ORM ignored, not metal")
    p = os.path.join(out_dir, stem + "_orm.png")
    Image.fromarray(out, "RGB").save(p)
    return p


def _slot_info(j, buffers, folder, out_dir, gltf_index, position, votes):
    mats = j.get("materials", [])
    m = mats[gltf_index] if gltf_index is not None else {}
    name = _name(m.get("name"), "Material_%d" % position)
    stem = "slot%d" % position
    pbr = m.get("pbrMetallicRoughness", {})
    notes = []
    info = dict(name=name, color=None, normal=None, orm=None, flip_green=False, notes=notes)

    if "baseColorTexture" in pbr:
        info["color"] = _image_file(j, buffers, folder, pbr["baseColorTexture"]["index"], out_dir)
        if any(abs(c - 1.0) > 1e-3 for c in pbr.get("baseColorFactor", (1, 1, 1, 1))[:3]):
            notes.append("baseColorFactor tint not baked in")
    if "normalTexture" in m:
        info["normal"] = _image_file(j, buffers, folder, m["normalTexture"]["index"], out_dir)
        down, total = votes.get(position, (0, 0))
        if total:
            info["flip_green"] = down * 2 < total
            notes.append("normal green: tangents say %s" % ("OpenGL, flipped for UE"
                         if info["flip_green"] else "DirectX, left as is"))
        else:
            info["flip_green"] = True          # the spec's convention
            notes.append("normal green: no tangents, assumed OpenGL, flipped for UE")
    info["orm"] = _orm_map(pbr, m.get("occlusionTexture"), j, buffers, folder, out_dir, stem,
                           notes)
    if info["orm"] is None:
        notes.append("no metallic / roughness map - Surface map left at the parent's default")
    if m.get("alphaMode") in ("MASK", "BLEND"):
        notes.append("alpha %s - parent material may need changing" % m["alphaMode"])
    if m.get("emissiveTexture"):
        notes.append("emissive map not imported")
    refs = [pbr.get("baseColorTexture"), m.get("normalTexture")]
    if any(r and "KHR_texture_transform" in r.get("extensions", {}) for r in refs):
        notes.append("texture transform (tiling / offset) not applied")
    return info


def convert(path, out_dir, name=None):
    """Write <out_dir>/<name>.fbx and return what's needed to import it:

        {"fbx": path, "triangles": n, "notes": [...],
         "slots": [{"name", "color", "normal", "orm", "flip_green", "notes"}, ...]}

    `slots` are in FBX material order, so entry i is material slot i.
    Raises GltfError with a message meant for the artist.
    """
    os.makedirs(out_dir, exist_ok=True)
    name = name or os.path.splitext(os.path.basename(path))[0]
    try:
        j, buffers, folder = _load(path)
        geo = _gather(j, buffers)
        slots = [_slot_info(j, buffers, folder, out_dir, g, i, geo["votes"])
                 for i, g in enumerate(geo["slots"])]
    except GltfError:
        raise
    except (KeyError, IndexError, ValueError, OSError, struct.error) as e:
        raise GltfError("couldn't read it (%s: %s)" % (type(e).__name__, e))
    seen = {}
    for s in slots:                             # FBX material names must be unique
        n = seen.get(s["name"], 0)
        seen[s["name"]] = n + 1
        if n:
            s["name"] = "%s_%d" % (s["name"], n)
    fbx = os.path.join(out_dir, name + ".fbx")
    write_fbx(fbx, geo, name, [s["name"] for s in slots])
    # Everything this file refers to belongs to it: the name-based pairing must
    # not hand these images to another mesh, or report them as unmatched.
    files = []
    for img in j.get("images", []):
        uri = img.get("uri")
        if uri and not uri.startswith("data:"):
            files.append(os.path.normpath(os.path.join(folder, urllib.parse.unquote(uri))))
    used = {os.path.normcase(s[k]) for s in slots for k in ("color", "normal", "orm") if s[k]}
    notes = list(geo["notes"])
    if not any(s["orm"] for s in slots):       # a rebuilt ORM hides what fed it
        for p in files:
            if os.path.normcase(p) not in used:
                notes.append("not used by any material: %s" % os.path.basename(p))
    return dict(fbx=fbx, triangles=len(geo["tri"]), notes=notes, slots=slots, images=files)
