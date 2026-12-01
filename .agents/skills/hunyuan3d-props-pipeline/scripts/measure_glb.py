import sys, io, math, json
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
import pygltflib

def glb_bounds(path):
    g = pygltflib.GLTF2().load(path)
    mins, maxs = [], []
    for mesh in g.meshes:
        for prim in mesh.primitives:
            pos = prim.attributes.POSITION
            if pos is None:
                continue
            acc = g.accessors[pos]
            if acc.min is not None and acc.max is not None:
                mins.append(acc.min); maxs.append(acc.max)
    if not mins:
        return None
    lo = [min(m[i] for m in mins) for i in range(3)]
    hi = [max(m[i] for m in maxs) for i in range(3)]
    size = [hi[i] - lo[i] for i in range(3)]
    return lo, hi, size

path = sys.argv[1]
lo, hi, size = glb_bounds(path)
print(f"file: {path}")
print(f"min:  {[round(v,4) for v in lo]}")
print(f"max:  {[round(v,4) for v in hi]}")
print(f"size (x,y,z): {[round(v,4) for v in size]}")
# 目标: 高=12cm(表内 高：12.0 cm)，杯口外径7.6，杯底6.2
h = size[1]
sx, sy, sz = size[0], size[1], size[2]
if h > 0:
    scale = 12.0 / h
    print(f"scale factor to height=12cm: {round(scale,6)}")
    print(f"scaled size (x,y,z) cm: {[round(v*scale,2) for v in size]}")
