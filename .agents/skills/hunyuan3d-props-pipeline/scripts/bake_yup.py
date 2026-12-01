import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
import numpy as np
import trimesh

# 完整流水线（pivot = bottom center）：
# 1. trimesh 加载原始 GLB（自动应用节点 rotation）
# 2. 绕 X 轴 180° 翻转（修正混元节点旋转方向，模型从倒置变正立）
# 3. X/Z 方向居中，Y 底部贴地（min y = 0）→ pivot = bottom center
src = sys.argv[1]
dst = sys.argv[2]

m = trimesh.load(src, force='mesh')
v = m.vertices.copy()
print('加载后 bbox min:', v.min(axis=0).round(3), 'max:', v.max(axis=0).round(3))

# 绕 X 轴 180° 翻转：(x, y, z) -> (x, -y, -z)
v[:, 1] = -v[:, 1]
v[:, 2] = -v[:, 2]

# X/Z 居中（bottom center 的水平中心）
v[:, 0] -= (v[:, 0].min() + v[:, 0].max()) / 2
v[:, 2] -= (v[:, 2].min() + v[:, 2].max()) / 2
# Y 底部贴地：min y = 0
v[:, 1] -= v[:, 1].min()

m.vertices = v
print('pivot底心后 bbox min:', v.min(axis=0).round(3), 'max:', v.max(axis=0).round(3))

m.export(dst, file_type='glb')
print('saved:', dst)
