# swap.py — one-command driver (use this; don't hand-write bridge/batch code)

`PY=C:/Users/hongczhu/.workbuddy/binaries/python/envs/toolbuild/Scripts/python.exe`
`W=~/.workbuddy/skills/og-material-swap/scripts/swap.py` — `$PY $W <job.json> <step>`
Job: copy `scripts/job_template.json` into the job folder; `data` = subfolder holding all JSON (it is
OG_SWAP_WORK/OG_SWAP_SUB for the offline scripts). Shares bridge/P4 helpers with og-type-c-atlas `tc.py`
(retries while busy, crash check on a dropped bridge, `p4 revert -k` of the sandbox).

| step | does | Hong |
|---|---|---|
| `status` | new crashes, current world, sandbox files open in P4 | |
| `audit` | registry audit of `map` → `audit.json`, `report/roots.csv` + bucket summary | |
| `collect` | rendered objects (map/LI must be LOADED by Hong) → `objects.json` → classify → `review_layout.json` | opens map |
| `probe` | MI state + parent chains of the convert groups → `convert_state.json`; old masters → `em_roots.json` | |
| `propose` | recipe → `convert_proposal.json` + csv; re-classify (layout gets the copies) | reviews csv |
| `copies` | sandbox copies (`<sandbox>/Copies`), read-back check vs proposal, revert -k | approves plan first |
| `review` | review map create/open, standard env (`night`), populate, verify | |
| `capture` | 4 views × exposures (`exposures`), batches of 30 → `report/emissive_AB_report.html` | reviews report |
| `consolidate` | reuse-first merge analysis → edit `consolidation_map.json`, re-run propose/copies/review | approves |
| `bpscan` | BPs + child MIs referencing the targets; ParameterName pins unknown to `new_master` | mandatory before writeback |
| `writeback --yes [--batch 10]` | empty level, world-clear check, dry run, named CL, batches, reopen into CL | approves; never submit |
| `ue <module> '<json>'` | raw bridge call | |

Parametrised (were Atrium-only): `make_copies`/`delete_copies` take `copy_root`; offline scripts read
`OG_SWAP_COPY_ROOT`, `OG_SWAP_ANCHOR` (bounds filter, "" = off), `OG_SWAP_TITLE`. Defaults = Atrium values,
regression: offline classify + proposal on the saved Atrium data reproduce the reviewed proposal byte for byte.

`bpscan` is BP-wide: it lists every ParameterName pin the new master doesn't know, also on MIDs of other
materials in the same BP → confirm the MID's source before fixing.

Tested 2026-11-19 on a copy of the Atrium job (`ue/swap_cli_test/job.json`): status, audit (5 s), probe (42 s),
propose, copies (4 MIs, 0 mismatches), bpscan (61 BPs, 33 s), writeback refuses without `--yes`.
Not yet run through the tool: collect, review, capture, consolidate, real writeback.
