"""Offline: build the A/B comparison report for the Atrium emissive conversion.

Reads   atrium/populate_out.json (manifest), atrium/report/ab/E###_{orig,conv}_v{0..3}.png
Writes  atrium/report/ab_sheets/E###.jpg, atrium/report/ab_metrics.csv,
        atrium/report/emissive_AB_report.html  (mobile friendly, sorted by difference)
"""
import csv
import html
import json
import os

import numpy as np
from PIL import Image

HERE = os.environ.get("OG_SWAP_WORK") or os.getcwd()   # job folder; contains atrium/-style subfolder
SUB = os.environ.get("OG_SWAP_SUB", "atrium")
REP = os.path.join(HERE, SUB, "report")
AB = os.path.join(REP, "ab")
SHEETS = os.path.join(REP, "ab_sheets")
os.makedirs(SHEETS, exist_ok=True)
MAN = [m for m in json.load(open(os.path.join(HERE, SUB, "populate_out.json"), encoding="utf-8"))["manifest"]
       if m.get("actor_conv")]
CAT = {0: "Custom", 1: "Candle", 2: "40W", 3: "60W/9W LED", 4: "100W/15W LED", 5: "Fluor. tube", 6: "Car low",
       7: "Car high/LED", 8: "LED street", 9: "High-bay", 10: "Stadium"}


def lin(a):
    a = a / 255.0
    return np.where(a <= 0.04045, a / 12.92, ((a + 0.055) / 1.055) ** 2.4)


def lab(rgb_lin):
    m = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]])
    xyz = rgb_lin @ m.T / np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


def short(p):
    return (p or "").split(".")[0].rsplit("/", 1)[-1]


SETS = [("lo", "ab", "暗夜 EV100 0.5（曝光下限）"), ("hi", "ab_ev5", "亮夜 EV100 5（曝光上限）")]


def measure(e, sub, tag):
    O, Cv = [], []
    for v in range(4):
        O.append(np.asarray(Image.open(os.path.join(REP, sub, "%s_orig_v%d.png" % (e, v))).convert("RGB")).astype(float))
        Cv.append(np.asarray(Image.open(os.path.join(REP, sub, "%s_conv_v%d.png" % (e, v))).convert("RGB")).astype(float))
    o, c = np.stack(O), np.stack(Cv)
    lo_, lc = lin(o), lin(c)
    w = np.array([0.2126, 0.7152, 0.0722])
    yo, yc = lo_ @ w, lc @ w
    mask = np.maximum(yo, yc) > 0.002
    if mask.sum() < 50:
        ev = pk = de = 0.0
    else:
        ev = float(np.log2((yc[mask].mean() + 1e-4) / (yo[mask].mean() + 1e-4)))
        q = np.maximum(yo, yc)
        hot = mask & (q >= np.percentile(q[mask], 95))
        pk = float(np.log2((yc[hot].mean() + 1e-4) / (yo[hot].mean() + 1e-4)))
        de = float(np.linalg.norm(lab(lo_[mask]) - lab(lc[mask]), axis=-1).mean())
    a = max(abs(ev), abs(pk))
    st = "OK" if a < 0.5 and de < 6 else ("CHECK" if a < 1.5 and de < 15 else "BIG")
    t = 200
    top = np.concatenate([np.asarray(Image.fromarray(x.astype(np.uint8)).resize((t, t))) for x in O], 1)
    bot = np.concatenate([np.asarray(Image.fromarray(x.astype(np.uint8)).resize((t, t))) for x in Cv], 1)
    sep = np.full((4, top.shape[1], 3), 60, np.uint8)
    Image.fromarray(np.concatenate([top, sep, bot], 0)).save(os.path.join(SHEETS, "%s_%s.jpg" % (e, tag)), quality=88)
    return {"ev": round(ev, 2), "pk": round(pk, 2), "de": round(de, 1), "st": st,
            "score": round(a + de / 10.0, 3)}


