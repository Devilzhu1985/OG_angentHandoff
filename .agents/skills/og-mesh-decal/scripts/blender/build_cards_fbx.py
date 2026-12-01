"""Blender (background): one card FBX per spec entry, UVs into the shared atlas page.
  blender -b --factory-startup --python build_cards_fbx.py     (env MD_WORK = job work dir)
Input : <work>/gym/gym_spec.json (sm name, w_cm, h_cm), <work>/atlas/fit/<MI>.json (verts01 + uv_page + faces).
Card  : flat in XY, normal +Z, centred on the pivot, size w_cm x h_cm; UV = (u, 1 - v) so UE (v down) samples the
        same atlas texel. Faces are forced to +Z.  Output: <work>/fbx/<sm>.fbx"""
import json
import os

import bpy

WORK = os.environ.get("MD_WORK") or os.getcwd()
OUT = os.path.join(WORK, "fbx")
os.makedirs(OUT, exist_ok=True)

spec = json.load(open(os.path.join(WORK, "gym", "gym_spec.json"), encoding="utf-8"))
n_ok = 0
for s in spec:
    d = json.load(open(os.path.join(WORK, "atlas", "fit", s["name"] + ".json")))
    wm, hm = s["w_cm"] / 100.0, s["h_cm"] / 100.0
    verts = [((u - 0.5) * wm, (0.5 - v) * hm, 0.0) for u, v in d["verts01"]]
    faces = [tuple(f) for f in d["faces"]]
    bpy.ops.wm.read_factory_settings(use_empty=True)
    me = bpy.data.meshes.new(s["sm"])
    me.from_pydata(verts, [], faces)
    me.update()
    for p in me.polygons:
        if p.normal.z < 0:
            p.flip()
    uvl = me.uv_layers.new(name="UVMap")
    for p in me.polygons:
        p.use_smooth = False
        for li in p.loop_indices:
            u, v = d["uv_page"][me.loops[li].vertex_index]
            uvl.data[li].uv = (u, 1.0 - v)
    ob = bpy.data.objects.new(me.name, me)
    bpy.context.scene.collection.objects.link(ob)
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.export_scene.fbx(filepath=os.path.join(OUT, me.name + ".fbx"), use_selection=True,
                             object_types={"MESH"}, apply_unit_scale=True, apply_scale_options="FBX_SCALE_UNITS",
                             axis_forward="-Z", axis_up="Y", mesh_smooth_type="FACE", use_mesh_modifiers=False,
                             add_leaf_bones=False, bake_anim=False, path_mode="STRIP")
    n_ok += 1
print("CARDS", n_ok)
