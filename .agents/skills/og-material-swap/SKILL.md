---
name: og-material-swap
description: Swap legacy/third-party materials in a ProjectOG / IMMO (UE5, IMMO_Client) map onto approved master materials under /Game/OG2/IMMOArts/Materials while preserving the look, with a review map of converted copies, A/B captures, optional MI consolidation, and an in-place write-back to the original MIs in pending P4 changelists. This skill should be used when Hong asks to audit material parents in a map, convert/reparent MIs (e.g. M_EV_Scene_Emissive to M_Emissive_Lit_Simple), build a side-by-side review map, compare before/after, merge near-duplicate MIs, or apply approved conversions to the original assets.
agent_created: true
---

# OG material swap (audit → propose → review → apply)

Hong's goal: every root material used in a map comes from `/Game/OG2/IMMOArts/Materials/` (MI locations
don't matter), with the look preserved and **as few new MIs as possible**. Nothing is ever submitted.

Runs in Hong's open editor through the og-texture-pipeline bridge:
```
PY=C:/Users/hongczhu/.workbuddy/binaries/python/envs/toolbuild/Scripts/python.exe
R=C:/Users/hongczhu/.workbuddy/skills/og-texture-pipeline/scripts/ue_run.py
export MSYS_NO_PATHCONV=1            # and pass Windows-style paths (C:/...), never ~ or /c/
$PY $R <skill>/scripts/ue/<module>.py '<json params>' --timeout 600
```
Offline scripts run from a job folder: `OG_SWAP_WORK=<job dir> OG_SWAP_SUB=<subfolder> $PY <skill>/scripts/offline/x.py`.

## Quick start — use `scripts/swap.py`
`python scripts/swap.py <job.json> <step>`; steps `status audit collect probe propose copies review capture
consolidate bpscan writeback` (+ `ue <module> <json>`). Batching, retries, crash check, sandbox P4 revert and
summaries are built in. **Use it instead of writing inline code** (Hong). Details `references/swap-cli.md`,
job template `scripts/job_template.json`. The step-by-step rules below still apply.

## Hard rules (read before every write)

- Read `references/safety.md` first. It has the P4 rules, sandbox paths, map-switch and crash rules.
- **Never submit.** Never `p4 add` sandbox files. Every create/save in the sandbox gets P4-added even with
  auto-add off → always `p4 revert -k <sandbox>/...` afterwards and check `p4 opened`.
- Sandbox only: `/Game/Developers/hongczhu/<Job>/`. Originals are only ever touched in step 7.
- No scripted map switch from a World Partition map. Hong opens maps himself.
- Show a plan and wait for approval before steps 4 (copies), 6 (consolidation) and 7 (write-back).

## Pipeline

| # | Step | Scripts | Writes |
|---|---|---|---|
| 1 | **Audit** parents of a map (registry walk incl. nested level instances) | `ue/audit_material_parents.py` → `offline/analyze_audit.py` | no |
| 2 | **Collect objects** actually rendered (needs the map/LI loaded) + classify by feature in use | `ue/collect_objects.py` → `offline/classify_emissive_objects.py` | no |
| 3 | **Propose** per-MI conversion from a recipe (exact rules + policy + overrides) | `ue/probe_mi_full.py`, `ue/probe_master_params.py`, `offline/build_convert_proposal.py` | no |
| 4 | **Copies** of the MIs, converted, in the sandbox; verify by read-back | `ue/make_copies.py`, `ue/delete_copies.py`, `ue/probe_mi_full.py` | sandbox |
| 5 | **Review map** ORIGINAL vs CONVERTED + **A/B report** (4 views × 2 exposures). Standard env only: 1 sun + atmosphere + height fog + sky light + 1 PPV | `ue/create_review_map.py`, `ue/setup_review_env.py`, `ue/populate_review_map.py`, `ue/verify_review_map.py`, `ue/capture_pairs.py`, `offline/build_ab_report.py` | sandbox |
| 6 | **Consolidate** near-identical solid-colour MIs (optional) | `ue/probe_litsimple_family.py`, `ue/probe_mi_users.py`, `offline/analyze_consolidation.py`, `ue/probe_referencers.py` | no (preview via step 4/5) |
| 7 | **Apply / write-back** to the ORIGINAL MIs in place | `ue/writeback_originals.py` | originals (P4 edit) |

Iterate 3→5 until Hong is happy (brightness overrides go in `<job>/brightness_overrides.json`,
merges in `<job>/consolidation_map.json`; examples in `recipes/`).

Details per step, the recipe format and the emissive recipe: `references/pipeline.md`.

## Step 7: apply to the original assets (write-back)

Goal: make the **original** MIs equal the approved copies, **without creating new MIs**. Asset paths don't change,
so meshes, actors, BPs and levels need no edit.