rows = []
for m in MAN:
    e = m["id"]
    try:
        res = {tag: measure(e, sub, tag) for tag, sub, _ in SETS}
    except FileNotFoundError:
        continue
    info = m.get("conv_info") or []
    flags = sorted({f for i in info for f in i["flags"]})
    worst = max(res.values(), key=lambda r: r["score"])
    order = ["OK", "CHECK", "BIG"]
    best_st = min((r["st"] for r in res.values()), key=order.index)
    worst_st = max((r["st"] for r in res.values()), key=order.index)
    status = worst_st if worst_st == best_st else "%s~%s" % (best_st, worst_st)
    if flags and status == "OK":
        status = "OK*"
    row = {"id": e, "group": m["group"], "mesh": short(m["mesh"]), "count": 0,
           "mis": " | ".join(i["slot_mi"] for i in info),
           "change": " | ".join(("%s -> 合并到 %s (cat %d, I %g)" % (i["old"], i["merged_into"], i["keep_cat"], i["keep_I"]))
                                if i.get("merged_into") else
                                ("%s -> cat %d %s, I %g%s" % (i["old"], i["cat"], CAT.get(i["cat"], ""), i["I"],
                                                              ", OFF" if not i["switch"] else "")) for i in info),
           "merged": ", ".join("%s→%s" % (i["slot_mi"], i["merged_into"]) for i in info if i.get("merged_into")),
           "flags": ", ".join(flags), "notes": " | ".join(n for i in info for n in i["notes"]),
           "status": status, "score": worst["score"]}
    for tag, _, _ in SETS:
        for k in ("ev", "pk", "de", "st"):
            row["%s_%s" % (k, tag)] = res[tag][k]
    rows.append(row)

layout = {i["id"]: i for i in json.load(open(os.path.join(HERE, SUB, "review_layout.json")))}
for r in rows:
    r["count"] = layout.get(r["id"], {}).get("count", 0)
rows.sort(key=lambda r: -r["score"])

