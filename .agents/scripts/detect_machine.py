#!/usr/bin/env python3
"""Auto-detect local machine environment (Perforce, UE5, Blender, Python, ffmpeg)
and write gitignored `.agents/state/machine.local.json`.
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
    script_dir = Path(__file__).resolve().parent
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

    found.sort(key=lambda item: item["version"] or item["path"], reverse=True)
    return found


def detect_toolbuild_python() -> str:
    home = Path.home()
    candidates = [
        home / ".workbuddy" / "binaries" / "python" / "envs" / "toolbuild" / "Scripts" / "python.exe",
    ]
    for c in candidates:
        try:
            if c.is_file():
                return str(c)
        except OSError:
            continue
    return shutil.which("python") or ""


def detect_ffmpeg() -> str:
    which = shutil.which("ffmpeg")
    if which:
        return which
    home = Path.home()
    patterns = [
        str(home / ".workbuddy" / "binaries" / "ffmpeg" / "*" / "bin" / "ffmpeg.exe"),
        r"C:\Program Files\ShareX\ffmpeg.exe",
    ]
    for pat in patterns:
        try:
            matches = glob.glob(pat)
            if matches:
                return os.path.normpath(matches[0])
        except OSError:
            continue
    return ""


def main() -> None:
    ws_root = find_workspace_root()

    uproject = None
    p4_root = None
    sc_ini = None
    ue_cmd = None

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
        ue_root = client_dir.parent
        sc_ini = client_dir / "Saved" / "Config" / "WindowsEditor" / "SourceControlSettings.ini"
        cmd_exe = ue_root / "Engine" / "Binaries" / "Win64" / "UnrealEditor-Cmd.exe"
        if cmd_exe.is_file():
            ue_cmd = cmd_exe
        if ue_root.name.upper() == "UE5" and ue_root.parent.name.upper() == "MMO":
            p4_root = ue_root.parent
        else:
            p4_root = ue_root

    p4_info = parse_source_control_ini(sc_ini) if sc_ini else {}
    if p4_root:
        p4_info["root"] = str(p4_root)

    blenders = detect_blender()

    data = {
        "hostname": platform.node(),
        "workspaceRoot": str(ws_root),
        "uproject": str(uproject) if uproject else "",
        "unrealEditorCmd": str(ue_cmd) if ue_cmd else "",
        "p4": p4_info,
        "python": {
            "toolbuild": detect_toolbuild_python(),
            "system": shutil.which("python") or "",
        },
        "ffmpeg": detect_ffmpeg(),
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
