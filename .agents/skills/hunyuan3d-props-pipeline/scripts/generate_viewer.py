import sys, io, os
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

def gen(item_dir, title, target, measured, scale, note, scene, ref_image=None, pbr=True, extra_orientation=""):
    name = os.path.basename(item_dir)
    base = r"C:/Users/hongczhu/WorkBuddy/2026-08-03-18-02-10/props_out"
    d = os.path.join(base, item_dir)
    os.makedirs(d, exist_ok=True)
    if ref_image:
        ref_html = ('<div class="compare">'
                    '<div class="cmp"><div class="lab">参考图（表格图示）</div>'
                    f'<img src="{ref_image}" alt="参考图" onerror="this.style.display=\'none\'"></div>'
                    '<div class="cmp"><div class="lab">AI 生成预览</div>'
                    f'<img src="{name}_preview.png" alt="生成预览"></div></div>')
    else:
        ref_html = f'<img class="preview" src="{name}_preview.png" alt="官方渲染预览图">'
    html = f'''<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>验收 · {name}</title>
<script type="module" src="https://unpkg.com/@google/model-viewer/dist/model-viewer.min.js"></script>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  :root {{ --bg:#f5f6fa; --card:#fff; --ink:#1f2937; --ink2:#5f6b7a; --accent:#0f6e56; --line:#e5e8ef; --radius:16px; }}
  body {{ font-family:-apple-system,"PingFang SC","Microsoft YaHei",sans-serif; background:var(--bg); color:var(--ink); }}
  header {{ padding:36px 24px 6px; text-align:center; }}
  .badge {{ display:inline-block; font-size:13px; color:#0c5a45; background:#e1f5ee; border:1px solid #9fe1cb; padding:4px 14px; border-radius:999px; margin-bottom:12px; }}
  h1 {{ font-size:25px; font-weight:600; letter-spacing:.5px; }}
  header p {{ margin-top:8px; font-size:13px; color:var(--ink2); }}
  main {{ max-width:1080px; margin:0 auto; padding:18px 24px 44px; }}
  .viewer-wrap {{ position:relative; width:100%; height:62vh; min-height:400px; background:#eef0f4; border-radius:var(--radius); overflow:hidden; border:1px solid var(--line); }}
  model-viewer {{ width:100%; height:100%; --poster-color:#eef0f4; }}
  .fallback {{ position:absolute; inset:0; display:flex; flex-direction:column; align-items:center; justify-content:center; gap:12px; background:#eef0f4; }}
  .fallback img {{ max-width:60%; max-height:66%; object-fit:contain; border-radius:10px; }}
  .fallback .msg {{ font-size:13px; color:#4b5563; padding:0 20px; text-align:center; }}
  .fallback.hidden {{ display:none; }}
  .hint {{ position:absolute; left:16px; bottom:14px; font-size:13px; color:#4b5563; background:rgba(255,255,255,.88); padding:6px 14px; border-radius:999px; pointer-events:none; z-index:2; }}
  .grid {{ display:grid; grid-template-columns:1fr 1fr; gap:18px; margin-top:20px; }}
  .card {{ background:var(--card); border:1px solid var(--line); border-radius:var(--radius); padding:18px 20px; }}
  .card h3 {{ font-size:14px; font-weight:600; margin-bottom:12px; }}
  .dim {{ font-size:13px; line-height:1.9; background:var(--bg); border-radius:10px; padding:11px 13px; border-left:3px solid var(--accent); color:#374151; }}
  .preview {{ width:100%; border-radius:10px; display:block; border:1px solid var(--line); }}
  .compare {{ display:grid; grid-template-columns:1fr 1fr; gap:12px; }}
  .cmp {{ text-align:center; }}
  .cmp .lab {{ font-size:12px; color:var(--ink2); margin-bottom:6px; }}
  .cmp img {{ width:100%; border-radius:10px; border:1px solid var(--line); display:block; }}
  .downloads {{ display:flex; gap:12px; margin-top:20px; flex-wrap:wrap; }}
  .dl {{ flex:1; min-width:180px; text-align:center; text-decoration:none; color:#fff; background:#1f2937; border-radius:12px; padding:13px 10px; font-size:13px; font-weight:500; transition:transform .15s ease,background .15s ease; }}
  .dl:hover {{ transform:translateY(-2px); background:#0f6e56; }}
  .dl small {{ display:block; font-weight:400; font-size:11px; opacity:.75; margin-top:4px; }}
  footer {{ text-align:center; font-size:12px; color:#9aa3af; padding:20px 0 34px; }}
  @media (max-width:720px){{ .grid{{grid-template-columns:1fr;}} }}
</style>
</head>
<body>
<header>
  <div class="badge">OG2 城寨道具 · AI 占位模型 · 验收</div>
  <h1>{name}</h1>
  <p>{title} · 混元 3D 生成 · PBR{' · 尺寸已校准' if scale else ''}</p>
</header>
<main>
  <div class="viewer-wrap">
    <div class="fallback" id="fallback">
      <img src="{name}_preview.png" alt="渲染预览">
      <div class="msg" id="fbMsg">3D 模型加载中，请稍候…</div>
    </div>
    <model-viewer id="mv" src="{name}.glb"
      poster="{name}_preview.png"
      camera-controls auto-rotate shadow-intensity="1" exposure="1.1"></model-viewer>
    <div class="hint">鼠标拖拽旋转 · 滚轮缩放</div>
  </div>
  <div class="grid">
    <div class="card">
      <h3>尺寸校准</h3>
      <div class="dim">
        表格目标：{target}<br>
        实测（已校准）：{measured}<br>
        缩放系数：{scale}（原始 GLB 备份：{name}_raw.glb）<br>
        {note}
      </div>
    </div>
    <div class="card">
      <h3>渲染预览</h3>
      {ref_html}
    </div>
  </div>
  <div class="downloads">
    <a class="dl" href="{name}.glb" download>下载 GLB<small>已校准尺寸</small></a>
    <a class="dl" href="{name}.obj.zip" download>下载 OBJ<small>原始比例</small></a>
    <a class="dl" href="{name}_preview.png" download>下载预览图<small>PNG</small></a>
  </div>
</main>
<footer>{scene} · OG2 城寨道具资产管线 · 混元 3D · 2026-08-17</footer>
<script>
  var mv=document.getElementById('mv'), fb=document.getElementById('fallback'), m=document.getElementById('fbMsg');
  if(mv){{
    mv.addEventListener('load',function(){{fb.classList.add('hidden');}});
    mv.addEventListener('error',function(){{m.textContent='模型加载失败：请通过 http://localhost:18899 访问本页（需同源加载 GLB）。';}});
  }}
</script>
</body>
</html>'''
    with open(os.path.join(d, "viewer.html"), "w", encoding="utf-8") as f:
        f.write(html)
    print("OK:", name)

if __name__ == "__main__":
    import json
    cfg = json.load(open(sys.argv[1], encoding="utf-8"))
    for c in cfg:
        gen(**c)
