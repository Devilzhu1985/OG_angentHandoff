"""Convert handoff §13 (Markdown) into library component blocks and append
them to the hosted doc in small batches, to stay under the 524 volume limit.
"""
import html
import json
import os
import re
import subprocess
import sys

WORK = r"C:/Users/hongczhu/WorkBuddy/2026-11-27-15-49-28/handoff"
MD = os.path.join(WORK, "OG2_IMMO_完整交接_2026-11-30.md")
LIB = r"C:/Users/hongczhu/AppData/Local/Programs/WorkBuddy/resources/app.asar.unpacked/resources/plugins/workbuddy-builtin/skills/library"
SUBMIT = os.path.join(LIB, "doc", "submit_doc_edit.py")
PAGE = "crgRVgGDEd6M8j6Q81pzC3"


def esc(s):
    s = html.escape(s, quote=False).replace("\\_", "_").replace("\\`", "`")
    # Curly braces are parsed as JSX-style content expressions inside components.
    return s.replace("{", "&#123;").replace("}", "&#125;")


def inline(s):
    s = esc(s)
    s = re.sub(r"\*\*(.+?)\*\*", lambda m: "<Mark bold>%s</Mark>" % m.group(1), s)
    return s


def convert(md):
    lines = md.split("\n")
    blocks = []
    i = 0
    while i < len(lines):
        line = lines[i].rstrip()
        if not line.strip():
            i += 1
            continue
        if line.strip() == "---":
            i += 1
            continue
        if line.startswith("```"):
            lang = line.strip()[3:].strip() or "text"
            i += 1
            body = []
            while i < len(lines) and not lines[i].startswith("```"):
                body.append(lines[i].rstrip())
                i += 1
            i += 1
            blocks.append("<Code language=\"%s\">\n%s\n</Code>" % (lang, "\n".join(esc(x) for x in body)))
            continue
        m = re.match(r"^(#{2,4})\s+(.*)$", line)
        if m:
            lvl = min(len(m.group(1)), 3)
            blocks.append("<Heading level=\"%d\">\n  %s\n</Heading>" % (lvl, inline(m.group(2))))
            i += 1
            continue
        if line.lstrip().startswith("|") and line.rstrip().endswith("|"):
            # table row -> one bullet, keep the pipes that are inside inline code
            txt = line.strip().strip("|").strip()
            txt = re.sub(r"\s+\|\s+", " · ", txt)
            blocks.append("<BulletedList>%s</BulletedList>" % inline(txt))
            i += 1
            continue
        if re.match(r"^\d+\.\s+", line):
            txt = re.sub(r"^\d+\.\s+", "", line)
            blocks.append("<NumberedList>%s</NumberedList>" % inline(txt))
            i += 1
            continue
        if line.startswith("- "):
            blocks.append("<BulletedList>%s</BulletedList>" % inline(line[2:]))
            i += 1
            continue
        if line.startswith("> "):
            blocks.append("<Paragraph>%s</Paragraph>" % inline(line[2:]))
            i += 1
            continue
        # plain paragraph (join following non-structural lines)
        para = [line]
        i += 1
        while i < len(lines) and lines[i].strip() and not re.match(
                r"^(#{2,4}\s|\||\d+\.\s|- |> |```|---$)", lines[i].strip()):
            para.append(lines[i].strip())
            i += 1
        blocks.append("<Paragraph>%s</Paragraph>" % inline(" ".join(para)))
    return blocks


def split_batches(blocks, n=5):
    # split on Heading level 2/3 boundaries, roughly equal size
    groups, cur = [], []
    size = 0
    for b in blocks:
        cur.append(b)
        size += len(b)
        if size > 6000 and any(x.startswith("<Heading") for x in cur[1:]):
            groups.append(cur)
            cur, size = [], 0
    if cur:
        groups.append(cur)
    return groups


def main():
    md = open(MD, encoding="utf-8").read()
    start = md.index("## 13. OG 技能库")
    section = md[start:]
    blocks = convert(section)
    print("blocks:", len(blocks), "chars:", sum(len(b) for b in blocks))
    groups = split_batches(blocks)
    print("batches:", [sum(len(b) for b in g) for g in groups])
    for k, g in enumerate(groups):
        content = "\n\n".join(g)
        actions = [{"type": "insert_after", "id": "", "content": content}]
        f = os.path.join(WORK, "append_skills_batch%d.json" % k)
        json.dump(actions, open(f, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        dry = subprocess.run([sys.executable, SUBMIT, "--page-id", PAGE,
                              "--actions-file", f, "--dry-run"],
                             capture_output=True, text=True, encoding="utf-8", errors="replace")
        print("\nBATCH", k, "dry:", (dry.stdout or "").strip()[:200])
        if "KS_DOC_EDIT_DRYRUN" not in (dry.stdout or ""):
            print("STOP at batch", k, "(dry-run failed)")
            return 1
        cmd = [sys.executable, SUBMIT, "--page-id", PAGE, "--actions-file", f]
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        print("BATCH", k, "rc", r.returncode)
        print((r.stdout or "")[:600])
        if r.stderr:
            print("STDERR", r.stderr[:400])
        if r.returncode != 0 or "KS_DOC_EDIT_SUBMIT" not in (r.stdout or ""):
            print("STOP at batch", k)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
