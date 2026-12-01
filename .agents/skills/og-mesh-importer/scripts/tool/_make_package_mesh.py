"""Assemble Mesh_Importer_v<ver>.zip: exe + source + handoff + guides.

The exe in the zip is built FROM the packaged source in a clean folder, so a
missing file fails the build here rather than on someone else's machine.

Runs from either layout:
  * the original workspace  (spec in _build_tmp_mesh/, guides in outputs/smartpage/)
  * an unzipped source/ folder on another machine (spec in build/, guides in docs/)
Output always goes to <here>/outputs/.
"""
import os
import re
import shutil
import subprocess
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
VER = re.search(r'^APP_VERSION = "([^"]+)"',
                open(os.path.join(HERE, "mesh_importer_gui.py"), encoding="utf-8").read(),
                re.M).group(1)
NAME = "Mesh_Importer_v%s" % VER
OUT = os.path.join(HERE, "outputs")
PKG = os.path.join(OUT, NAME)

# everything needed to run, test, build and re-package on a fresh machine
SOURCE = ["mesh_importer_gui.py", "mesh_import.py", "ue_import_mesh.py",
          "ue_bridge.py", "project_config.py", "mro_packer.py",
          "texture_convert.py", "gltf_to_fbx.py", "mesh_formats.py", "blender_export.py",
          "mesh_i18n.py", "i18n_zh.py",
          "remote_execution_fallback.py", "app_icon.ico",
          "_t_mesh.py", "_t_mesh_gui.py", "_t_mesh_ue.py", "_t_gltf.py", "_t_mesh_lang.py",
          "_t_mesh_size.py", "_t_mesh_formats.py", "_dry_mesh_live.py",
          "_make_package_mesh.py", "_shot_mesh.py",
          "build.bat", "requirements.txt", "PICKUP.md"]


def find(*cands):
    for c in cands:
        p = os.path.join(HERE, *c.split("/"))
        if os.path.isfile(p):
            return p
    sys.exit("missing: %s" % " or ".join(cands))


SPEC = find("_build_tmp_mesh/Mesh_Importer.spec", "build/Mesh_Importer.spec")
HANDOFF = find("HANDOFF_MeshImporter.md", "docs/HANDOFF_MeshImporter.md")
GUIDE_ZH = find("outputs/smartpage/模型导入工具使用说明（v%s）.md" % VER, "docs/使用说明.md")
GUIDE_EN = find("outputs/smartpage/Mesh_Importer_Guide_v%s_EN.md" % VER, "docs/README_EN.md")
SKILL = next((d for d in (os.path.join(HERE, "skill", "og-texture-pipeline"),
                          os.path.join(os.path.expanduser("~"), ".workbuddy", "skills",
                                       "og-texture-pipeline"))
              if os.path.isfile(os.path.join(d, "SKILL.md"))), None)


def main():
    # Deletes nothing: files are overwritten in place, the exe is built in a
    # fresh %TEMP% folder that is left behind (printed at the end).
    src = os.path.join(PKG, "source")
    os.makedirs(os.path.join(src, "build"), exist_ok=True)
    os.makedirs(os.path.join(src, "docs"), exist_ok=True)
    for f in SOURCE:
        shutil.copy2(find(f), os.path.join(src, f))
    shutil.copy2(SPEC, os.path.join(src, "build", "Mesh_Importer.spec"))
    # docs live twice: at the top for the user, in source/docs so the source
    # folder alone is enough to carry on development
    for p, n in ((HANDOFF, "HANDOFF_MeshImporter.md"), (GUIDE_ZH, "使用说明.md"),
                 (GUIDE_EN, "README_EN.md")):
        shutil.copy2(p, os.path.join(PKG, n))
        shutil.copy2(p, os.path.join(src, "docs", n))
    shutil.copy2(find("PICKUP.md"), os.path.join(PKG, "PICKUP.md"))
    if SKILL:
        shutil.copytree(SKILL, os.path.join(src, "skill", "og-texture-pipeline"),
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
                        dirs_exist_ok=True)
    else:
        print("note: og-texture-pipeline skill not found, not bundled")

    import tempfile
    scratch = tempfile.mkdtemp(prefix="mesh_importer_pkg_")
    shutil.copytree(src, os.path.join(scratch, "source"),
                    ignore=shutil.ignore_patterns(".venv", "dist", "_work", "outputs",
                                                  "__pycache__"))
    bdir = os.path.join(scratch, "source", "build")
    r = subprocess.run([PY, "-m", "PyInstaller", "--noconfirm", "--distpath",
                        os.path.join(scratch, "dist"), "--workpath", "work",
                        "Mesh_Importer.spec"], cwd=bdir, capture_output=True, text=True)
    exe = os.path.join(scratch, "dist", "Mesh_Importer.exe")
    if r.returncode or not os.path.isfile(exe):
        print(r.stdout[-3000:], r.stderr[-3000:])
        sys.exit("BUILD FROM PACKAGE FAILED")
    shutil.copy2(exe, os.path.join(PKG, "Mesh_Importer.exe"))
    dist = os.path.join(HERE, "dist")
    os.makedirs(dist, exist_ok=True)
    try:
        shutil.copy2(exe, os.path.join(dist, "Mesh_Importer.exe"))
    except PermissionError:
        print("note: dist/Mesh_Importer.exe is running, left as is")

    zpath = os.path.join(OUT, NAME + ".zip")
    skip = {".venv", "dist", "_work", "outputs", "__pycache__"}
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for d, ds, fs in os.walk(PKG):
            ds[:] = [x for x in ds if x not in skip]
            for f in sorted(fs):
                p = os.path.join(d, f)
                z.write(p, os.path.relpath(p, OUT))
    print("built from package OK  (scratch left in %s)" % scratch)
    print(zpath, os.path.getsize(zpath))


if __name__ == "__main__":
    main()
