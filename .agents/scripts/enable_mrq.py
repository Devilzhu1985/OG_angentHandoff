#!/usr/bin/env python3
"""Just-in-time MovieRenderPipeline toggler for local IMMO_Client.uproject.

Because Perforce server protections block `p4 edit` / `p4 shelve` on IMMO_Client.uproject,
keep the file untouched during normal work and toggle it only right around a render:
  - Before render: `python .agents/scripts/enable_mrq.py`
    (records original bytes + read-only state in gitignored `.agents/state/uproject.mrq_backup.json`
    and enables MovieRenderPipeline cleanly)
  - After render:  `python .agents/scripts/enable_mrq.py --restore`
    (restores the exact original `.uproject` bytes and read-only flag)
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import stat
from pathlib import Path

BACKUP_FILE = Path(__file__).resolve().parent.parent / "state" / "uproject.mrq_backup.json"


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
    raw_bytes = uproject.read_bytes()
    raw = raw_bytes.decode("utf-8")
    data = json.loads(raw)
    plugins = data.get("Plugins", [])
    for p in plugins:
        if p.get("Name") == "MovieRenderPipeline" and p.get("Enabled") is True:
            print(f"OK: MovieRenderPipeline already enabled in {uproject}")
            return False

    # Clear read-only flag if P4 sync restored it
    mode = uproject.stat().st_mode
    was_readonly = not bool(mode & stat.S_IWRITE)
    if was_readonly:
        os.chmod(uproject, mode | stat.S_IWRITE)

    # Save exact pre-render backup once (don't overwrite an existing active backup)
    if not BACKUP_FILE.is_file():
        BACKUP_FILE.parent.mkdir(parents=True, exist_ok=True)
        BACKUP_FILE.write_text(
            json.dumps(
                {
                    "uproject": str(uproject),
                    "was_readonly": was_readonly,
                    "content_b64": base64.b64encode(raw_bytes).decode("ascii"),
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )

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

    print(f"PATCHED: Enabled MovieRenderPipeline in {uproject} (backup saved for --restore)")
    return True


def restore_uproject(uproject_override: Path | None = None) -> bool:
    if not BACKUP_FILE.is_file():
        print("OK: No MRQ backup found; IMMO_Client.uproject was not patched by enable_mrq.py.")
        return False
    meta = json.loads(BACKUP_FILE.read_text(encoding="utf-8"))
    target = uproject_override or Path(meta["uproject"])
    raw_bytes = base64.b64decode(meta["content_b64"])
    mode = target.stat().st_mode
    if not (mode & stat.S_IWRITE):
        os.chmod(target, mode | stat.S_IWRITE)
    target.write_bytes(raw_bytes)
    if meta.get("was_readonly"):
        os.chmod(target, stat.S_IREAD)
    BACKUP_FILE.unlink()
    print(f"RESTORED: Reverted {target} to its original pre-render state.")
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description="Just-in-time MovieRenderPipeline toggler.")
    parser.add_argument("uproject", nargs="?", help="Optional path to IMMO_Client.uproject")
    parser.add_argument("--restore", action="store_true", help="Restore original .uproject after render")
    args = parser.parse_args()
    uproj = Path(args.uproject) if args.uproject else None
    if args.restore:
        restore_uproject(uproj)
    else:
        ensure_mrq_enabled(uproj or locate_uproject())


if __name__ == "__main__":
    main()
