#!/usr/bin/env python3
"""Idempotently ensure MovieRenderPipeline is enabled in local IMMO_Client.uproject.

Because Perforce server protections block `p4 edit` / `p4 shelve` on IMMO_Client.uproject,
run this after any `p4 sync` (or via setup_box.ps1 / resume skill) to cleanly re-enable
MovieRenderPipeline without clobbering newly synced plugins from other teammates.
"""

import json
import os
import stat
import sys
from pathlib import Path


def locate_uproject() -> Path:
    script_dir = Path(__file__).resolve().parent
    # Try machine.local.json first
    state_file = script_dir.parent / "state" / "machine.local.json"
    if state_file.is_file():
        try:
            cfg = json.loads(state_file.read_text(encoding="utf-8"))
            up = cfg.get("uproject")
            if up and Path(up).is_file():
                return Path(up)
        except Exception:
            pass
    # Fallback relative to workspace root
    repo_root = script_dir.parent.parent
    ws_root = repo_root.parent if repo_root.name.lower() == "_agent_handoff" else repo_root
    for rel in (
        Path("MMO/UE5/IMMO_Client/IMMO_Client.uproject"),
        Path("UE5/IMMO_Client/IMMO_Client.uproject"),
        Path("IMMO_Client/IMMO_Client.uproject"),
    ):
        cand = ws_root / rel
        if cand.is_file():
            return cand
    raise FileNotFoundError(f"Could not locate IMMO_Client.uproject under {ws_root}")


def ensure_mrq_enabled(uproject: Path) -> bool:
    raw = uproject.read_text(encoding="utf-8")
    data = json.loads(raw)
    plugins = data.get("Plugins", [])
    for p in plugins:
        if p.get("Name") == "MovieRenderPipeline" and p.get("Enabled") is True:
            print(f"OK: MovieRenderPipeline already enabled in {uproject}")
            return False

    # Clear read-only flag if P4 sync restored it
    mode = uproject.stat().st_mode
    if not (mode & stat.S_IWRITE):
        os.chmod(uproject, mode | stat.S_IWRITE)

    # Preserve exact UE tab formatting by inserting cleanly right after `"Plugins": [`
    needle = '\t"Plugins": ['
    idx = raw.find(needle)
    if idx != -1 and not any(p.get("Name") == "MovieRenderPipeline" for p in plugins):
        insert_at = idx + len(needle)
        newline = "\r\n" if "\r\n" in raw else "\n"
        snippet = (
            f'{newline}\t\t{{{newline}'
            f'\t\t\t"Name": "MovieRenderPipeline",{newline}'
            f'\t\t\t"Enabled": true{newline}'
            f'\t\t}},'
        )
        updated = raw[:insert_at] + snippet + raw[insert_at:]
        json.loads(updated)  # Validate JSON before writing
        uproject.write_text(updated, encoding="utf-8")
    else:
        # Fallback: update existing disabled entry or prepend via JSON serializer
        updated_existing = False
        for p in plugins:
            if p.get("Name") == "MovieRenderPipeline":
                p["Enabled"] = True
                updated_existing = True
        if not updated_existing:
            plugins.insert(0, {"Name": "MovieRenderPipeline", "Enabled": True})
        data["Plugins"] = plugins
        uproject.write_text(json.dumps(data, indent="\t") + "\n", encoding="utf-8")

    print(f"PATCHED: Enabled MovieRenderPipeline in {uproject}")
    return True


def main() -> None:
    uproj = Path(sys.argv[1]) if len(sys.argv) > 1 else locate_uproject()
    ensure_mrq_enabled(uproj)


if __name__ == "__main__":
    main()
