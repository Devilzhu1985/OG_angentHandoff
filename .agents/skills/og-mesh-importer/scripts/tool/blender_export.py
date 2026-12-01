"""Runs INSIDE Blender (background). Imports one file and writes it out as glTF
(.gltf + .bin + images), so Mesh Importer's glTF path - materials, textures,
metallicFactor, normal direction, 4K limit - handles every format the same way.

    blender --background --factory-startup --python blender_export.py -- <src> <out.gltf> <report.json>

The report says what was imported and which image files the materials used, so
the importer can claim them and not also treat them as loose textures.
"""
import json
import os
import sys
import traceback

import bpy

IMPORTERS = {
    ".usd": ("wm", "usd_import"), ".usda": ("wm", "usd_import"),
    ".usdc": ("wm", "usd_import"), ".usdz": ("wm", "usd_import"),
    ".abc": ("wm", "alembic_import"),
    ".stl": ("wm", "stl_import"),
    ".ply": ("wm", "ply_import"),
    ".dae": ("wm", "collada_import"),
}


def _clear():
    """factory-startup brings a cube, a camera and a light."""
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)


def _import(src):
    ext = os.path.splitext(src)[1].lower()
    if ext == ".blend":
        bpy.ops.wm.open_mainfile(filepath=src, load_ui=False)
        return
    mod, name = IMPORTERS[ext]
    op = getattr(getattr(bpy.ops, mod), name)
    try:
        op.get_rna_type()
    except Exception:
        raise RuntimeError("this Blender has no %s importer" % ext)
    kw = {"filepath": src}
    if ext in (".usd", ".usda", ".usdc", ".usdz"):
        kw.update(import_cameras=False, import_lights=False)
    op(**kw)


def _images():
    out = []
    for im in bpy.data.images:
        if im.source != "FILE" or not im.filepath:
            continue
        try:
            p = bpy.path.abspath(im.filepath_from_user())
        except Exception:
            p = bpy.path.abspath(im.filepath)
        out.append(os.path.normpath(p))
    return sorted(set(out))


def _export(out):
    kw = dict(filepath=out, export_format="GLTF_SEPARATE", export_yup=True, export_apply=True,
              export_tangents=True, export_normals=True, export_texcoords=True,
              export_materials="EXPORT", export_image_format="AUTO", export_cameras=False,
              export_lights=False, export_animations=False, export_skins=False,
              export_morph=False, use_selection=False, export_extras=False,
              export_draco_mesh_compression_enable=False, export_vertex_color="NONE")
    props = bpy.ops.export_scene.gltf.get_rna_type().properties.keys()
    bpy.ops.export_scene.gltf(**{k: v for k, v in kw.items() if k in props})


def main():
    args = sys.argv[sys.argv.index("--") + 1:]
    src, out, report = args[0], args[1], args[2]
    rep = {"ok": False, "src": src}
    try:
        if os.path.splitext(src)[1].lower() != ".blend":
            _clear()
        _import(src)
        meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
        rep["meshes"] = len(meshes)
        rep["triangles"] = 0
        deps = bpy.context.evaluated_depsgraph_get()
        for o in meshes:
            m = o.evaluated_get(deps).to_mesh()
            m.calc_loop_triangles()
            rep["triangles"] += len(m.loop_triangles)
            o.evaluated_get(deps).to_mesh_clear()
        if not meshes:
            raise RuntimeError("no mesh in the file")
        rep["images"] = _images()
        rep["procedural"] = sorted({m.name for m in bpy.data.materials if m.use_nodes and not any(
            n.type == "TEX_IMAGE" for n in m.node_tree.nodes) and any(
            n.type.startswith("TEX_") for n in m.node_tree.nodes)})
        os.makedirs(os.path.dirname(out), exist_ok=True)
        _export(out)
        rep["ok"] = os.path.isfile(out)
    except Exception as e:
        rep["error"] = "%s: %s" % (type(e).__name__, e)
        rep["trace"] = traceback.format_exc()[-1500:]
    with open(report, "w", encoding="utf-8") as f:
        json.dump(rep, f, indent=1)


main()
