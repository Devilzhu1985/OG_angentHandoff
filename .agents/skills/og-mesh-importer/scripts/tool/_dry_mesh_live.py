"""Dry run of ue_import_mesh against the OPEN editor. Writes nothing in Unreal.

Proves: the bridge reaches the editor, the editor can load ue_import_mesh.py by
path, the manifest is read, the default parent material resolves, and every
asset path comes back as "would create". Staging goes to %TEMP%.
"""
import json
import os
import shutil
import sys
import tempfile

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mesh_import as mi         # noqa: E402
import project_config as pc      # noqa: E402
import ue_bridge                 # noqa: E402

UPROJECT = r"D:\OG2\MMO\UE5\IMMO_Client\IMMO_Client.uproject"
ROOT = "/Game/OG2/IMMOArts/Environments/Props/KWC"
CAT = ""
PARENT = "/Game/OG2/IMMOArts/Materials/03_MaterialTemplates/Props/MT_Props_SimpleVariation"


def png(path, rgb):
    a = np.zeros((64, 64, 3), np.uint8)
    a[...] = rgb
    Image.fromarray(a).save(path)


def main():
    tmp = tempfile.mkdtemp(prefix="_dry_mesh_")
    src = os.path.join(tmp, "drop")
    os.makedirs(src)
    with open(os.path.join(src, "DryRunProbe.fbx"), "wb") as f:
        f.write(b"x")                      # never imported on a dry run
    png(os.path.join(src, "DryRunProbe_D.png"), (120, 120, 120))
    png(os.path.join(src, "DryRunProbe_N.png"), (128, 128, 255))
    png(os.path.join(src, "DryRunProbe_ORM.png"), (255, 140, 0))
    staging = os.path.join(tmp, "staging")
    sets, skipped = mi.discover([src], staging)
    mi.apply_names(sets, "Props", CAT or "KWC", "01")
    base = ROOT + ("/" + CAT if CAT else "")
    for ms in sets:
        ms.mesh_dir, ms.tex_dir, ms.mi_dir = base + "/Mesh", base + "/Textures", base + "/MI"
    print("prepare problems:", mi.prepare(sets, staging))
    man = os.path.join(staging, "manifest.json")
    mi.write_manifest(sets, {"root": ROOT}, man)

    proj = pc.make_project(UPROJECT)
    node = None
    for w in (2.5, 8.0):
        node = ue_bridge.pick_editor(ue_bridge.find_editors(proj.engine_dir, wait=w),
                                     proj.uproject)
        if node:
            break
    if not node:
        print("NO EDITOR ANSWERING - dry run skipped")
        return 2
    print("editor:", node.get("project_name"), node.get("engine_version"))
    params = dict(manifest=man, mi_root=base + "/MI", mi_parent=PARENT, dry_run=True,
                  nanite=True, make_mi=True, assign_materials=True, add_to_p4=False,
                  sync_browser=False)
    s = ue_bridge.run_import(node["node_id"], os.path.join(HERE, "ue_import_mesh.py"),
                             params, proj.engine_dir, timeout=180)
    for line in s.get("lines", []):
        print("  " + line)
    print("ok:", s.get("ok"), " remote_success:", s.get("remote_success"))
    for a in s.get("assets", []):
        print("  %-9s %-14s %s %s" % (a["role"], a["action"], a["path"], a.get("note", "")))
    shutil.rmtree(tmp, ignore_errors=True)
    return 0 if s.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
