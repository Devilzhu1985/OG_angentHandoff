"""Run one of the in-editor modules (scripts/ue/*.py, or any file with a
`run(result_file=None, **params)` function) inside the Unreal editor that has
the project open, via Python remote execution. Prints the result as JSON.

    python ue_run.py probe_mesh '{"mesh": "/Game/.../SM_x"}'
    python ue_run.py D:/path/my_module.py '{"x": 1}' --uproject D:/.../X.uproject

Never starts a headless editor. Exit 0 = module reported ok, 1 = not ok,
2 = no editor answering / transport error.
From Git Bash, /Game/... *positional* args get rewritten to
C:/Program Files/Git/Game/...; this script undoes that, but set
MSYS_NO_PATHCONV=1 anyway.
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lib"))
import project_config as pc  # noqa: E402
import ue_bridge  # noqa: E402

DEFAULT_UPROJECT = os.environ.get("OG_UPROJECT", r"D:\OG2\MMO\UE5\IMMO_Client\IMMO_Client.uproject")


def unmsys(s):
    """Undo Git Bash's /Game/... -> C:/Program Files/Git/Game/... rewrite."""
    if isinstance(s, str) and "/Game/" in s and not s.startswith("/Game/") and ":" in s[:3]:
        return s[s.index("/Game/"):]
    return s


def module_path(name):
    if os.path.isfile(name):
        return os.path.abspath(name)
    p = os.path.join(HERE, "ue", name if name.endswith(".py") else name + ".py")
    if os.path.isfile(p):
        return p
    raise SystemExit("no such module: %s" % name)


def find_node(uproject=DEFAULT_UPROJECT):
    proj = pc.make_project(uproject)
    for w in (2.5, 8.0):
        node = ue_bridge.pick_editor(ue_bridge.find_editors(proj.engine_dir, wait=w),
                                     proj.uproject)
        if node:
            return proj, node
    return proj, None


def run(module, params, uproject=DEFAULT_UPROJECT, timeout=600.0):
    """Run `module` in the open editor. Returns the module's result dict.
    Raises SystemExit(2) when no editor has this project open."""
    params = {k: unmsys(v) for k, v in (params or {}).items()}
    proj, node = find_node(uproject)
    if not node:
        raise SystemExit("NO EDITOR ANSWERING for %s - open the project (with Python "
                         "remote execution on), or wait if it is busy" % uproject)
    return ue_bridge.run_import(node["node_id"], module_path(module), params,
                                proj.engine_dir, timeout=timeout)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("module")
    ap.add_argument("params", nargs="?", default="{}", help="JSON object")
    ap.add_argument("--uproject", default=DEFAULT_UPROJECT)
    ap.add_argument("--timeout", type=float, default=600.0)
    a = ap.parse_args()
    try:
        s = run(a.module, json.loads(a.params), unmsys(a.uproject), a.timeout)
    except ue_bridge.BridgeError as e:
        print("bridge error: %s" % e)
        return 2
    print(json.dumps(s, indent=1, default=str, ensure_ascii=False))
    return 0 if s.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
