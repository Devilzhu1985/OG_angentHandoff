"""glTF / GLB input: gltf_to_fbx and how mesh_import uses it."""
import base64
import io
import json
import os
import re
import shutil
import struct
import sys
import tempfile
import zipfile

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import gltf_to_fbx as g      # noqa: E402
import mesh_import as mi     # noqa: E402

PASS = FAIL = 0


def check(name, cond, got=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("  ok   %s" % name)
    else:
        FAIL += 1
        print("  FAIL %s  got=%r" % (name, got))


# A quad in the XY plane, facing +Z, with image-style UVs (v down).
POS = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]], np.float32)
NRM = np.tile(np.array([[0, 0, 1]], np.float32), (4, 1))
UV = np.array([[0, 1], [1, 1], [1, 0], [0, 0]], np.float32)
TAN_UP = np.array([[1, 0, 0, 1]] * 4, np.float32)     # bitangent +Y = towards v=0, image up
TAN_DOWN = np.array([[1, 0, 0, -1]] * 4, np.float32)  # bitangent -Y = towards v=1, image down
IDX = np.array([0, 1, 2, 0, 2, 3], np.uint32)


def png_bytes(rgb, size=(8, 8), fmt="PNG"):
    a = np.zeros((size[1], size[0], 3), np.uint8)
    a[...] = rgb
    b = io.BytesIO()
    Image.fromarray(a, "RGB").save(b, fmt)
    return b.getvalue()


class Doc:
    """Builds a minimal glTF, one primitive per material."""

    def __init__(self):
        self.bin = bytearray()
        self.j = {"asset": {"version": "2.0"}, "bufferViews": [], "accessors": [],
                  "meshes": [{"primitives": []}], "nodes": [{"mesh": 0}],
                  "scenes": [{"nodes": [0]}], "scene": 0, "materials": [],
                  "textures": [], "images": []}

    def acc(self, arr, ctype, kind):
        off = len(self.bin)
        self.bin += arr.tobytes()
        while len(self.bin) % 4:
            self.bin += b"\0"
        self.j["bufferViews"].append({"buffer": 0, "byteOffset": off, "byteLength": arr.nbytes})
        self.j["accessors"].append({"bufferView": len(self.j["bufferViews"]) - 1,
                                    "componentType": ctype, "count": len(arr), "type": kind})
        return len(self.j["accessors"]) - 1

    def prim(self, material, tangent=TAN_DOWN, pos=POS):
        attrs = {"POSITION": self.acc(pos, 5126, "VEC3"), "NORMAL": self.acc(NRM, 5126, "VEC3"),
                 "TEXCOORD_0": self.acc(UV, 5126, "VEC2")}
        if tangent is not None:
            attrs["TANGENT"] = self.acc(tangent, 5126, "VEC4")
        self.j["meshes"][0]["primitives"].append(
            {"attributes": attrs, "indices": self.acc(IDX, 5125, "SCALAR"),
             "material": material})

    def tex(self, uri):
        self.j["images"].append({"uri": uri})
        self.j["textures"].append({"source": len(self.j["images"]) - 1})
        return len(self.j["textures"]) - 1

    def save(self, folder, name):
        os.makedirs(folder, exist_ok=True)
        self.j["buffers"] = [{"uri": name + ".bin", "byteLength": len(self.bin)}]
        with open(os.path.join(folder, name + ".bin"), "wb") as f:
            f.write(self.bin)
        p = os.path.join(folder, name + ".gltf")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(self.j, f)
        return p


def write_images(folder):
    os.makedirs(folder, exist_ok=True)
    for n, c in (("a_albedo.png", (150, 140, 130)), ("a_normal.png", (128, 90, 255)),
                 ("a_orm.png", (200, 170, 255))):
        with open(os.path.join(folder, n), "wb") as f:
            f.write(png_bytes(c))


