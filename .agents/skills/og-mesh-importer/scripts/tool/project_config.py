"""Where is the Unreal project on THIS machine - per user, no hardcoded drives.

Every artist has the project somewhere different (D:\\OG2, E:\\Work\\OG2, ...).
This module finds it, resolves its engine, and answers the questions the tools
need: where Content is, which categories exist under a /Game folder, and which
Perforce workspace the project uses.

Detection sources, best first:
  1. a running editor (Python remote execution reports project and engine root)
  2. UnrealGameSync's own list  (%LOCALAPPDATA%\\UnrealGameSync\\UnrealGameSyncV2.ini
     OpenProjects / LastProject / RecentProjects)
  3. engine builds registered in HKCU\\Software\\Epic Games\\Unreal Engine\\Builds,
     with any *.uproject one level below each
Nothing here writes anything except, in p4_revert_keep(), a Perforce revert of
files the caller names.
"""
import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from typing import Dict, List, Optional

UGS_INI = os.path.join(os.environ.get("LOCALAPPDATA", ""), "UnrealGameSync",
                       "UnrealGameSyncV2.ini")
EDITOR_CMD = os.path.join("Binaries", "Win64", "UnrealEditor-Cmd.exe")
REMOTE_EXEC_REL = os.path.join("Plugins", "Experimental", "PythonScriptPlugin",
                               "Content", "Python", "remote_execution.py")
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


# --------------------------------------------------------------------------- #
#  Engine
# --------------------------------------------------------------------------- #
def is_engine_root(path: str) -> bool:
    """<root>/Engine/Binaries/Win64/UnrealEditor-Cmd.exe exists."""
    return bool(path) and os.path.isfile(os.path.join(path, "Engine", EDITOR_CMD))


