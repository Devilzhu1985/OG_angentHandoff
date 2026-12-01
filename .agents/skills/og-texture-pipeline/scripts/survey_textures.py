#!/usr/bin/env python3
"""Read-only survey of a texture folder, using MRO Packer's own classifier.

The point is that this cannot disagree with the tool: it imports mro_packer and
calls the same scan/classify/name functions the packer runs, so a set reported
here as BUILD with output T_Foo_MRO.png is exactly what the packer will do.
Nothing is written unless --json is passed.

    python survey_textures.py "<folder>" [--recursive] [--json report.json]

Exit code 0 even when problems are found - the findings are in the report, not
in the status. Non-zero only when the folder cannot be scanned at all.
"""
import argparse
import json
import os
import sys

# The skill bundles mro_packer.py in scripts/lib; MRO_PACKER_HOME overrides it
# (e.g. to test a newer copy in the tool's workspace).
HOME = os.environ.get(
    "MRO_PACKER_HOME",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"),
)
if HOME not in sys.path:
    sys.path.insert(0, HOME)

try:
    import mro_packer as mp
except ImportError as e:  # pragma: no cover - environment problem, not data
    sys.exit(f"cannot import mro_packer from {HOME}: {e}\n"
             f"set MRO_PACKER_HOME to the folder holding mro_packer.py")

from PIL import Image  # noqa: E402  (import after sys.path is set)

SLOTS = ("mro", "spec", "metal", "rough", "ao", "basecolor", "normal", "height")
MODES_16BIT = ("I", "I;16", "I;16B", "I;16L", "I;16N", "F")


def probe(path):
    """Size and bit depth without decoding pixels."""
    try:
        with Image.open(path) as im:
            return im.size, im.mode
    except Exception as e:
        return None, f"unreadable ({e})"


def build_record(a):
    """One asset, described the way the packer will treat it."""
    maps, sizes, warns = {}, {}, []
    for slot in SLOTS:
        p = getattr(a, slot, None)
        if not p:
            continue
        maps[slot] = p
        size, mode = probe(p)
        sizes[slot] = size
        if size is None:
            warns.append(f"{slot}: {mode}")
        elif mode in MODES_16BIT and p.lower().endswith(".png"):
            warns.append(f"{slot}: 16-bit PNG - read back as 8-bit")

    if a.assemble:
        mode = "BUILD"
    elif a.mro:
        mode = "PACK"
    else:
        mode = "INCOMPLETE"

    outs = mp.assemble_outputs(a) if getattr(a, "assemble", False) else None
    out_names = []
    if outs:
        out_names.append(os.path.basename(outs["mro"]))
        for k in ("d", "n"):
            if k in outs:
                out_names.append(os.path.basename(outs[k]))
    elif mode == "PACK":
        out_names.append(os.path.basename(a.mro) + "  (overwritten in place)")
    else:
        out_names.append("-")

    # Which channels fall back to a default. Only meaningful for a BUILD: a
    # pack leaves G and B alone, so quoting defaults there is noise that reads
    # like the roughness is about to be overwritten.
    defaulted = ([k for k in ("metal", "spec", "rough", "ao") if not maps.get(k)]
                 if mode == "BUILD" else [])

    # Height is excluded: it is never packed and never copied, so a height map
    # of a different size is not a mismatch that will cost anything.
    used = {s: v for s, v in sizes.items() if s != "height" and v}
    if len({tuple(v) for v in used.values()}) > 1:
        warns.append("resolution mismatch: " +
                     ", ".join(f"{s}={used[s][0]}x{used[s][1]}" for s in sorted(used)))
    if getattr(a, "weak", False):
        warns.append("weak name match - check the slot assignment")
    if getattr(a, "extra", 0):
        warns.append(f"{a.extra} same-kind file(s) ignored")
    if mode == "BUILD":
        ext = os.path.splitext(maps.get("rough") or maps.get("ao") or "")[1].lower()
        if ext and ext not in mp._WRITABLE_EXTS:
            warns.append(f"source type {ext} is not writable - MRO will fall back to .png")

    return {
        "name": a.name,
        "folder": a.folder,
        "mode": mode,
        "maps": {k: os.path.basename(v) for k, v in maps.items()},
        "sizes": {k: (f"{v[0]}x{v[1]}" if v else None) for k, v in sizes.items()},
        "outputs": out_names,
        "defaulted_channels": defaulted,
        "warnings": warns,
    }


def stray_files(root, recursive):
    """Files the scan will never see - mostly PSD, which is not readable."""
    out = []
    for dirpath, _dirs, files in os.walk(root):
        if not recursive and os.path.abspath(dirpath) != os.path.abspath(root):
            continue
        for f in sorted(files):
            ext = os.path.splitext(f)[1].lower()
            if ext in (".psd", ".psb"):
                out.append(os.path.join(dirpath, f))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder")
    ap.add_argument("--recursive", "-r", action="store_true",
                    help="walk subfolders (matches the packer's --recursive)")
    ap.add_argument("--json", dest="json_out", metavar="PATH",
                    help="write the report as JSON as well as printing it")
    args = ap.parse_args()

    root = os.path.abspath(args.folder)
    if not os.path.isdir(root):
        sys.exit(f"not a folder: {root}")

    assets = mp.scan_assets(root, recursive=args.recursive)
    records = [build_record(a) for a in assets]

    counts = {}
    for r in records:
        counts[r["mode"]] = counts.get(r["mode"], 0) + 1

    print("=" * 72)
    print(f"survey  {root}")
    print(f"        {'recursive' if args.recursive else 'single folder'}"
          f"   {len(records)} set(s): "
          + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))
    print("=" * 72)

    for r in records:
        print(f"\n[{r['mode']}] {r['name']}")
        print(f"    folder   {r['folder']}")
        for slot in SLOTS:
            if slot in r["maps"]:
                print(f"    {slot:9} {r['maps'][slot]}"
                      + (f"  {r['sizes'][slot]}" if r["sizes"][slot] else ""))
        print(f"    ->       {', '.join(r['outputs'])}")
        if r["defaulted_channels"]:
            defaults = ", ".join(
                f"{k}={mp.ASSEMBLE_DEFAULTS[k]}" for k in r["defaulted_channels"])
            print(f"    default  {defaults}")
        for w in r["warnings"]:
            print(f"    !!       {w}")

    strays = stray_files(root, args.recursive)
    if strays:
        print("\n" + "-" * 72)
        print("not readable by the tool - convert before importing:")
        for p in strays:
            print(f"    {p}")

    print("\n" + "-" * 72)
    if any(r["mode"] == "INCOMPLETE" for r in records):
        print("INCOMPLETE sets have no packed map and no roughness/AO to build")
        print("from - the packer will skip them. Check the slot assignment above.")
    print("dry run first:")
    flag = " --recursive" if args.recursive else ""
    print(f'  MRO_Packer_CLI.exe --folder "{root}"{flag} --dry-run')
    print("then, once the names are agreed:")
    print(f'  MRO_Packer_CLI.exe --folder "{root}"{flag}')
    print("\nsurvey is read-only; nothing has been written to the texture folders.")

    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump({"root": root, "sets": records, "strays": strays}, f,
                      indent=2, ensure_ascii=False)
        print(f"\nJSON report: {args.json_out}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
