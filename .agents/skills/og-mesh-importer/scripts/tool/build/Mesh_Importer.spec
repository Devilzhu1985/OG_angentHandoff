# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all

datas = []
binaries = []
hiddenimports = []
tmp_ret = collect_all('tkinterdnd2')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]

# remote_execution.py is loaded from the Unreal install at run time, so
# PyInstaller never sees what it imports. The first frozen build of the
# sibling tool failed its selftest with "No module named 'uuid'".
hiddenimports += ['uuid', 'socket', 'logging', 'threading', 'json', 'time']
hiddenimports += ['project_config', 'winreg', 'texture_convert', 'mesh_import',
                  'gltf_to_fbx', 'mesh_i18n', 'i18n_zh', 'mesh_formats']

# ue_import_mesh.py is never imported by the exe - Unreal executes it by file
# path inside the editor - so it ships as a plain data file and the GUI hands
# the editor its path inside the unpacked bundle.
# blender_export.py runs inside Blender, by path - a data file, like ue_import_mesh.
datas += [('../ue_import_mesh.py', '.'),
          ('../blender_export.py', '.'),
          ('../app_icon.ico', '.'),
          ('../remote_execution_fallback.py', '.')]

a = Analysis(
    ['../mesh_importer_gui.py'],
    pathex=['..'],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='Mesh_Importer',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['../app_icon.ico'],
)
