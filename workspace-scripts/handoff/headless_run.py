"""Run an in-editor module in a short-lived headless UnrealEditor-Cmd process.

Usage (Git Bash, set MSYS_NO_PATHCONV=1):
  python headless_run.py <module.py> '<json params>' [-- extra editor args ...]
Writes the module's JSON result next to the module as <module>.result.json and
the full editor log to <module>.log. Never starts a render.
"""
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, r"C:/Users/hongczhu/.workbuddy/skills/og-texture-pipeline/scripts/lib")
import ue_bridge  # noqa: E402

ENGINE = r"D:\OG2\MMO\UE5\Engine"
UPROJECT = r"D:\OG2\MMO\UE5\IMMO_Client\IMMO_Client.uproject"
EXE = os.path.join(ENGINE, "Binaries", "Win64", "UnrealEditor-Cmd.exe")


def main():
    module = os.path.abspath(sys.argv[1])
    params = json.loads(sys.argv[2]) if len(sys.argv) > 2 else {}
    extra = sys.argv[3:]
    if extra and extra[0] == "--":
        extra = extra[1:]
    fd, result_file = tempfile.mkstemp(prefix="mrg120_", suffix=".json")
    os.close(fd)
    os.remove(result_file)
    fd, script = tempfile.mkstemp(prefix="mrg120_", suffix=".py")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(ue_bridge._import_script(module, params, result_file))
    log_path = module + ".log"
    cmd = [EXE, UPROJECT, "-run=pythonscript", "-script=%s" % script,
           "-unattended", "-nosplash", "-stdout", "-FullStdOutLogOutput",
           "-SCCProvider=None"] + extra
    print("CMD: " + " ".join(cmd))
    rc = None
    with open(log_path, "w", encoding="utf-8", errors="replace") as log:
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, errors="replace",
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        for line in p.stdout:
            log.write(line)
            if any(k in line for k in ("LogPython", "CONV_DONE", "Error:", "Fatal", "Assert",
                                       "LogMovieRender", "Warning: Failed", "LogInit: Display: Engine")):
                print(line.rstrip()[:400], flush=True)
        p.wait()
        rc = p.returncode
    try:
        os.remove(script)
    except OSError:
        pass
    print("EDITOR_EXIT=%s" % rc)
    if not os.path.isfile(result_file):
        print("NO RESULT FILE - see %s" % log_path)
        return 1
    data = json.load(open(result_file, encoding="utf-8"))
    os.remove(result_file)
    with open(module + ".result.json", "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False, default=str)
    print(json.dumps(data, indent=1, ensure_ascii=False, default=str)[:12000])
    return 0 if data.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
