#!/usr/bin/env python3
"""Auto-detect local machine environment (Perforce, UE5, Blender) and write
gitignored `.agents/state/machine.local.json`.

Never commits internal server URLs, workstation names, or local paths to Git.
"""

import glob
import json
import os
import platform
import re
import shutil
import subprocess
from pathlib import Path


def find_workspace_root() -> Path:
    # Prefer the parent of `.agents` when run via symlink/junction, or parent of `_agent_handoff`
    script_dir = Path(__file__).resolve().parent
    # script_dir = <repo>/.agents/scripts -> repo = script_dir.parent.parent
    repo_root = script_dir.parent.parent
    if repo_root.name.lower() == "_agent_handoff":
        return repo_root.parent
    return repo_root


def parse_source_control_ini(ini_path: Path) -> dict:
    info = {}
    if not ini_path.is_file():
        return info
    text = ini_path.read_text(encoding="utf-8", errors="ignore")
    for key, out_key in [
        ("Port", "port"),
        ("UserName", "user"),
        ("Workspace", "client"),
    ]:
        m = re.search(rf"^\s*{key}\s*=\s*(.+?)\s*$", text, re.MULTILINE)
        if m:
            info[out_key] = m.group(1).strip()
    return info


def detect_blender() -> list[dict]:
    candidates = []
    which = shutil.which("blender")
    if which:
        candidates.append(which)
    for pattern in [
        r"C:\Program Files\Blender Foundation\*\blender.exe",
        r"C:\Program Files (x86)\Steam\steamapps\common\Blender\blender.exe",
        r"D:\*\Blender*\blender.exe",
    ]:
        candidates.extend(glob.glob(pattern))

    seen = set()
    found = []
    for exe in candidates:
        norm = os.path.normcase(os.path.normpath(exe))
        if norm in seen or not os.path.isfile(exe):
            continue
        seen.add(norm)
        version = ""
        try:
            proc = subprocess.run(
                [exe, "--version"],
                capture_output=True,
                text=True,
                timeout=10,
            )
            for line in proc.stdout.splitlines():
                if line.strip().lower().startswith("blender "):
                    version = line.strip()
                    break
        except Exception:
            pass
        found.append({"path": os.path.normpath(exe), "version": version})

    # Sort newest version first (descending by path/version string)
    found.sort(key=lambda item: item["version"] or item["path"], reverse=True)
    return found


def main() -> None:
    ws_root = find_workspace_root()

    # Locate UE5 project under workspace root
    uproject = None
    p4_root = None
    sc_ini = None

    for candidate_rel in [
        Path("MMO/UE5/IMMO_Client/IMMO_Client.uproject"),
        Path("UE5/IMMO_Client/IMMO_Client.uproject"),
        Path("IMMO_Client/IMMO_Client.uproject"),
    ]:
        p = ws_root / candidate_rel
        if p.is_file():
            uproject = p
            break

    if uproject is not None:
        client_dir = uproject.parent
        sc_ini = client_dir / "Saved" / "Config" / "WindowsEditor" / "SourceControlSettings.ini"
        # Perforce root is typically <ws_root>/MMO when structured as <ws>/MMO/UE5/IMMO_Client
        if client_dir.parent.name.upper() == "UE5" and client_dir.parent.parent.name.upper() == "MMO":
            p4_root = client_dir.parent.parent
        else:
            p4_root = client_dir.parent

    p4_info = parse_source_control_ini(sc_ini) if sc_ini else {}
    if p4_root:
        p4_info["root"] = str(p4_root)

    blenders = detect_blender()

    data = {
        "hostname": platform.node(),
        "workspaceRoot": str(ws_root),
        "uproject": str(uproject) if uproject else "",
        "p4": p4_info,
        "blender": {
            "default": blenders[0]["path"] if blenders else "",
            "installed": blenders,
        },
    }

    state_file = Path(__file__).resolve().parent.parent / "state" / "machine.local.json"
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {state_file}")
    print(json.dumps(data, indent=2))


if __name__ == "__main__":
    main()
