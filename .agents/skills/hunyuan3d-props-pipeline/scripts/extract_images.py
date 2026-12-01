import openpyxl, os, sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

src = r"E:/Workfiles/OG2/DownloadedFiles/benchmark相关道具清单.xlsx"
out_dir = r"C:/Users/hongczhu/WorkBuddy/2026-08-03-18-02-10/props_out/_参考图"
os.makedirs(out_dir, exist_ok=True)

wb = openpyxl.load_workbook(src, data_only=True)
ws = wb.worksheets[0]
count = 0
for img in getattr(ws, "_images", []):
    try:
        anchor = img.anchor
        col = getattr(anchor, "_from", None).col if hasattr(anchor, "_from") else None
        row = getattr(anchor, "_from", None).row if hasattr(anchor, "_from") else None
    except Exception:
        col = row = None
    if row is None:
        continue
    name = ws.cell(row=row + 1, column=2).value or f"row{row+1}"
    ext = img.format if img.format else "png"
    fn = f"R{row+1:03d}_{str(name).replace('/','_')}.{ext}"
    raw = img._data
    if callable(raw):
        data = raw()
    elif hasattr(raw, "read"):
        data = raw.read()
    else:
        data = raw
    with open(os.path.join(out_dir, fn), "wb") as f:
        f.write(data)
    count += 1
    print(f"+ {fn} ({len(data)//1024}KB, col={col}, row={row+1})")
print("total images:", count)
