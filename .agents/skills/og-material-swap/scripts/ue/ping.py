"""[runs INSIDE Unreal] Read-only: which project / map is open, registry state."""
import json
import unreal


def run(result_file=None, **_):
    ar = unreal.AssetRegistryHelpers.get_asset_registry()
    out = {"ok": True, "lines": []}
    out["project"] = unreal.Paths.get_project_file_path()
    try:
        w = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
        out["current_world"] = w.get_path_name() if w else None
    except Exception as e:
        out["current_world"] = "err %s" % e
    out["registry_loading"] = ar.is_loading_assets()
    root = "/Game/OG2/IMMOArts/Maps/World_Map/L_HK_Map"
    out["map_exists"] = unreal.EditorAssetLibrary.does_asset_exist(root)
    ea = "/Game/__ExternalActors__/OG2/IMMOArts/Maps/World_Map/L_HK_Map"
    eo = "/Game/__ExternalObjects__/OG2/IMMOArts/Maps/World_Map/L_HK_Map"
    out["external_actor_pkgs"] = len(ar.get_assets_by_path(ea, True))
    out["external_object_pkgs"] = len(ar.get_assets_by_path(eo, True))
    out["allowed_root_assets"] = len(ar.get_assets_by_path("/Game/OG2/IMMOArts/Materials", True))
    if result_file:
        with open(result_file, "w", encoding="utf-8") as f:
            json.dump(out, f, default=str)
    return out