def stairs_doc(metal=0.0, tangent=TAN_DOWN):
    d = Doc()
    c, o, n = d.tex("a_albedo.png"), d.tex("a_orm.png"), d.tex("a_normal.png")
    d.j["materials"].append({
        "name": "Conc rete.01", "normalTexture": {"index": n}, "occlusionTexture": {"index": o},
        "pbrMetallicRoughness": {"baseColorTexture": {"index": c}, "metallicFactor": metal,
                                 "metallicRoughnessTexture": {"index": o}}})
    d.prim(0, tangent)
    return d


def fbx_values(text, label, after=""):
    start = text.index(after) if after else 0
    m = re.compile(r"\b%s: \*\d+ \{\s*a: ([^}]*)\}" % label).search(text, start)
    return [float(x) for x in m.group(1).replace("\n", "").split(",")]


def main():
    tmp = tempfile.mkdtemp(prefix="gltf_")
    try:
        print("== geometry ==")
        d = stairs_doc()
        d.j["nodes"][0]["translation"] = [2, 0, 0]
        src = os.path.join(tmp, "a")
        write_images(src)
        p = d.save(src, "quad")
        r = g.convert(p, os.path.join(tmp, "o1"))
        text = open(r["fbx"], encoding="utf-8").read()
        check("triangles", r["triangles"] == 2, r["triangles"])
        check("FBX header", text.startswith("; FBX 7.4.0 project file"))
        v = np.array(fbx_values(text, "Vertices")).reshape(-1, 3)
        check("metres to cm + node transform", v[:, 0].min() == 200 and v[:, 0].max() == 300,
              v[:, 0])
        check("Y up kept", v[:, 1].max() == 100, v[:, 1])
        idx = fbx_values(text, "PolygonVertexIndex")
        check("polygons closed with ~index", sum(1 for x in idx if x < 0) == 2, idx)
        uv = np.array(fbx_values(text, "UV")).reshape(-1, 2)
        check("V flipped for FBX", sorted(set(uv[:, 1])) == [0.0, 1.0] and uv[0, 1] == 0.0, uv)
        check("one normal per corner", len(fbx_values(text, "Normals")) == 18)

        print("== mirrored node keeps faces outward ==")
        d = stairs_doc()
        d.j["nodes"][0]["scale"] = [-1, 1, 1]
        r2 = g.convert(d.save(src, "mirror"), os.path.join(tmp, "o2"))
        t2 = open(r2["fbx"], encoding="utf-8").read()
        vv = np.array(fbx_values(t2, "Vertices")).reshape(-1, 3)
        ii = np.array(fbx_values(t2, "PolygonVertexIndex")).astype(int)
        tri = ii.copy()
        tri[2::3] = -tri[2::3] - 1
        tri = tri.reshape(-1, 3)
        n = np.cross(vv[tri[0, 1]] - vv[tri[0, 0]], vv[tri[0, 2]] - vv[tri[0, 0]])
        nf = np.array(fbx_values(t2, "Normals")[:3])
        check("winding agrees with the normal", float(n @ nf) > 0, (n, nf))

        print("== interleaved + normalised accessors ==")
        d = Doc()
        d.j["materials"].append({"name": "m"})
        rec = np.zeros(4, dtype=[("p", "<f4", 3), ("n", "<f4", 3), ("u", "<u2", 2)])
        rec["p"], rec["n"] = POS, NRM
        rec["u"] = (UV * 65535).astype(np.uint16)
        d.bin += rec.tobytes()
        d.j["bufferViews"].append({"buffer": 0, "byteOffset": 0, "byteLength": rec.nbytes,
                                   "byteStride": 28})
        for off, ct, kind, norm in ((0, 5126, "VEC3", False), (12, 5126, "VEC3", False),
                                    (24, 5123, "VEC2", True)):
            d.j["accessors"].append({"bufferView": 0, "byteOffset": off, "componentType": ct,
                                     "count": 4, "type": kind, "normalized": norm})
        d.j["meshes"][0]["primitives"].append(
            {"attributes": {"POSITION": 0, "NORMAL": 1, "TEXCOORD_0": 2},
             "indices": d.acc(IDX, 5125, "SCALAR"), "material": 0})
        r3 = g.convert(d.save(src, "inter"), os.path.join(tmp, "o3"))
        t3 = open(r3["fbx"], encoding="utf-8").read()
        check("interleaved last vertex read", r3["triangles"] == 2 and
              np.array(fbx_values(t3, "Vertices")).reshape(-1, 3)[:, 1].max() == 100)
        check("normalised UV", abs(max(fbx_values(t3, "UV")) - 1.0) < 1e-5)

        print("== material ==")
        s = r["slots"][0]
        check("name made safe", s["name"] == "Conc_rete_01", s["name"])
        check("roles from the material, not the file name",
              s["color"].endswith("a_albedo.png") and s["normal"].endswith("a_normal.png"), s)
        orm = np.asarray(Image.open(s["orm"]).convert("RGB"))
        check("metallicFactor 0 clears blue", orm[..., 2].max() == 0, orm[0, 0])
        check("AO + roughness kept", tuple(orm[0, 0][:2]) == (200, 170), orm[0, 0])

        d = stairs_doc(metal=1.0)
        r4 = g.convert(d.save(src, "full"), os.path.join(tmp, "o4"))
        check("plain ORM passed through untouched",
              r4["slots"][0]["orm"].endswith("a_orm.png"), r4["slots"][0]["orm"])

        print("== which way green points ==")
        check("bitangent image-down: DirectX, no flip", s["flip_green"] is False, s)
        d = stairs_doc(tangent=TAN_UP)
        r5 = g.convert(d.save(src, "up"), os.path.join(tmp, "o5"))
        check("bitangent image-up: OpenGL, flip", r5["slots"][0]["flip_green"] is True)
        d = stairs_doc(tangent=None)
        r6 = g.convert(d.save(src, "nt"), os.path.join(tmp, "o6"))
        check("no tangents: the spec's OpenGL", r6["slots"][0]["flip_green"] is True)

        print("== GLB with embedded images ==")
        d = Doc()
        for n, c in (("c.png", (120, 110, 100)), ("n.jpg", (128, 128, 255))):
            data = png_bytes(c, fmt="PNG" if n.endswith("png") else "JPEG")
            off = len(d.bin)
            d.bin += data
            while len(d.bin) % 4:
                d.bin += b"\0"
            d.j["bufferViews"].append({"buffer": 0, "byteOffset": off, "byteLength": len(data)})
            d.j["images"].append({"bufferView": len(d.j["bufferViews"]) - 1,
                                  "mimeType": "image/png" if n.endswith("png") else "image/jpeg"})
            d.j["textures"].append({"source": len(d.j["images"]) - 1})
        d.j["materials"].append({"name": "glbmat", "normalTexture": {"index": 1},
                                 "pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}})
        d.prim(0)
        d.j["buffers"] = [{"byteLength": len(d.bin)}]
        js = json.dumps(d.j).encode()
        js += b" " * (-len(js) % 4)
        body = bytes(d.bin) + b"\0" * (-len(d.bin) % 4)
        glb = os.path.join(tmp, "thing.glb")
        with open(glb, "wb") as f:
            f.write(b"glTF" + struct.pack("<II", 2, 12 + 8 + len(js) + 8 + len(body)))
            f.write(struct.pack("<I4s", len(js), b"JSON") + js)
            f.write(struct.pack("<I4s", len(body), b"BIN\x00") + body)
        r7 = g.convert(glb, os.path.join(tmp, "o7"))
        check("GLB geometry", r7["triangles"] == 2)
        check("embedded PNG unpacked", os.path.isfile(r7["slots"][0]["color"]) and
              r7["slots"][0]["color"].endswith(".png"))
        check("embedded JPEG unpacked", r7["slots"][0]["normal"].endswith(".jpg"))
        check("no ORM reported", any("Surface map" in n for n in r7["slots"][0]["notes"]),
              r7["slots"][0]["notes"])

        print("== refused with a useful message ==")
        for label, mutate, frag in (
                ("Draco", lambda j: j.update(extensionsRequired=["KHR_draco_mesh_compression"]),
                 "KHR_draco"),
                ("glTF 1", lambda j: j["asset"].update(version="1.0"), "2.0"),
                ("no mesh", lambda j: j.update(nodes=[{}]), "no triangle mesh")):
            d = stairs_doc()
            mutate(d.j)
            try:
                g.convert(d.save(src, "bad"), os.path.join(tmp, "o8"))
                check(label + " refused", False)
            except g.GltfError as e:
                check(label + " refused", frag in str(e), str(e))

        print("== through mesh_import, as a nested zip ==")
        d = stairs_doc()
        pk = os.path.join(tmp, "pk")
        write_images(os.path.join(pk, "textures"))
        for t in d.j["images"]:
            t["uri"] = "textures/" + t["uri"]
        d.save(pk, "Concrete_Stairs")
        inner = io.BytesIO()
        with zipfile.ZipFile(inner, "w") as z:
            for root, _dirs, files in os.walk(pk):
                for fn in files:
                    fp = os.path.join(root, fn)
                    z.write(fp, os.path.relpath(fp, pk))
        outer = os.path.join(tmp, "Outer Pack.zip")
        with zipfile.ZipFile(outer, "w") as z:
            z.writestr("deep/inner.zip", inner.getvalue())
        staging = os.path.join(tmp, "staging")
        skipped = []
        sets, skipped = mi.discover([outer], staging)
        check("mesh found in a zip inside a zip", len(sets) == 1, skipped)
        ms = sets[0]
        check("nothing reported unmatched", not skipped, skipped)
        check("one set, from the material", len(ms.sets) == 1, ms.sets)
        ts = ms.sets[0]
        check("slot name carried", ts.slot == "Conc_rete_01", ts.slot)
        check("orm profile forced", ts.profile == "orm", ts.profile)
        mi.apply_names(sets, "Props", "Kitchen", "01")
        check("mesh named from the file", ms.mesh == "SM_Props_Kitchen_Concrete_Stairs_01", ms.mesh)
        ms.mesh_dir, ms.tex_dir, ms.mi_dir = "/Game/X/Mesh", "/Game/X/Tex", "/Game/X/MI"
        probs = mi.prepare(sets, staging)
        check("prepared", not probs, probs)
        sro = np.asarray(Image.open(ts.staged["sro"]).convert("RGB"))
        check("not metal: R sits in the spec band", 115 <= int(sro[..., 0].max()) <= 140,
              sro[0, 0])
        check("G = roughness, B = AO", tuple(sro[0, 0][1:]) == (170, 200), sro[0, 0])
        check("normal not flipped",
              np.asarray(Image.open(ts.staged["normal"]))[0, 0, 1] == 90,
              np.asarray(Image.open(ts.staged["normal"]))[0, 0])
        ts.flip_green = True
        mi.prepare(sets, staging)
        check("flip honoured", np.asarray(Image.open(ts.staged["normal"]))[0, 0, 1] == 165,
              np.asarray(Image.open(ts.staged["normal"]))[0, 0])
        man = mi.manifest(sets, {})
        check("manifest carries the slot", man["sets"][0]["mi"][0]["slot"] == "Conc_rete_01")

        print("== two materials ==")
        d = Doc()
        for nm, off in (("Body", 0.0), ("Trim", 5.0)):
            t = d.tex("a_albedo.png")
            d.j["materials"].append({"name": nm, "pbrMetallicRoughness": {
                "baseColorTexture": {"index": t}, "metallicFactor": 0.0, "roughnessFactor": 0.5}})
            d.prim(len(d.j["materials"]) - 1, None, POS + np.array([off, 0, 0], np.float32))
        two = os.path.join(tmp, "two")
        write_images(two)
        d.save(two, "Kiosk")
        sets2, sk2 = mi.discover([two], staging)
        check("one mesh, two slots", len(sets2) == 1 and
              [t.slot for t in sets2[0].sets] == ["Body", "Trim"], sk2)
        t2 = open(sets2[0].fbx, encoding="utf-8").read()
        check("polygons point at their material",
              fbx_values(t2, "Materials") == [0.0, 0.0, 1.0, 1.0],
              fbx_values(t2, "Materials"))

        print("== same mesh twice: the FBX wins ==")
        both = os.path.join(tmp, "both")
        write_images(both)
        stairs_doc().save(both, "Crate")
        with open(os.path.join(both, "Crate.fbx"), "wb") as f:
            f.write(b"x")
        sets3, sk3 = mi.discover([both], staging)
        check("one row", len(sets3) == 1, sets3)
        check("the FBX", sets3[0].fbx_name == "Crate.fbx" and
              sets3[0].fbx == os.path.join(both, "Crate.fbx"), sets3[0].fbx)
        check("reported", any("same mesh" in s for s in sk3), sk3)

        print("== single .gltf dropped: siblings stay readable ==")
        sets4, sk4 = mi.discover([p], staging)
        check("found next to its .bin", len(sets4) == 1 and sets4[0].sets, sk4)

        print("== broken glTF doesn't sink the drop ==")
        bad = os.path.join(tmp, "bad")
        os.makedirs(bad)
        with open(os.path.join(bad, "x.gltf"), "w") as f:
            f.write("{not json")
        sets5, sk5 = mi.discover([bad], staging)
        check("no rows", sets5 == [])
        check("the reason is shown", any("x.gltf" in s for s in sk5), sk5)

        print("== zip paths can't escape staging ==")
        evil = os.path.join(tmp, "evil.zip")
        with zipfile.ZipFile(evil, "w") as z:
            z.writestr("../../escaped.fbx", b"x")
            z.writestr("ok.fbx", b"x")
        sets6, sk6 = mi.discover([evil], staging)
        check("escape skipped", any("unsafe" in s for s in sk6), sk6)
        check("escape not written", not os.path.exists(os.path.join(tmp, "escaped.fbx")))
        check("the rest still works", [m.fbx_name for m in sets6] == ["ok.fbx"], sets6)

        print("== albedo gate reason reaches the user ==")
        ms7 = mi.MeshSet(key="m", fbx="x", fbx_name="x.fbx", mesh="SM_X")
        dark = os.path.join(tmp, "dark")
        os.makedirs(dark)
        for n, c in (("d.png", (5, 5, 5)), ("o.png", (255, 128, 255))):
            with open(os.path.join(dark, n), "wb") as f:
                f.write(png_bytes(c))
        import texture_convert as tc
        src7 = tc.SourceSet(base="m", origin=dark, maps={
            "color": tc.SourceFile("d.png", os.path.join(dark, "d.png")),
            "packed": tc.SourceFile("o.png", os.path.join(dark, "o.png"))})
        ms7.sets = [mi.TexSet(src=src7, key="k", base="T_X", mi="MI_X", profile="orm",
                              needs_convert=True)]
        pr = mi.prepare([ms7], staging)
        check("says ALBEDO, not just 'wrote nothing'", any("ALBEDO" in x for x in pr), pr)

        print("== data URI buffer ==")
        d = stairs_doc()
        d.j["buffers"] = [{"uri": "data:application/octet-stream;base64," +
                           base64.b64encode(bytes(d.bin)).decode()}]
        pth = os.path.join(src, "inline.gltf")
        with open(pth, "w") as f:
            json.dump(d.j, f)
        check("inline buffer", g.convert(pth, os.path.join(tmp, "o9"))["triangles"] == 2)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("\n%d passed, %d failed" % (PASS, FAIL))
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