with open(os.path.join(REP, "ab_metrics.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
    w.writeheader()
    w.writerows(rows)

def bucket(st):
    return "BIG" if st == "BIG" else ("OK" if st in ("OK", "OK*") else "CHECK")


cnt = {k: sum(1 for r in rows if bucket(r["status"]) == k) for k in ("BIG", "CHECK", "OK")}
cnt_star = sum(1 for r in rows if r["status"] == "OK*")
br_lo = sum(1 for r in rows if r["pk_lo"] > 0.5)
br_hi = sum(1 for r in rows if r["pk_hi"] > 0.5)
dk_hi = sum(1 for r in rows if r["pk_hi"] < -0.5)
C = {"BIG": "#ff6b6b", "CHECK": "#ffcc4d", "OK": "#7ee08a"}


def card(r):
    sign = lambda v: ("+%.2f" % v) if v > 0 else ("%.2f" % v)
    shots = ""
    for tag, _, title in SETS:
        shots += ('<div class="sh"><div class="lbl"><span>%s</span><span class="st2" style="color:%s">%s</span></div>'
                  '<img loading="lazy" src="ab_sheets/%s_%s.jpg" alt="%s %s">'
                  '<div class="m">ΔEV 平均 <b>%s</b> · 高光 <b>%s</b> · ΔE <b>%s</b></div></div>') % (
            title, C[bucket(r["st_" + tag])], r["st_" + tag], r["id"], tag, r["id"], tag,
            sign(r["ev_" + tag]), sign(r["pk_" + tag]), r["de_" + tag])
    b = bucket(r["status"])
    return """<div class="card" data-s="%s" data-q="%s">
<div class="hd"><span class="st" style="background:%s">%s</span><b>%s</b> <span class="g">[%s]</span> %s <span class="g">x%d</span></div>
<div class="lbl"><span>每张图：上 = 原始，下 = 转换后（前 / 后 / 右 / 左）</span></div>%s
<div class="mi">%s</div><div class="ch">%s</div>%s%s</div>""" % (
        b, html.escape((r["id"] + " " + r["mesh"] + " " + r["mis"] + " " + r["flags"]).lower()),
        C[b], r["status"], r["id"], r["group"], html.escape(r["mesh"]), r["count"], shots,
        html.escape(r["mis"]), html.escape(r["change"]),
        ('<div class="fl">! %s</div>' % html.escape(r["flags"])) if r["flags"] else "",
        ('<div class="nt">%s</div>' % html.escape(r["notes"])) if r["notes"] else "")


page = """<!doctype html><html lang="zh"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>__TITLE__ A/B 对比</title>
<style>
body{margin:0;background:#141416;color:#e8e8ea;font:14px/1.5 -apple-system,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}
header{padding:16px;border-bottom:1px solid #2a2a2e;position:sticky;top:0;background:#141416;z-index:2}
h1{font-size:17px;margin:0 0 6px}.sum span{display:inline-block;margin:2px 10px 2px 0}
.bar{margin-top:8px;display:flex;flex-wrap:wrap;gap:6px}.bar button{background:#26262b;color:#ddd;border:1px solid #3a3a40;border-radius:14px;padding:4px 12px;font-size:13px}
.bar button.on{background:#e8e8ea;color:#111}input{background:#1d1d21;border:1px solid #3a3a40;color:#eee;border-radius:14px;padding:4px 12px;flex:1;min-width:140px}
.note{font-size:12px;color:#9a9aa2;margin-top:6px}
main{display:grid;grid-template-columns:repeat(auto-fill,minmax(340px,1fr));gap:12px;padding:12px}
.card{background:#1c1c20;border:1px solid #2a2a2e;border-radius:10px;padding:10px}
.card img{width:100%%;border-radius:6px;display:block;background:#000}
.hd{margin-bottom:6px}.st{color:#111;border-radius:8px;padding:1px 8px;font-size:12px;margin-right:6px;font-weight:600}
.g{color:#8d8d96}.lbl{display:flex;justify-content:space-between;font-size:11px;color:#8d8d96;margin:2px 0 4px}
.m{font-size:13px}.mi{font-size:12px;color:#b9b9c2;word-break:break-all}.ch{font-size:12px;color:#cfe8ff}
.fl{font-size:12px;color:#ffcc4d}.sh{margin-bottom:6px}.st2{font-weight:600}.nt{font-size:11px;color:#8d8d96}
</style></head><body>
<header><h1>__TITLE__ · A/B 对比（%d 对）</h1>
<div class="sum"><span style="color:#ff6b6b">BIG %d</span><span style="color:#ffcc4d">CHECK / 看曝光 %d</span><span style="color:#7ee08a">OK %d（其中带标记 %d）</span>
<span>高光变亮 &gt;+0.5EV：暗夜 %d / 亮夜 %d</span><span>亮夜变暗 %d</span></div>
<div class="bar"><button class="on" data-f="">全部</button><button data-f="BIG">BIG</button><button data-f="CHECK">CHECK</button><button data-f="OK">OK</button><input id="q" placeholder="搜索 ID / mesh / MI / flag"></div>
<div class="note">拍摄：每个物体只渲染它自己，黑背景，前/后/右/左 4 个方向。曝光取 L_HK_Map 夜间 PPV 的两端（自动曝光 EV100 0.5–5，补偿 +1.05），用手动曝光固定成两档：暗夜 = 下限 0.5，亮夜 = 上限 5。
旧 master 除以 EyeAdaptation（屏幕亮度不随曝光变），新 master 是绝对亮度，所以两档差别很大；实际游戏介于两者之间。状态 "A~B" = 两档结果不同。
ΔEV = log2(转换后 / 原始) 的线性亮度，平均 = 物体全部像素，高光 = 最亮 5%%；ΔE = CIE76 平均色差。
OK：|ΔEV|&lt;0.5 且 ΔE&lt;6；CHECK：|ΔEV|&lt;1.5 且 ΔE&lt;15；其他 BIG。OK* = 数值接近但有标记（Perlin、MRO 等）。按差异从大到小排序。</div></header>
<main id="g">%s</main>
<script>
const bs=[...document.querySelectorAll('.bar button')],q=document.getElementById('q'),cs=[...document.querySelectorAll('.card')];let f='';
function ap(){const t=q.value.toLowerCase();cs.forEach(c=>{c.style.display=((!f||c.dataset.s===f)&&(!t||c.dataset.q.includes(t)))?'':'none'})}
bs.forEach(b=>b.onclick=()=>{bs.forEach(x=>x.classList.remove('on'));b.classList.add('on');f=b.dataset.f;ap()});q.oninput=ap;
</script></body></html>""" % (len(rows), cnt["BIG"], cnt["CHECK"], cnt["OK"], cnt_star, br_lo, br_hi, dk_hi,
                            "\n".join(card(r) for r in rows))
open(os.path.join(REP, "emissive_AB_report.html"), "w", encoding="utf-8").write(page.replace("__TITLE__", os.environ.get("OG_SWAP_TITLE", "LI_LA_KWC_Atrium_01 自发光转换")))
print(len(rows), "pairs;", cnt, "OK*", cnt_star, "brighter lo/hi", br_lo, br_hi, "darker hi", dk_hi)
import collections as _C
print(_C.Counter(r["status"] for r in rows))
for r in rows[:10]:
    print(r["status"], r["id"], r["mesh"][:30], r["mis"][:34], "lo pk", r["pk_lo"], "hi pk", r["pk_hi"], "dE hi", r["de_hi"])
