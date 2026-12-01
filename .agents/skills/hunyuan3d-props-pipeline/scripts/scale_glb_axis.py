import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
import numpy as np
import pygltflib

# usage: scale_glb_axis.py <src> <dst> <sx> <sy> <sz>   (per-axis factors)
src, dst = sys.argv[1], sys.argv[2]
sx, sy, sz = float(sys.argv[3]), float(sys.argv[4]), float(sys.argv[5])

g = pygltflib.GLTF2().load(src)
blob = bytearray(g.binary_blob())

def read_accessor(acc):
    bv = g.bufferViews[acc.bufferView]
    start = (bv.byteOffset or 0) + (acc.byteOffset or 0)
    n = acc.count * 3
    return np.frombuffer(blob, dtype=np.float32, count=n, offset=start).copy().reshape(acc.count, 3)

def write_accessor(acc, arr):
    bv = g.bufferViews[acc.bufferView]
    start = (bv.byteOffset or 0) + (acc.byteOffset or 0)
    blob[start:start + arr.nbytes] = arr.astype(np.float32).tobytes()
    acc.min = [round(float(v), 6) for v in arr.min(axis=0)]
    acc.max = [round(float(v), 6) for v in arr.max(axis=0)]

for mesh in g.meshes:
    for prim in mesh.primitives:
        acc = g.accessors[prim.attributes.POSITION]
        pts = read_accessor(acc)
        pts[:, 0] *= sx
        pts[:, 1] *= sy
        pts[:, 2] *= sz
        write_accessor(acc, pts)

g.set_binary_blob(bytes(blob))
g.save(dst)
print(f"axis-scaled {src} -> {dst} factors=({sx},{sy},{sz})")
