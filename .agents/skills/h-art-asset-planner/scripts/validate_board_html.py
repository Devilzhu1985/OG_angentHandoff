"""Validate embedded JSON and inlined JS in board/index.html."""
import json
import re
import subprocess
import sys
from pathlib import Path

base = Path(__file__).resolve().parent.parent / "board"
html = (base / "index.html").read_text(encoding="utf-8")

m = re.search(
    r'<script id="embedded-default-json" type="application/json">\s*([\s\S]*?)\s*</script>',
    html,
)
if not m:
    print("FAIL: no embedded JSON block")
    sys.exit(1)
try:
    json.loads(m.group(1).strip())
    print("OK: embedded JSON parses")
except json.JSONDecodeError as e:
    print("FAIL: embedded JSON:", e)
    sys.exit(1)

m2 = re.search(r"</script>\s*<script>\s*([\s\S]*)</script>\s*</body>", html)
if not m2:
    print("FAIL: no app script block")
    sys.exit(1)
ext = base / "_extracted_app.js"
ext.write_text(m2.group(1), encoding="utf-8")
r = subprocess.run(
    ["node", "--check", str(ext)], capture_output=True, text=True
)
if r.returncode != 0:
    print("FAIL: node --check:", r.stderr or r.stdout)
    sys.exit(1)
print("OK: inlined app script syntax (node --check)")
ext.unlink(missing_ok=True)
print("All checks passed.")