def registered_builds() -> Dict[str, str]:
    """{association: engine root} from the registry. Empty off Windows."""
    out = {}
    try:
        import winreg
    except ImportError:
        return out
    for hive, key, sub in (
            (winreg.HKEY_CURRENT_USER, r"Software\Epic Games\Unreal Engine\Builds", False),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\EpicGames\Unreal Engine", True)):
        try:
            k = winreg.OpenKey(hive, key)
        except OSError:
            continue
        if not sub:
            i = 0
            while True:
                try:
                    name, val, _ = winreg.EnumValue(k, i)
                except OSError:
                    break
                out[name] = os.path.normpath(str(val))
                i += 1
        else:                         # launcher installs: <ver>\InstalledDirectory
            j = 0
            while True:
                try:
                    ver = winreg.EnumKey(k, j)
                except OSError:
                    break
                try:
                    kk = winreg.OpenKey(k, ver)
                    out[ver] = os.path.normpath(winreg.QueryValueEx(kk, "InstalledDirectory")[0])
                except OSError:
                    pass
                j += 1
    return out


def resolve_engine(uproject: str) -> Optional[str]:
    """Engine root for a .uproject (the folder holding Engine/), or None.

    EngineAssociation "" means a source build next to the project - walk up
    the parents. A GUID or version string is looked up in the registry.
    """
    if not uproject or not os.path.isfile(uproject):
        return None
    try:
        with open(uproject, encoding="utf-8-sig") as f:
            assoc = (json.load(f).get("EngineAssociation") or "").strip()
    except Exception:
        assoc = ""
    if assoc:
        root = registered_builds().get(assoc)
        if root and is_engine_root(root):
            return root
        if os.path.isabs(assoc) and is_engine_root(assoc):
            return os.path.normpath(assoc)
    d = os.path.dirname(os.path.abspath(uproject))
    for _ in range(6):
        if is_engine_root(d):
            return d
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent
    return None


# --------------------------------------------------------------------------- #
#  Project
# --------------------------------------------------------------------------- #
@dataclass
class Project:
    uproject: str
    engine_root: Optional[str] = None      # folder that contains Engine/
    source: str = ""                       # how it was found
    problems: List[str] = field(default_factory=list)

    @property
    def name(self) -> str:
        return os.path.splitext(os.path.basename(self.uproject))[0]

    @property
    def project_dir(self) -> str:
        return os.path.dirname(self.uproject)

    @property
    def content_dir(self) -> str:
        return os.path.join(self.project_dir, "Content")

    @property
    def engine_dir(self) -> Optional[str]:
        return os.path.join(self.engine_root, "Engine") if self.engine_root else None

    @property
    def editor_cmd(self) -> Optional[str]:
        return os.path.join(self.engine_dir, EDITOR_CMD) if self.engine_dir else None

    @property
    def remote_execution_py(self) -> Optional[str]:
        p = os.path.join(self.engine_dir, REMOTE_EXEC_REL) if self.engine_dir else None
        return p if p and os.path.isfile(p) else None

    @property
    def ok(self) -> bool:
        return not self.problems

    def to_json(self):
        return {"uproject": self.uproject, "engine_root": self.engine_root}


def make_project(uproject: str, engine_root: Optional[str] = None,
                 source: str = "") -> Project:
    """Build and check a Project. A wrong engine_root override is ignored in
    favour of the resolved one - it is the commonest stale preference."""
    uproject = os.path.normpath(os.path.abspath(uproject)) if uproject else ""
    p = Project(uproject=uproject, source=source)
    if not uproject or not uproject.lower().endswith(".uproject"):
        p.problems.append("not a .uproject file")
        return p
    if not os.path.isfile(uproject):
        p.problems.append("file not found: %s" % uproject)
        return p
    if engine_root and is_engine_root(engine_root):
        p.engine_root = os.path.normpath(engine_root)
    else:
        p.engine_root = resolve_engine(uproject)
    if not os.path.isdir(p.content_dir):
        p.problems.append("no Content folder next to the .uproject")
    if not p.engine_root:
        p.problems.append("engine not found - pick the folder that contains Engine\\")
    return p


def _ugs_projects():
    """(label, path) from UnrealGameSync's settings, open projects first."""
    out = []
    try:
        with open(UGS_INI, encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        return out
    for key, label in (("OpenProjects", "open in UGS"), ("LastProject", "last UGS project"),
                       ("+RecentProjects", "recent in UGS")):
        for m in re.finditer(r"^%s=.*?LocalPath=\"([^\"]+\.uproject)\"" % re.escape(key),
                             text, re.M | re.I):
            out.append((label, m.group(1).replace("\\\\", "\\")))
    return out


def detect_projects(running: Optional[List[dict]] = None) -> List[Project]:
    """Every project found on this machine, best first, existing files only.

    `running`: editor nodes from ue_bridge.find_editors(), if the caller has
    them (that call needs an engine, so it is passed in rather than made here).
    """
    found, seen = [], set()

    def add(path, source, engine_root=None):
        if not path:
            return
        path = os.path.normpath(path)
        key = os.path.normcase(path)
        if key in seen or not os.path.isfile(path):
            return
        seen.add(key)
        found.append(make_project(path, engine_root, source))

    for n in running or []:
        root = (n.get("project_root") or "").rstrip("/\\")
        name = n.get("project_name") or ""
        if root and name:
            eng = (n.get("engine_root") or "").rstrip("/\\")
            add(os.path.join(root, name + ".uproject"), "running editor",
                os.path.dirname(eng) if eng.lower().endswith("engine") else None)
    for label, path in _ugs_projects():
        add(path, label)
    for assoc, root in registered_builds().items():
        try:
            for d in os.listdir(root):
                sub = os.path.join(root, d)
                if os.path.isdir(sub):
                    for f in os.listdir(sub):
                        if f.lower().endswith(".uproject"):
                            add(os.path.join(sub, f), "engine build %s" % root)
        except OSError:
            continue
    return found


# --------------------------------------------------------------------------- #
#  /Game paths and categories
# --------------------------------------------------------------------------- #
def game_to_disk(project: Project, game_path: str) -> Optional[str]:
    """/Game/A/B -> <Content>/A/B. None for non-/Game paths."""
    g = game_path.strip().rstrip("/")
    if g != "/Game" and not g.startswith("/Game/"):
        return None
    rel = g[len("/Game"):].strip("/")
    return os.path.join(project.content_dir, *rel.split("/")) if rel else project.content_dir


def editor_probably_open(project: Project, recent_s: float = 600.0) -> bool:
    """Is an Unreal Editor running on THIS project, even if it isn't answering?

    Remote execution only answers while the editor's game thread is free; a busy
    editor (a burst of Perforce calls, a shader compile) misses pings for many
    seconds. Falling back to a headless import then would write over assets the
    open editor holds. Heuristic: an UnrealEditor.exe process exists and this
    project's log was written to recently.
    """
    try:
        r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq UnrealEditor.exe", "/FO", "CSV",
                            "/NH"], capture_output=True, text=True, timeout=15,
                           errors="replace", creationflags=_CREATE_NO_WINDOW)
        running = "unrealeditor.exe" in (r.stdout or "").lower()
    except Exception:
        running = False
    if not running:
        return False
    log = os.path.join(project.project_dir, "Saved", "Logs", project.name + ".log")
    try:
        import time as _t
        return (_t.time() - os.path.getmtime(log)) < recent_s
    except OSError:
        return False            # never opened here - the running editor is another project


