"""Talk to a running Unreal Editor over Python remote execution.

Uses the engine's own remote_execution.py (loaded from the engine folder, not
vendored). The project enables it: DefaultEngine.ini bRemoteExecution=True,
multicast 239.0.0.1:6766 bound to 127.0.0.1 - local machine only.

Two fixes over the stock client:
  * Receiving: the stock _receive_message stops reading as soon as one recv()
    returns less than 8 KB, so any reply that arrives in two TCP segments is
    cut in half and rejected as invalid. Here it reads until the bytes parse
    as JSON.
  * Timeout: the stock command socket blocks forever. A busy or modal editor
    would hang the GUI's worker thread with no way out.

Results do not travel over the socket at all: the remote script writes a JSON
file and the GUI reads it. The socket only carries "done".
"""
import importlib.util
import json
import os
import sys
import tempfile
import threading
import time

_REL = os.path.join("Plugins", "Experimental", "PythonScriptPlugin", "Content",
                    "Python", "remote_execution.py")
# A copy of the engine's remote_execution.py shipped inside the exe, used only
# to *discover* running editors before the user has told us where their engine
# is. The protocol has not changed in years; the engine's own copy wins
# whenever one is known.
_FALLBACK = "remote_execution_fallback.py"

_mods = {}

# One remote-execution session at a time. Two at once bind the same multicast
# and command ports, and the loser silently sees no editors - which showed up
# as "no editor open" with the editor running, because two searches started
# together at app launch.
_SESSION = threading.Lock()


class BridgeError(RuntimeError):
    pass


def _remote_path(engine_dir):
    """engine_dir is the Engine folder (…\\UE5\\Engine). None -> bundled copy."""
    if engine_dir:
        p = os.path.join(engine_dir, _REL)
        if os.path.isfile(p):
            return p
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    p = os.path.join(base, _FALLBACK)
    if os.path.isfile(p):
        return p
    raise BridgeError("remote_execution.py not found%s"
                      % (" under %s" % engine_dir if engine_dir else
                         " - set the project location first"))


def load_remote_module(engine_dir=None):
    """Import remote_execution.py (the engine's, else the bundled copy) and
    patch its receive. Cached per file."""
    path = _remote_path(engine_dir)
    if path in _mods:
        return _mods[path]
    spec = importlib.util.spec_from_file_location("ue_remote_execution_%d" % len(_mods), path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)

    def _receive_message(self, expected_type):
        data = b""
        while True:
            part = self._command_channel_socket.recv(65536)
            if not part:
                break
            data += part
            try:
                json.loads(data.decode("utf-8"))
            except ValueError:
                continue
            break
        msg = m._RemoteExecutionMessage(None, None)
        if (data and msg.from_json_bytes(data) and msg.passes_receive_filter(self._node_id)
                and msg.type_ == expected_type):
            return msg
        raise BridgeError("the editor sent an unreadable reply (%d bytes)" % len(data))

    m._RemoteExecutionCommandConnection._receive_message = _receive_message
    _mods[path] = m
    return m


def find_editors(engine_dir=None, wait=3.0):
    """Every editor answering on this machine: list of dicts with node_id,
    project_name, project_root, engine_root, engine_version, user, machine."""
    m = load_remote_module(engine_dir)
    with _SESSION:
        r = m.RemoteExecution()
        r.start()
        try:
            t0 = time.time()
            while time.time() - t0 < wait:
                if r.remote_nodes:
                    time.sleep(0.3)          # let a second editor answer too
                    break
                time.sleep(0.2)
            return list(r.remote_nodes)
        finally:
            r.stop()


def _norm(p):
    return os.path.normcase(os.path.normpath((p or "").rstrip("/\\")))


def pick_editor(nodes, uproject=None, project_name=None):
    """The editor that has *this* project open.

    Matched on the project folder, not the name: everyone's project is called
    IMMO_Client, and one person can have two branches (D:\\OG2, D:\\OG_5.8) open
    at once. Falls back to the name only when no path is given.
    """
    if uproject:
        want = _norm(os.path.dirname(uproject))
        for n in nodes:
            if _norm(n.get("project_root")) == want:
                return n
        return None
    for n in nodes:
        if project_name and (n.get("project_name") or "").lower() == project_name.lower():
            return n
    return None


