"""[runs INSIDE Unreal] Open a sandbox review level by script, only when safe:
target under /Game/Developers/hongczhu/, current world NOT World Partition, no unsaved map/content
packages (a save dialog from a script hung/crashed the editor before). Otherwise refuse -> Hong opens it."""
import json
import unreal


EMPTY_LEVELS = ("/Game/OG2/IMMOArts/Maps/Login/L_Login",)   # safe empty levels for write-back
OPEN_TARGETS = ("/Game/OG2/IMMOArts/Maps/World_Map/L_HK_Map",)  # big maps we may open FROM an allowed level


def run(result_file=None, map_path="", sandbox_root="", **_):
    sandbox_root = (sandbox_root or "/Game/Developers/hongczhu/").rstrip("/") + "/"
    if not sandbox_root.startswith("/Game/Developers/"):
        raise ValueError("sandbox_root must be under /Game/Developers/")
    out = {"ok": False, "lines": []}
    log = out["lines"].append
    w = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    cur = w.get_outermost().get_name()
    # ALLOW-LIST (2026-11-19: WP detection failed and the script switched away from L_HK_Map):
    # only switch from the empty startup level or one of our own sandbox levels.
    wp = not (cur in EMPTY_LEVELS or cur.startswith(sandbox_root))
    dirty = [p.get_name() for p in (unreal.EditorLoadingAndSavingUtils.get_dirty_map_packages() or [])] + \
            [p.get_name() for p in (unreal.EditorLoadingAndSavingUtils.get_dirty_content_packages() or [])]
    # loading INTO a WP map is fine; switching AWAY from one by script is what crashes. So L_HK_Map is an
    # allowed target, but only from L_Login / a sandbox level (checked below), with nothing unsaved.
    if not (map_path.startswith(sandbox_root) or map_path in EMPTY_LEVELS or map_path in OPEN_TARGETS):
        log("REFUSED: target not in sandbox")
    elif wp:
        log("REFUSED: current world %s is not L_Login / a sandbox level - Hong switches maps himself" % cur)
    elif dirty:
        log("REFUSED: unsaved packages %s" % dirty[:10])
    else:
        out["ok"] = bool(unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).load_level(map_path))
        log("loaded %s: %s (was %s)" % (map_path, out["ok"], cur))
    json.dump(out, open(result_file, "w"))
    return out
