"""[runs INSIDE headless UnrealEditor-Cmd.exe -SCCProvider=None -nullrhi]
Import a stitched equirectangular .hdr file into UE5 as a static TextureCube (TC_HDR).
Config passed via env var OG_CUBEMAP_IMPORT_JSON:
{
  "hdr_path": "D:/WorkFiles/OG/Exports/TC_Foo.hdr",
  "dest_dir": "/Game/Developers/hongczhu/Cubemaps",
  "asset_name": "TC_Foo",
  "status_file": "C:/.../import_status.json"
}
"""
from __future__ import annotations

import json
import os
import traceback
import unreal


def main() -> None:
    cfg_path = os.environ.get("OG_CUBEMAP_IMPORT_JSON", "")
    with open(cfg_path, "r", encoding="utf-8") as f:
        cfg = json.load(f)

    out = {"ok": False}
    try:
        hdr_path = cfg["hdr_path"]
        dest_dir = cfg["dest_dir"].rstrip("/")
        asset_name = cfg["asset_name"]
        eal = unreal.EditorAssetLibrary
        if not eal.does_directory_exist(dest_dir):
            eal.make_directory(dest_dir)

        task = unreal.AssetImportTask()
        task.filename = hdr_path
        task.destination_path = dest_dir
        task.destination_name = asset_name
        task.automated = True
        task.replace_existing = True
        task.save = True

        unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
        asset_path = f"{dest_dir}/{asset_name}"
        asset = unreal.load_asset(asset_path)
        if not asset:
            raise RuntimeError(f"Import succeeded but could not load {asset_path}")

        asset.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_HDR)
        saved = eal.save_loaded_asset(asset, only_if_is_dirty=False)
        out.update({
            "ok": bool(saved),
            "asset_path": asset.get_path_name(),
            "asset_class": asset.get_class().get_name(),
        })
    except Exception as ex:
        out["error"] = f"{type(ex).__name__}: {ex}"
        out["trace"] = traceback.format_exc()

    with open(cfg["status_file"], "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)


if __name__ == "__main__":
    main()
