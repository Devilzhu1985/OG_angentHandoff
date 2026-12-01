import sys, io, os, struct, base64
from PIL import Image
import pygltflib

src_img, out_glb = sys.argv[1], sys.argv[2]
W = float(sys.argv[3])   # width  (cm)
H = float(sys.argv[4])   # height (cm)
crop_arg = sys.argv[5] if len(sys.argv) > 5 else None

im = Image.open(src_img).convert("RGB")
if crop_arg:
    l, t, r, b = (int(x) for x in crop_arg.split(","))
    im = im.crop((l, t, r, b))
buf = io.BytesIO()
im.save(buf, "JPEG", quality=88)
img_bytes = buf.getvalue()
b64 = base64.b64encode(img_bytes).decode()
data_uri = "data:image/jpeg;base64," + b64

hw, hh = W / 2.0, H / 2.0
pos = [-hw, 0, -hh,  hw, 0, -hh,  hw, 0,  hh,  -hw, 0,  hh]
norm = [0, 1, 0,  0, 1, 0,  0, 1, 0,  0, 1, 0]
uv  = [0, 0,   1, 0,    1, 1,    0, 1]
idx = [0, 1, 2,  0, 2, 3]

def farr(a):
    return b"".join(struct.pack("<f", float(x)) for x in a)

pos_b = farr(pos)
norm_b = farr(norm)
uv_b = farr(uv)
idx_b = b"".join(struct.pack("<H", i) for i in idx)

bin_parts, off = [], 0
def add(data, align):
    global off
    pad = (align - (off % align)) % align
    if pad:
        bin_parts.append(b"\x00" * pad)
        off += pad
    bin_parts.append(data)
    start = off
    off += len(data)
    return start

o_pos  = add(pos_b,  4)
o_norm = add(norm_b, 4)
o_uv   = add(uv_b,  4)
o_idx  = add(idx_b,  4)
bin_b = b"".join(bin_parts)

g = pygltflib.GLTF2(
    asset=pygltflib.Asset(version="2.0"),
    scenes=[pygltflib.Scene(nodes=[0])],
    nodes=[pygltflib.Node(mesh=0)],
    meshes=[pygltflib.Mesh(primitives=[pygltflib.Primitive(
        attributes=pygltflib.Attributes(POSITION=0, NORMAL=1, TEXCOORD_0=2),
        indices=3,
        material=0,
        mode=4,
    )])],
    materials=[pygltflib.Material(
        pbrMetallicRoughness=pygltflib.PbrMetallicRoughness(
            baseColorTexture=pygltflib.TextureInfo(index=0),
            metallicFactor=0.0, roughnessFactor=0.95,
        ),
        doubleSided=True,
        name="paper",
    )],
    textures=[pygltflib.Texture(source=0, sampler=0)],
    samplers=[pygltflib.Sampler(magFilter=9729, minFilter=9987, wrapS=10497, wrapT=10497)],
    images=[pygltflib.Image(uri=data_uri, mimeType="image/jpeg")],
    bufferViews=[
        pygltflib.BufferView(buffer=0, byteOffset=o_pos,  byteLength=len(pos_b),  target=34962),
        pygltflib.BufferView(buffer=0, byteOffset=o_norm, byteLength=len(norm_b), target=34962),
        pygltflib.BufferView(buffer=0, byteOffset=o_uv,   byteLength=len(uv_b),   target=34962),
        pygltflib.BufferView(buffer=0, byteOffset=o_idx,  byteLength=len(idx_b),  target=34963),
    ],
    accessors=[
        pygltflib.Accessor(bufferView=0, componentType=5126, count=4, type="VEC3", min=[-hw,0,-hh], max=[hw,0,hh]),
        pygltflib.Accessor(bufferView=1, componentType=5126, count=4, type="VEC3", min=[0,1,0], max=[0,1,0]),
        pygltflib.Accessor(bufferView=2, componentType=5126, count=4, type="VEC2", min=[0,0], max=[1,1]),
        pygltflib.Accessor(bufferView=3, componentType=5123, count=6, type="SCALAR", min=[0], max=[2]),
    ],
    buffers=[pygltflib.Buffer(byteLength=len(bin_b))],
)
g.set_binary_blob(bin_b)
g.save(out_glb)
print(f"OK {out_glb}  W={W} H={H}  image={len(img_bytes)//1024}KB  glb={os.path.getsize(out_glb)//1024}KB")
import os
