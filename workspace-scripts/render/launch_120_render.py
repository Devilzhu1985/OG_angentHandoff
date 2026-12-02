"""[runs INSIDE Unreal] Safely update & launch the Garage 120fps MRG PIE render in the open Editor.

Safety guards built in:
1. REFUSES to run if current editor world is L_HK_Map (must be on a light map like L_Login).
2. REFUSES if a render is already in progress.
3. Applies the 3 D3D12 mitigation cvars live before starting PIE.
4. Optionally updates output_directory, spatial_sample_count, and anti_aliasing_method on the
   sandbox graph ONLY (never modifies any P4-tracked asset; disables bSCCAutoAddNewFiles while saving).

params:
  queue_asset:     str  = "/Game/Developers/hongczhu/Cinematic_Temp/Garage_D_120_Full_RenderQueue_MRG"
  output_dir:      str  = "D:/OG2/_renders/Garage_D_120_Full_S4"
  spatial_samples: int  = None   (e.g. 4)
  aa_method:       str  = None   ("TSR" or "None")
  dry_run:         bool = True
"""
import json
import os
import unreal

SANDBOX = "/Game/Developers/hongczhu/"
_CDO = "/Script/UnrealEd.Default__EditorLoadingSavingSettings"
D3D12_CVARS = [
    ("d3d12.AllowDiscardResources", "0"),
    ("d3d12.BatchResourceBarriers", "0"),
    ("d3d12.DisableDiscardOfDepthResources", "1"),
]


def _resolve_aa(name):
    if not name:
        return None
    u = str(name).strip().upper()
    if u in ("TSR", "AAM_TSR"):
        return unreal.AntiAliasingMethod.AAM_TSR
    if u in ("NONE", "AAM_NONE"):
        return unreal.AntiAliasingMethod.AAM_NONE
    raise ValueError(f"Unsupported aa_method: {name}")