def disk_to_game(project: Project, folder: str) -> Optional[str]:
    """<Content>/A/B -> /Game/A/B. None if the folder is not inside Content."""
    if not project or not folder:
        return None
    c = os.path.normcase(os.path.abspath(project.content_dir))
    f = os.path.normcase(os.path.abspath(folder))
    if f == c:
        return "/Game"
    if not f.startswith(c + os.sep):
        return None
    rel = os.path.relpath(os.path.abspath(folder), project.content_dir)
    return "/Game/" + rel.replace(os.sep, "/")


def valid_game_path(path: str) -> bool:
    """/Game/... with folder-safe segments only."""
    p = (path or "").strip().rstrip("/")
    if not p.startswith("/Game/"):
        return False
    return all(_NAME_RX.match(seg) for seg in p[len("/Game/"):].split("/"))


def list_categories(project: Project, game_root: str) -> List[str]:
    """Sub-folders that exist under a /Game folder - the category choices.

    Read straight from disk, so it works with the editor closed. Folders that
    hold no assets anywhere below them are skipped: UE does not show those, and
    a category the editor can't see would only confuse.
    """
    d = game_to_disk(project, game_root) if project else None
    if not d or not os.path.isdir(d):
        return []
    out = []
    for e in sorted(os.listdir(d), key=str.lower):
        p = os.path.join(d, e)
        if not os.path.isdir(p) or e.startswith((".", "__")):
            continue
        if _has_assets(p):
            out.append(e)
    return out


def _has_assets(folder, limit=4000):
    n = 0
    for _root, _dirs, files in os.walk(folder):
        for f in files:
            if f.endswith((".uasset", ".umap")):
                return True
        n += 1
        if n > limit:
            return True
    return False


_NAME_RX = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_\-]*$")


def valid_folder_name(name: str) -> bool:
    return bool(_NAME_RX.match(name or "")) and len(name) <= 64


# --------------------------------------------------------------------------- #
#  Perforce (read settings, find p4.exe, undo our own adds)
# --------------------------------------------------------------------------- #
def p4_settings(project: Project) -> Dict[str, str]:
    """Port / user / workspace the editor uses for this project."""
    out = {}
    ini = os.path.join(project.project_dir, "Saved", "Config", "WindowsEditor",
                       "SourceControlSettings.ini")
    try:
        with open(ini, encoding="utf-8", errors="replace") as f:
            for line in f:
                m = re.match(r"\s*(Port|UserName|Workspace|Provider)\s*=\s*(.+?)\s*$", line)
                if m:
                    out[m.group(1)] = m.group(2)
    except OSError:
        pass
    return out


def find_p4() -> Optional[str]:
    p = shutil.which("p4")
    if p:
        return p
    for base in (os.environ.get("ProgramFiles", r"C:\Program Files"),
                 os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")):
        c = os.path.join(base, "Perforce", "p4.exe")
        if os.path.isfile(c):
            return c
    return None


def _p4(project, args, timeout=60):
    exe = find_p4()
    if not exe:
        raise RuntimeError("p4.exe not found (install P4V / the Perforce CLI)")
    s = p4_settings(project)
    base = [exe]
    for flag, key in (("-p", "Port"), ("-u", "UserName"), ("-c", "Workspace")):
        if s.get(key):
            base += [flag, s[key]]
    r = subprocess.run(base + args, capture_output=True, text=True, timeout=timeout,
                       errors="replace", creationflags=_CREATE_NO_WINDOW)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def p4_opened_for_add(project: Project, files: List[str]) -> List[str]:
    """Which of `files` (local paths) are currently opened for add."""
    if not files:
        return []
    rc, out = _p4(project, ["fstat", "-T", "clientFile,action"] + files)
    added, cur = [], None
    for line in out.splitlines():
        m = re.match(r"\.\.\. clientFile (.+)", line)
        if m:
            cur = os.path.normcase(os.path.normpath(m.group(1).strip()))
        elif cur and re.match(r"\.\.\. action add\b", line):
            added.append(cur)
    want = {os.path.normcase(os.path.normpath(f)): f for f in files}
    return [want[a] for a in added if a in want]


def p4_revert_keep(project: Project, files: List[str]) -> List[str]:
    """Undo `p4 add` on exactly these files and KEEP them on disk (revert -k).

    Only ever called with files this tool just created and that Perforce reports
    as opened for add - never a checked-out or existing depot file. Returns the
    files that are still opened for add afterwards (should be empty).
    """
    targets = p4_opened_for_add(project, files)
    if targets:
        _p4(project, ["revert", "-k"] + targets)
    return p4_opened_for_add(project, targets)