def _import_script(module_path, params, result_file):
    """The text the editor runs. Loads ue_import_converted as a module (its
    name stops it auto-running), calls run(), writes the result file."""
    args = dict(params, result_file=result_file, quiet=True)
    return (
        "import importlib.util as _u\n"
        "_s = _u.spec_from_file_location('ue_import_converted', %r)\n"
        "_m = _u.module_from_spec(_s)\n"
        "_s.loader.exec_module(_m)\n"
        "_m.run(**%r)\n"
        "print('CONV_DONE')\n" % (module_path, args)
    )


def run_import(node_id, module_path, params, engine_dir=None,
               timeout=900.0):
    """Run ue_import_converted.run(**params) inside the editor `node_id`.

    Blocks until the editor is done (call from a worker thread). Returns the
    summary dict run() wrote. Raises BridgeError on any transport failure.
    """
    if not os.path.isfile(module_path):
        raise BridgeError("import module missing: %s" % module_path)
    m = load_remote_module(engine_dir)
    fd, result_file = tempfile.mkstemp(prefix="texconv_ue_", suffix=".json")
    os.close(fd)
    os.remove(result_file)          # the editor creates it; absence = not run
    reply = None
    with _SESSION:
        r = m.RemoteExecution()
        r.start()
        try:
            t0 = time.time()
            while time.time() - t0 < 20 and not any(
                    n["node_id"] == node_id for n in r.remote_nodes):
                time.sleep(0.2)
            if not any(n["node_id"] == node_id for n in r.remote_nodes):
                raise BridgeError("the editor stopped answering - is it still open?")
            try:
                r.open_command_connection(node_id)
            except Exception as e:
                raise BridgeError("could not open a command connection: %s" % e)
            sock = r._command_connection._command_channel_socket
            sock.settimeout(timeout)
            try:
                reply = r.run_command(_import_script(module_path, params, result_file),
                                      unattended=True, exec_mode=m.MODE_EXEC_FILE)
            except Exception as e:
                raise BridgeError("editor did not finish within %ds or the connection "
                                  "dropped: %s" % (timeout, e))
        finally:
            try:
                r.stop()
            except Exception:
                pass

    summary = None
    if os.path.isfile(result_file):
        try:
            with open(result_file, encoding="utf-8") as f:
                summary = json.load(f)
        finally:
            try:
                os.remove(result_file)
            except OSError:
                pass
    if summary is None:
        detail = reply.get("result") if isinstance(reply, dict) else reply
        raise BridgeError("the editor ran the command but wrote no result.\n%s"
                          % (detail or "(no detail)"))
    summary["remote_success"] = bool(reply.get("success")) if isinstance(reply, dict) else None
    return summary


def run_import_headless(engine_dir, uproject, module_path, params, timeout=1800.0,
                        on_line=None):
    """Same import, in a headless UnrealEditor-Cmd, for when no editor is open.

    Takes minutes (the editor boots). Must not be used while an editor has the
    project open: it cannot save over assets that editor holds.
    """
    import subprocess
    exe = os.path.join(engine_dir, "Binaries", "Win64", "UnrealEditor-Cmd.exe")
    if not os.path.isfile(exe):
        raise BridgeError("UnrealEditor-Cmd.exe not found: %s" % exe)
    if not os.path.isfile(uproject):
        raise BridgeError("project not found: %s" % uproject)
    fd, result_file = tempfile.mkstemp(prefix="texconv_ue_", suffix=".json")
    os.close(fd)
    os.remove(result_file)
    fd, script = tempfile.mkstemp(prefix="texconv_ue_", suffix=".py")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(_import_script(module_path, dict(params, sync_browser=False), result_file))
    cmd = [exe, uproject, "-run=pythonscript", "-script=%s" % script,
           "-unattended", "-nosplash", "-stdout", "-FullStdOutLogOutput"]
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, errors="replace", creationflags=flags)
        t0 = time.time()
        for line in p.stdout:
            if on_line and "CONV " in line:
                on_line(line.split("CONV ", 1)[1].rstrip())
            if time.time() - t0 > timeout:
                p.kill()
                raise BridgeError("headless editor exceeded %ds" % timeout)
        p.wait()
    finally:
        try:
            os.remove(script)
        except OSError:
            pass
    if not os.path.isfile(result_file):
        raise BridgeError("headless editor exited (code %s) without a result" % p.returncode)
    with open(result_file, encoding="utf-8") as f:
        summary = json.load(f)
    os.remove(result_file)
    summary["exit_code"] = p.returncode
    return summary


if __name__ == "__main__":
    # Discovery only - safe to run any time.
    for n in find_editors():
        print(n)
