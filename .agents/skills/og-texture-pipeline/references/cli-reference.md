# CLI reference

Binary (old PC only): `C:\Users\hot_seat_12\WorkBuddy\2026-09-14-19-58-59\dist\MRO_Packer_CLI.exe`
On this machine run the same CLI from source: toolbuild python + `scripts/lib/mro_packer.py`.
(equivalent GUI: `dist\MRO_Packer.exe`, tabs **Pack** and **Build**).
Parser: `build_parser()` (5733), runner `run_cli()` (5864).

## Picking the inputs — use exactly one

| Form | Meaning |
|---|---|
| `--mro FILE --spec FILE` | one explicit pair |
| `--mro FILE --metal FILE` | explicit pair with a separate metallic source |
| `--folder DIR` | auto-classify one folder |
| `--folder DIR --recursive` / `-r` | walk a tree, group by folder+name (rejected with `--out`) |
| `--batch-dir DIR --mro-token T --spec-token T` | flat folder, match by token (defaults `MRO`, `Spec`) |

`--folder` on a set with **no packed map but with roughness or AO** triggers a
**BUILD**, not a failure. That is the whole import path for a folder of loose
channel maps.

## Flags that matter for an import pass

| Flag | Meaning |
|---|---|
| `--dry-run` | report and write nothing. Run this first, always |
| `--recursive` / `-r` | walk subfolders |
| `--from-basecolor` | derive the specular half from the basecolor when no spec map exists |
| `--convention studio\|even` | band layout. **studio is the project default** |
| `--metal-ps LO-HI` / `--spec-ps LO-HI` | manual band edges (studio = 180-255 / 115-140) |
| `--preset NAME` | applied before `--convention` and the manual bands |
| `--in-place` | overwrite the source (Pack mode default behaviour) |
| `--out FILE` | write elsewhere instead; rejected with `--recursive` |
| `--no-backup` | **do not use on an import pass** |
| `--metal-channel R\|G\|B\|Luma\|Max` | which channel of the metallic source to read; default = from the filename |
| `--spec-channel`, `--out-channel` | same idea for specular and for the destination channel |
| `--bit-depth 8\|16` | output depth |
| `--lang auto\|en\|zh` | UI language; machine tokens (`PACK`/`BUILD`/`ALBEDO`/`ERROR`) stay English |
| `--list-metals` | print the metal reference chart and exit |
| `--diag` | diagnostics |
| `--snippet` | print a decode snippet |

## Metal-albedo gate flags

| Flag | Meaning |
|---|---|
| `--no-check-albedo` | skip the check entirely |
| `--albedo-warn-only` | report `FAIL` but still write; stamps `albedo_override` |
| `--albedo-floor N` | override the floor; `<0` = use the chart floor (0.185733) |
| `--albedo-mask-threshold N` | metal mask cut-off, default 0.5 |
| `--albedo-raw` | raw numbers instead of the summary |

## Example commands

```bat
MRO_Packer_CLI.exe --folder "D:\textures\KWC\CounterKiosk_A" --dry-run
MRO_Packer_CLI.exe --folder "D:\textures\KWC" --recursive --from-basecolor
MRO_Packer_CLI.exe --mro Kiosk_MRO.png --spec Kiosk_Spec.png --convention studio --dry-run
MRO_Packer_CLI.exe --mro Kiosk_MRO.png --spec Kiosk_Spec.png --metal-ps 180-255 --spec-ps 115-140 --dry-run --snippet
```

## Exit codes

| Code | Meaning |
|---|---|
| **0** | success |
| **1** | a job failed — **including a blocked metal-albedo check** |
| **2** | bad arguments: `--folder` with no packed map and nothing to build, a basecolor with no spec and no `--from-basecolor`, `--out` with `--recursive`, overlapping bands, `--sweep` without an MRO/spec |

Exit 1 on a blocked check is deliberate: a blocked write is a failure, not a
silent skip. Do not treat it as "nothing happened" — read the `ALBEDO` line.

## Log tokens to grep for

`PACK` · `BUILD` · `SKIP` · `NOTE` · `ALBEDO PASS` · `ALBEDO FAIL` ·
`ALBEDO NOT CHECKED: <reason>` · `ALBEDO NO METAL:` · `SIZE ... resampled WxH -> WxH`
