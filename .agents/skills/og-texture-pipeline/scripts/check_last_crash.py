"""List UE editor crashes newer than the last one recorded in references/ue-crash-log.md.
usage: python check_last_crash.py [--project D:/OG2/MMO/UE5/IMMO_Client] [--all] [--n 5]
Prints per crash folder: time, ErrorMessage, last LogPython lines, asset editors opened, last
loading/serializing package, and python frames in the callstack. Read-only."""
import argparse
import datetime
import glob
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
LOG = os.path.join(HERE, "..", "references", "ue-crash-log.md")


def last_logged():
    if not os.path.exists(LOG):
        return None
    ts = re.findall(r"(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2})", open(LOG, encoding="utf-8").read())
    return max((datetime.datetime.strptime(d + " " + t, "%Y-%m-%d %H:%M") for d, t in ts), default=None)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", default="D:/OG2/MMO/UE5/IMMO_Client")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--n", type=int, default=5)
    a = ap.parse_args()
    root = os.path.join(a.project, "Saved", "Crashes")
    dirs = sorted(glob.glob(os.path.join(root, "UECC-*")), key=os.path.getmtime, reverse=True)
    since = None if a.all else last_logged()
    shown = 0
    for d in dirs:
        t = datetime.datetime.fromtimestamp(os.path.getmtime(d))
        if since and t <= since + datetime.timedelta(minutes=3):
            continue
        ctx = os.path.join(d, "CrashContext.runtime-xml")
        msg = ""
        if os.path.exists(ctx):
            m = re.search(r"<ErrorMessage>(.*?)</ErrorMessage>", open(ctx, encoding="utf-8", errors="ignore").read(), re.S)
            msg = (m.group(1).strip() if m else "")[:400]
        if "NavRelevantElements" in msg:
            continue                                   # known engine noise (ensure)
        logs = glob.glob(os.path.join(d, "*.log"))
        txt = open(logs[0], encoding="utf-8", errors="ignore").read() if logs else ""
        print("=" * 100)
        print(t.strftime("%Y-%m-%d %H:%M"), os.path.basename(d))
        print("ERROR:", msg)
        for pat, lab, n in ((r".*LogPython.*", "python", 4), (r".*Opening Asset editor.*", "asset editor", 3),
                            (r".*RenderProxy=.*", "render proxy", 1), (r".*LastPackage(Loading|Serializing).*", "package", 2),
                            (r".*Callstack\].*(Python|Exporter|Factory|MaterialEditing|GeometryScript).*", "frames", 6)):
            lines = [m.group(0) for m in re.finditer(pat, txt)]
            for line in lines[-n:]:
                print("  [%s] %s" % (lab, line.strip()[:220]))
        shown += 1
        if shown >= a.n:
            break
    if not shown:
        print("no new crashes since last logged entry (%s)" % since)


if __name__ == "__main__":
    main()
