"""Watch a local MRQ render: output frame count, editor process, new crash folders, MRQ log lines, memory.
Exits when: a new crash folder appears, the editor process is gone, the log reports the render finished/failed,
or the expected frame count is reached. Prints a status line every `interval` seconds (only when something changed
or every 5th tick)."""
import glob
import os
import re
import subprocess
import sys
import time

OUT = sys.argv[1] if len(sys.argv) > 1 else "E:/Workfiles/OG2/Renders/Garage_raw_root/v01"
EXPECT = int(sys.argv[2]) if len(sys.argv) > 2 else 1875
INTERVAL = int(sys.argv[3]) if len(sys.argv) > 3 else 30
MAX_MIN = int(sys.argv[4]) if len(sys.argv) > 4 else 600
PROJ = "D:/OG2/MMO/UE5/IMMO_Client/Saved"
LOG = max(glob.glob(PROJ + "/Logs/IMMO_Client*.log"), key=os.path.getmtime)
CR = PROJ + "/Crashes"
PAT = re.compile(r"LogMovieRenderPipeline|LogMovieGraph|MoviePipeline|Fatal error|Assertion failed|Ensure condition failed|"
                 r"Out of video memory|D3D12|GPU crash|DXGI_ERROR|LowLevelFatal|Unhandled Exception|"
                 r"Render finished|Finished rendering|shutting down", re.I)


def editor_mem():
    try:
        o = subprocess.run(["tasklist", "/FI", "IMAGENAME eq UnrealEditor.exe", "/FO", "CSV", "/NH"],
                           capture_output=True, text=True, timeout=20).stdout
        rows = [r for r in o.splitlines() if "UnrealEditor" in r]
        if not rows:
            return None
        return rows[0].split('","')[-1].strip('"')
    except Exception:
        return "?"


def frames():
    return len(glob.glob(os.path.join(OUT, "**", "*.png"), recursive=True))


crashes0 = set(os.listdir(CR)) if os.path.isdir(CR) else set()
pos = os.path.getsize(LOG) if os.path.exists(LOG) else 0
t0 = time.time()
last_f, tick, last_change = -1, 0, time.time()
print("watching %s (expect %d frames), log from byte %d" % (OUT, EXPECT, pos), flush=True)
while True:
    tick += 1
    mem = editor_mem()
    f = frames()
    new_cr = sorted(set(os.listdir(CR)) - crashes0) if os.path.isdir(CR) else []
    lines = []
    try:
        sz = os.path.getsize(LOG)
        if sz < pos:
            pos = 0
        with open(LOG, "r", encoding="utf-8", errors="replace") as fh:
            fh.seek(pos)
            chunk = fh.read()
            pos = fh.tell()
        lines = [l.rstrip() for l in chunk.splitlines() if PAT.search(l)]
    except Exception as e:
        lines = ["log read error %s" % e]
    el = (time.time() - t0) / 60.0
    if f != last_f:
        last_change = time.time()
    rate = f / max(el, 0.01)
    if f != last_f or lines or tick % 5 == 0 or new_cr or mem is None:
        eta = (EXPECT - f) / rate if rate > 0 and f > 0 else float("nan")
        print("[%5.1f min] frames %d/%d  %.1f f/min  ETA %.0f min  editor mem %s  stalled %.0fs"
              % (el, f, EXPECT, rate, eta, mem, time.time() - last_change), flush=True)
        for l in lines[-12:]:
            print("   LOG " + l[:300], flush=True)
    last_f = f
    if new_cr:
        print("CRASH folder(s): %s" % new_cr, flush=True)
        sys.exit(2)
    if mem is None:
        print("EDITOR PROCESS GONE", flush=True)
        time.sleep(20)
        new_cr = sorted(set(os.listdir(CR)) - crashes0) if os.path.isdir(CR) else []
        print("crash folders now: %s" % new_cr, flush=True)
        sys.exit(3)
    if f >= EXPECT:
        print("ALL FRAMES WRITTEN", flush=True)
        sys.exit(0)
    if any(re.search(r"Render finished|Finished rendering|Movie Pipeline completed|has finished", l, re.I) for l in lines) and f > 0:
        print("LOG REPORTS FINISHED", flush=True)
        sys.exit(0)
    if el > MAX_MIN:
        print("max watch time reached", flush=True)
        sys.exit(4)
    time.sleep(INTERVAL)
