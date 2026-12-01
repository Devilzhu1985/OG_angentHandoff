"""Embed board/data/default_project.json into board/index.html for file:// use."""
import re
from pathlib import Path

base = Path(__file__).resolve().parent.parent / "board"
j = (base / "data" / "default_project.json").read_text(encoding="utf-8")
h = (base / "index.html").read_text(encoding="utf-8")
pat = r'(<script id="embedded-default-json" type="application/json">)[\s\S]*?(</script>)'
new_h, n = re.subn(
    pat, lambda m: m.group(1) + "\n" + j.strip() + "\n" + m.group(2), h, count=1
)
if n != 1:
    raise SystemExit(f"replace failed: {n}")
(base / "index.html").write_text(new_h, encoding="utf-8")
print("embedded ok")
