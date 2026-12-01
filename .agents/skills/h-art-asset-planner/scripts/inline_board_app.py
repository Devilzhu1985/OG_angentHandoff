"""Merge board-app.js into board/index.html (file:// safe — no external script).

After the first merge, index.html no longer has <script src="board-app.js">.
This script replaces the inline <script> block that follows the embedded JSON.
"""
import re
from pathlib import Path

base = Path(__file__).resolve().parent.parent / "board"
html_path = base / "index.html"
js_path = base / "board-app.js"
html = html_path.read_text(encoding="utf-8")
js = js_path.read_text(encoding="utf-8")

src_marker = '<script src="board-app.js"></script>'
if src_marker in html:
    html_path.write_text(html.replace(src_marker, "<script>\n" + js + "\n</script>", 1), encoding="utf-8")
    print("Inlined board-app.js (from src marker)")
    raise SystemExit(0)

pat = r"(<script id=\"embedded-default-json\" type=\"application/json\">[\s\S]*?</script>\s*<script>\s*)[\s\S]*?(</script>\s*</body>)"
m = re.search(pat, html)
if not m:
    raise SystemExit("Could not find embedded JSON + app script block — check index.html")

new_html = re.sub(pat, lambda mm: mm.group(1) + js + "\n" + mm.group(2), html, count=1)
html_path.write_text(new_html, encoding="utf-8")
print("Refreshed inlined board-app.js after embedded JSON block")