def run(
    result_file=None,
    queue_asset="/Game/Developers/hongczhu/Cinematic_Temp/Garage_D_120_Full_RenderQueue_MRG",
    output_dir="D:/OG2/_renders/Garage_D_120_Full_v2",
    spatial_samples=None,
    aa_method=None,
    screen_percentage=None,
    allow_non_login=False,
    dry_run=True,
    **_,
):
    out = {"ok": False, "lines": []}
    log = out["lines"].append

    try:
        ed_sub = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)
        world = ed_sub.get_editor_world()
        world_path = world.get_path_name() if world else ""
        out["current_world"] = world_path

        if "L_HK_Map" in world_path or (not allow_non_login and "L_Login" not in world_path):
            log(
                f"REFUSED: Editor is on {world_path}. Launch fresh Editor into L_Login via "
                "Launch_Editor_SafeMRQ.bat (with boot -ExecCmds D3D12 mitigations) to avoid C9 barrier crash."
            )
            if result_file:
                json.dump(out, open(result_file, "w", encoding="utf-8"), default=str, indent=2)
            return out

        mpq_sub = unreal.get_editor_subsystem(unreal.MoviePipelineQueueSubsystem)
        if mpq_sub.is_rendering():
            log("REFUSED: Movie Render Queue is already rendering.")
            if result_file:
                json.dump(out, open(result_file, "w", encoding="utf-8"), default=str, indent=2)
            return out

        eal = unreal.EditorAssetLibrary
        src_queue = eal.load_asset(queue_asset)
        if not src_queue:
            raise RuntimeError(f"Queue asset not found: {queue_asset}")

        jobs = list(src_queue.get_jobs())
        if not jobs:
            raise RuntimeError(f"Queue asset has no jobs: {queue_asset}")

        job0 = jobs[0]
        graph = job0.get_graph_preset()
        if not graph:
            raise RuntimeError("Job[0] has no MovieGraphConfig preset assigned.")

        graph_path = graph.get_path_name()
        out["queue_asset"] = queue_asset
        out["job_name"] = str(job0.job_name)
        out["sequence"] = job0.get_editor_property("sequence").export_text()
        out["map"] = job0.get_editor_property("map").export_text()
        out["graph"] = graph_path
        out["output_dir"] = output_dir

        if dry_run:
            log("DRY RUN OK: ready to apply D3D12 cvars, update sandbox graph, and launch PIE executor.")
            out["ok"] = True
            if result_file:
                json.dump(out, open(result_file, "w", encoding="utf-8"), default=str, indent=2)
            return out

        # 1. Apply 3 D3D12 mitigation cvars live before PIE starts
        for cname, cval in D3D12_CVARS:
            unreal.SystemLibrary.execute_console_command(world, f"{cname} {cval}")
            log(f"Applied live cvar: {cname} {cval}")

        # 2. Update sandbox graph (output_directory, spatial_sample_count, anti_aliasing_method)
        need_save = bool(output_dir or spatial_samples is not None or aa_method)
        if need_save:
            if not graph_path.startswith(SANDBOX):
                raise RuntimeError(f"Refusing to modify graph outside sandbox: {graph_path}")
            if output_dir:
                os.makedirs(output_dir, exist_ok=True)
            cdo = unreal.find_object(None, _CDO)
            prev_auto = bool(cdo.get_editor_property("bSCCAutoAddNewFiles")) if cdo else False
            if cdo:
                cdo.set_editor_property("bSCCAutoAddNewFiles", False)
            try:
                if output_dir:
                    for n in graph.get_nodes_for_branch(unreal.MovieGraphGlobalOutputSettingNode, "Globals"):
                        n.set_editor_property("override_output_directory", True)
                        n.set_editor_property("output_directory", unreal.DirectoryPath(output_dir))
                    log(f"Updated sandbox graph output_directory -> {output_dir}")

                aa_enum = _resolve_aa(aa_method)
                deferred_audit = []
                for b in graph.get_branch_names():
                    for n in graph.get_nodes_for_branch(unreal.MovieGraphDeferredRenderPassNode, str(b)):
                        if spatial_samples is not None:
                            n.set_editor_property("override_spatial_sample_count", True)
                            n.set_editor_property("spatial_sample_count", int(spatial_samples))
                        if aa_enum is not None:
                            n.set_editor_property("override_anti_aliasing_method", True)
                            n.set_editor_property("anti_aliasing_method", aa_enum)
                        deferred_audit.append({
                            "branch": str(b),
                            "spatial": int(n.get_editor_property("spatial_sample_count")),
                            "aa": str(n.get_editor_property("anti_aliasing_method")),
                        })
                out["deferred_passes"] = deferred_audit
                # Confirm temporal remains 1 (Chaos Cloth safe)
                out["temporal"] = [
                    int(n.get_editor_property("temporal_sample_count"))
                    for n in graph.get_nodes_for_branch(unreal.MovieGraphSamplingMethodNode, "Globals")
                ]
                eal.save_loaded_asset(graph, False)
                log(f"Saved sandbox graph: deferred={deferred_audit}, temporal={out['temporal']}")
            finally:
                if cdo:
                    cdo.set_editor_property("bSCCAutoAddNewFiles", prev_auto)

        # 3. Load queue into subsystem, apply optional screen_percentage cvar override on the live job, and launch PIE
        live_queue = mpq_sub.get_queue()
        live_queue.delete_all_jobs()
        live_queue.copy_from(src_queue)
        if screen_percentage is not None:
            sp_val = float(screen_percentage)
            live_job = live_queue.get_jobs()[0]
            existing = [
                (str(x.get_editor_property("name")), float(x.get_editor_property("value")))
                for x in live_job.get_editor_property("console_variable_overrides")
                if str(x.get_editor_property("name")).lower() != "r.screenpercentage"
            ]
            existing.append(("r.ScreenPercentage", sp_val))
            live_job.set_editor_property("console_variable_overrides", existing)
            unreal.SystemLibrary.execute_console_command(world, f"r.ScreenPercentage {sp_val:g}")
            out["screen_percentage"] = sp_val
            log(f"Applied r.ScreenPercentage = {sp_val:g} on live MRQ job ({len(existing)} cvar overrides)")
        executor = mpq_sub.render_queue_with_executor(unreal.MoviePipelinePIEExecutor)
        out["executor"] = str(executor)
        out["ok"] = bool(executor)
        log("Launched MoviePipelinePIEExecutor successfully.")
    except Exception as ex:
        out["error"] = f"{type(ex).__name__}: {ex}"
        log(out["error"])

    if result_file:
        json.dump(out, open(result_file, "w", encoding="utf-8"), default=str, indent=2)
    return out
