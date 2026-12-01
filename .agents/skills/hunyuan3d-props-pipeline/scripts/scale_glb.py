import sys, io, shutil
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
import numpy as np
import pygltflib

src = sys.argv[1]
dst = sys.argv[2]
s = float(sys.argv[3])

g = pygltflib.GLTF2().load(src)
blob = bytearray(g.binary_blob())

def read_accessor(acc):
    bv = g.bufferViews[acc.bufferView]
    off = bv.byteOffset or 0
    start = off + (acc.byteOffset or 0)
    n = acc.count * 3
    dtype = np.float32 if acc.componentType == 5126 else np.uint8
    return np.frombuffer(blob, dtype=dtype, count=n, offset=start).copy().reshape(acc.count, 3)

def write_accessor(acc, arr):
    bv = g.bufferViews[acc.bufferView]
    off = bv.byteOffset or 0
    start = off + (acc.byteOffset or 0)
    blob[start:start + arr.nbytes] = arr.astype(np.float32).tobytes()
    acc.min = [round(float(v), 6) for v in arr.min(axis=0)]
    acc.max = [round(float(v), 6) for v in arr.max(axis=0)]

for mesh in g.meshes:
    for prim in mesh.primitives:
        acc = g.accessors[prim.attributes.POSITION]
        pts = read_accessor(acc)
        pts = pts * s
        write_accessor(acc, pts)

g.set_binary_blob(bytes(blob))
g.save(dst)
print(f"scaled {src} -> {dst} factor={s}")