1. **Preconditions**
   - Hong opens an **empty level** that references none of the target MIs (the startup map L_Login worked), then run
     `ue/check_world_clear.py {"targets": [...]}`; continue only if `safe` is true.
     Reparenting a MIC while a live MID of it renders crashes the editor
     (`UniformExpressionCache.CachedUniformExpressionShaderMap == ...GetRenderingThreadShaderMap()`).
   - `p4 fstat` every target: skip files opened by others; **if have≠head, inspect the head revision first**
     (`p4 print` into `_wb_probe_tmp`). It may be a rename, which leaves a redirector at the old path, or new edits that change
     the conversion. Re-probe and re-propose rather than blindly syncing.
   - Find **child MIs** of every target (`ue/probe_referencers.py`, class MaterialInstanceConstant). Children that
     only overrode old-master params (e.g. `*_Off`: EmissiveBrightness 0 / TurnOffLight) must be translated too:
     add entries with `keep_parent: true` and the new params (`EmissiveSwitch 0`).
   - **Scan Blueprints for parameter names** (mandatory). BPs often create a MID from a target MI and set params by
     the OLD master's names, which silently stop working on the new master (cost us 10 BPs on Atrium). Run
     `ue/probe_referencers.py` on the targets → Blueprint referencers → `ue/probe_bp_param_writes.py` (dumps graphs) →
     compare every `ParameterName` pin default with the new master's parameter names. Plan the BP fix together with
     the write-back (see "Blueprint parameter fix" below).
2. **Plan to Hong**: the file list, grouping into CLs, what is skipped and why, and the BP fixes. Wait for approval.
3. Create pending CLs (one per group, description says "NOT submitted"):
   `p4 --field "Description=..." --field "Files=" change -o | p4 change -i`
4. `ue/writeback_originals.py` with `dry_run: true`, then `dry_run: false` **in batches of ~10** (`only=[...]`).
   It checks out in the editor's P4 session, clears params, reparents, writes the approved values, saves, and reads back.
   Merged MIs (`merged_into`) get the keep MI's values, so the later reference repoint has no visual change.
5. After every batch:
   - `p4 diff -sa` (what was actually saved);
   - `p4 reopen -c <CL> <depotFile>` (the editor puts files into default). Use **depot paths** from `p4 -ztag fstat`;
     CampDraft lives in the `//CampDraft/...` depot. Strip `\r` from any Python-written list before feeding bash;
   - check the read-back mismatches;
   - `p4 opened` to confirm only intended files are open.
6. If the editor dies mid-run:
   - read `Saved/Crashes/<latest>/CrashContext.runtime-xml`;
   - list checked-out vs saved files;
   - checked out but unsaved files are unchanged; leave them in the CL or `p4 revert` only those;
   - tell Hong the exact state; resume with `only=` for the remaining files after he reopens the editor.
7. Finally:
   - re-run step 1 on the map: the converted roots should now be allowed;
   - delete the sandbox copies only when Hong says so.
8. Report: the CL numbers and files per CL, saved vs unsaved, skipped files and why, and what is left (consolidation repoint).

New MIs are acceptable only when unavoidable, e.g. one original MI is shared by surfaces that need different
values. Then create it next to the original (not in the sandbox), add it to the CL, and list it explicitly.

## Blueprint parameter fix (with or right after write-back)

`ue/fix_bp_param_names.py {"plan":[{"bp":..., "rules":[{"old","new","divide_by"?}]}], "dry_run": true}`:
- checks out the BP, renames `ParameterName` pins, optionally inserts `value / divide_by` (KismetMathLibrary
  Divide_DoubleDouble) between the existing value source and the Value pin;
- compiles (`IGMaestroGraphAPI.compile_blueprint_with_results`) and saves only if it compiled; skips `*_MERGED`
  compiler-copy graphs.

Emissive mapping that preserves per-instance looks:
- `EmissiveColor` / `Color` → `Emissive Color` (exact);
- old brightness multiplier → `EmissiveSwitch` (a linear multiplier on the new master) divided by the source MI's old
  `EmissiveBrightness`, so that old-baseline = 1 (StreetLamp: / 25);
- TTP `Intensity` (baseline 1) → `EmissiveSwitch`.

Verify with `ue/check_bp_mid_params.py`, which reads the live MIDs of placed instances, and then re-run the scan; it should report no unknown names.
Read variable defaults and instance values with `ue/probe_bp_vars.py` before choosing a divisor. Gameplay-owned
BPs (`OG2/Gameplay/...`) should be flagged to Hong.

## Consolidation repoint (after write-back, separate approval)

The merge targets already carry identical values after step 7. Repointing references to the keep MI is a
cleanup with no visual change. Scope it to production content: skip `/Developers/`, `/CampDraft/`, HLOD
(regenerate) and the sandbox. Expect many external-actor files across other maps; list them per map first.

## Editor crashes
Before writing any in-editor module read `~/.workbuddy/skills/og-texture-pipeline/references/ue-crash-log.md`. After any bridge call that ends with the editor gone, run `og-texture-pipeline/scripts/check_last_crash.py`, and if our script caused it, add an entry (cause + guard) to that log before continuing. Never retry the same call blindly.
