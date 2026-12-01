"""[runs INSIDE Unreal] Replace an existing texture's pixels in place from an
image file, keeping EVERY setting the asset already has (compression, group,
virtual texture, LOD bias, mips, filter, adjustments...). p4 edit first; auto
p4-add switched off for the run; never adds, never submits. Re-exports after
saving so the caller can compare pixels.

params: texture="/Game/.../T_x", source="D:/.../T_x.png", dry_run=True,
        out_dir="<folder for the verification PNG>"
Dry run is the default - pass dry_run=False to write.
"""
import json
import os
import tempfile

import unreal

eal = unreal.EditorAssetLibrary

PROPS = ["compression_settings", "lod_group", "srgb", "virtual_texture_streaming",
         "mip_gen_settings", "never_stream", "filter", "address_x", "address_y",
         "lod_bias", "max_texture_size", "compression_no_alpha", "compression_quality",
         "power_of_two_mode", "flip_green_channel", "mip_load_options",
         "adjust_brightness", "adjust_brightness_curve", "adjust_saturation",
         "adjust_vibrance", "adjust_rgb_curve", "adjust_hue", "adjust_min_alpha",
         "adjust_max_alpha", "chroma_key_texture", "defer_compression",
         "lossy_compression_amount", "oodle_texture_sdk_version", "downscale",
         "preserve_border", "do_scale_mips_for_alpha_coverage"]

_CDO = "/Script/UnrealEd.Default__EditorLoadingSavingSettings"
_AUTO = "bSCCAutoAddNewFiles"


def _file(path):
    content = os.path.abspath(unreal.Paths.convert_relative_path_to_full(
        unreal.Paths.project_content_dir()))
    return os.path.join(content, *path.split(".")[0][len("/Game/"):].split("/")) + ".uasset"


def _capture(t):
    d = {}
    for k in PROPS:
        try:
            d[k] = t.get_editor_property(k)
        except Exception:
            pass
    return d


def _export(t, out):
    task = unreal.AssetExportTask()
    task.object = t
    task.filename = out
    task.automated = True
    task.prompt = False
    task.replace_identical = True
    task.exporter = unreal.TextureExporterPNG()
    return bool(unreal.Exporter.run_asset_export_task(task))


def run(result_file=None, texture="", source="", dry_run=True, out_dir="", **_):
    out_dir = out_dir or os.path.join(tempfile.gettempdir(), "og_probe")
    os.makedirs(out_dir, exist_ok=True)
    out = {"ok": False, "lines": [], "assets": [], "unexpected_add": []}
    log = out["lines"].append
    try:
        t = eal.load_asset(texture)
        if not t or not os.path.isfile(source):
            log("missing texture (%s) or source (%s)" % (bool(t), source))
            return out
        before = _capture(t)
        log("settings kept: " + ", ".join("%s=%s" % (k, v) for k, v in before.items()))
        fn = _file(texture)
        if dry_run:
            log("dry run: would p4 edit %s and reimport from %s" % (fn, source))
            out["ok"] = True
            return out
        if not os.access(fn, os.W_OK):
            ok = bool(unreal.SourceControl.check_out_file(fn))
            log("p4 edit: %s" % ("ok" if ok else unreal.SourceControl.last_error_msg()))
            if not ok:
                return out
        cdo = unreal.find_object(None, _CDO)
        prev = bool(cdo.get_editor_property(_AUTO))
        cdo.set_editor_property(_AUTO, False)
        try:
            folder, name = texture.split(".")[0].rsplit("/", 1)
            task = unreal.AssetImportTask()
            task.set_editor_property("filename", source)
            task.set_editor_property("destination_path", folder)
            task.set_editor_property("destination_name", name)
            task.set_editor_property("automated", True)
            task.set_editor_property("replace_existing", True)
            task.set_editor_property("replace_existing_settings", False)
            task.set_editor_property("save", False)
            task.set_editor_property("factory", unreal.TextureFactory())
            unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
            t = eal.load_asset(texture)
            changed = []
            for k, v in before.items():
                try:
                    if t.get_editor_property(k) != v:
                        t.set_editor_property(k, v)
                        changed.append(k)
                except Exception as e:
                    log("could not restore %s: %s" % (k, e))
            log("restored after import: %s" % (", ".join(changed) or "nothing needed"))
            after = _capture(t)
            diff = [k for k in before if after.get(k) != before[k]]
            log("settings differ after restore: %s" % (diff or "none"))
            saved = bool(eal.save_asset(texture, only_if_is_dirty=False))
            log("saved: %s" % saved)
        finally:
            cdo.set_editor_property(_AUTO, prev)
        try:
            st = unreal.SourceControl.query_file_state(fn)
            log("p4: added=%s checked_out=%s" % (st.get_editor_property("is_added"),
                                                 st.get_editor_property("is_checked_out")))
            if st.get_editor_property("is_added"):
                out["unexpected_add"].append(fn)
        except Exception:
            pass
        ex = os.path.join(out_dir, "after_fix__" + t.get_name() + ".png")
        out["exported"] = ex if _export(t, ex) else "export failed"
        out["size"] = [t.blueprint_get_size_x(), t.blueprint_get_size_y()]
        out["assets"].append({"path": texture, "role": "texture", "action": "replace",
                              "ok": saved, "file": fn})
        out["ok"] = saved and not diff
    except Exception as e:
        log("ERROR %s" % e)
    finally:
        if result_file:
            with open(result_file, "w", encoding="utf-8") as f:
                json.dump(out, f, indent=2, default=str)
    return out
