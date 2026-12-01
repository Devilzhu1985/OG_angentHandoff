---
name: hunyuan3d-props-pipeline
description: 用腾讯混元 3D（Hunyuan 3D v3.1）批量生成游戏道具资产的完整管线，适用于 OG2 九龙城寨等项目的 benchmark 道具清单（xlsx）：提取「AI生成占位」条目 → 提取并分类参考图（A净背景/B场景/C剧照）→ 文生/图生 3D（PBR）→ 按 SM_Props_* 命名落盘 → 包围盒测量 + 尺寸校准（缩放写入 GLB 顶点）→ model-viewer 验收页/画廊（展示时必须同时展示参考图做对比）→ 视觉验收与 Handoff 状态更新。当用户要求生成道具 3D 模型、处理道具清单、生成/验收 3D 资产、写 Handoff 计划时使用。
description_zh: 混元3D道具生成管线
description_en: Hunyuan 3D props pipeline
disable: false
agent_created: true
---

# hunyuan3d-props-pipeline

## When to use
- 用户提供游戏道具/资产清单（xlsx），要求把标记「AI生成占位」的道具用混元 3D 生成
- 要求"生成/重做/验收 3D 模型"、"参考图"、"尺寸校准"、"Handoff"、"画廊/HTML 展示 3D"
- 场景特征：OG2 九龙城寨（城寨-道具清单list 0814）等 benchmark 道具资产

## 前置环境（Windows WorkBuddy Desktop）
- venv Python（已装 openpyxl/pygltflib/numpy/requests）：
  `C:\Users\hongczhu\.workbuddy\binaries\python\envs\default\Scripts\python.exe`
- 混元 3D 脚本（必须用 app.asar.unpacked 路径）：
  `C:\Users\hongczhu\AppData\Local\Programs\WorkBuddy\resources\app.asar.unpacked\resources\plugins\workbuddy-builtin\skills\buddy-multimodal-generation\scripts\buddy-cloud.py`
- 凭证：每次生成前调用 connect_cloud_service 取 tempToken（禁止复用旧 token、禁止外露）；通过 `--token-stdin` 传入
- 本地预览服务：`python -m http.server 18899 --bind 127.0.0.1 > http_server.log 2>&1`（后台，日志必须重定向到文件，否则会假死返回 Empty reply）

## 新 MCP 通道（优先用，无 buddy-cloud 每日 5 上限）
> buddy-cloud.py 的 hy-3d 有「每日提交上限 5」；改用以下 MCP 工具绕过：
- 文生 3D：`mcp__tripo-3d__tripo_text_to_3d`（pbr=true 开 PBR）或 `mcp__model3d-hunyuan__hunyuan_text_to_3d`
- 图生 3D：`mcp__model3d-hunyuan__hunyuan_image_to_3d`（image_url 支持**本地文件路径**，自动传 COS）
- 多视图 3D：`mcp__model3d-hunyuan__hunyuan_multiview_to_3d`
- 结果轮询：`mcp__task-poller__poll_task`（service=hunyuan-3d / tripo-3d，extra={model:"hunyuan-3d-v3.1-image2gen-wf"}，传 output_dir 自动下载）
- 提交返回 task_id → poll_task 拉取（自动下载到 output_dir，文件名带 task_id 后缀）→ 重命名为 SM_Props_* 规范名 → measure/scale 同老流程
- 注意：poll_task 若「not available」，需用户在连接器里启用 task-poller 服务后重新加载会话

## Steps（管线全流程）
1. **读表格**：企微在线表用 wecomcli-sheet（docid 从 URL 提取）；本地 xlsx 用 tencent-docs-routing → tencent-local-office-edit（44MB 大文件重开易失败，兜底用 openpyxl：`props_dump` 全量导出）。
2. **提取 AI 占位清单**：做法列 = 「AI生成占位」的条目 → 记录 命名/尺寸参考/路径/场景。命名规范：`SM_Props_<类别>_<资产>_<序号>`；贴图 `T_主题_类别_资产_序号_贴图种类`；蓝图 `BP_主题_区域_类别_资产_序号`。
3. **提取参考图**（scripts/extract_images.py）：xlsx 内嵌图 → `props_out/_参考图/R行号_道具名.png`（按 anchor 定位到行）。**分类**：
   - A 类 净背景单品图 → 图生 3D（形状最准）
   - B 类 场景/在用图 → 仅文本 prompt + 提示"前景单一物体"，或裁切
   - C 类 剧照/无关图（如电影截图）→ 退纯文本 prompt，不用图
4. **生成 3D**（并行 5 个任务没问题，但注意每日提交上限——见坑 1）：
   - 文生：`echo -n "<token>" | python buddy-cloud.py 3d "<prompt 含尺寸+风格+轻度做旧+写实>" --enable-pbr --token-stdin`
   - 图生：`python scripts/submit_image3d.py "<参考图路径>" "<prompt>" "<token>" "props_out/_jobs/<name>.json"`（base64 直传，结果**落盘 JSON**，避免任务输出丢失与 Windows 32K 命令行限制）
5. **下载落盘**：从结果 JSON 取 GLB/OBJ/PreviewImageUrl 三个 URL，curl 到 `props_out/<命名>/`，命名 = 表格「命名」列，先备份 `_raw.glb`。
6. **尺寸校准**：
   - `python scripts/measure_glb.py <glb>` → 输出包围盒 (x,y,z)，**Z 轴为高度方向**（混元输出 Z-up，底部在 z 负值）
   - 缩放系数 = 目标尺寸 / 对应轴实测；`python scripts/scale_glb.py <raw> <out> <factor>`（用 numpy+pygltflib 写顶点并更新 min/max）
   - 比例偏差（如手机偏厚、砂锅偏矮）→ 记录偏差并提示引擎内可压缩/拉伸，不要强行等比缩放
7. **验收页**：`python scripts/generate_viewer.py <config.json>`；config 每项含 item_dir/title/target/measured/scale/note/scene/extra_orientation（恒为 ` orientation="90deg 0 0"` 转 Y-up）/**ref_image（必填：参考图路径，展示时参考图与模型同屏对比）**。产出各道具目录下 viewer.html。
8. **画廊**：更新 `props_gallery.html` 的 ITEMS 数组（含 ref 字段，模态框里显示参考图）；刷新状态（⬜待生成/🟡生成中/✅已生成/🎨已验收）。
9. **收尾**：更新 Handoff MD 队列状态；可选把 xlsx 做法列回写为「AI已生成」；全部完成用画廊做视觉验收。

## Pitfalls（血泪坑，务必遵守）
1. **hy-3d 每日提交上限 5**：HTTP 429 "daily submit limit exceeded (5/5)"。若用户称无上限，可重试；否则按天规划批次（每天 5 个）。
2. **后台任务输出会被回收**：任务完成/回收后 TaskOutput 报 "task not found"，stdout 里的结果 URL 会丢。**一切关键结果必须落盘文件**（图生走 _jobs/*.json；文生可加 `> <file>.json` 重定向或改用 submit_image3d.py 的落盘封装）。
3. **Windows 命令行 32K 限制**：base64 图片不能直接塞进 `--image-base64` 参数（>~24KB 图片必炸），用 scripts/submit_image3d.py（import 脚本模块 + exec_module + 调 _build_3d_body/_call_api/_poll_job）绕开。
4. **http.server 假死**：不重定向日志时端口 LISTENING 但 Empty reply；启动必须 `> http_server.log 2>&1`；假死时 `Stop-Process` 杀掉再重启。
5. **混元 GLB 坐标系修复 — 完整流水线**（2026-08-17 多次踩坑最终版）：
   - 混元 GLB 是 **Z-up + 节点自带 rotation [0,0,0.7071,0.7071]**（绕 X +90°），但**方向反了**——应用后模型是**倒置**的（杯口朝下、杯底朝上）。
   - 正确处理：用 `trimesh` 加载（自动应用节点 rotation）→ **绕 X 轴 180° 翻转顶点** `(x, y, z) → (x, -y, -z)` 修正 → **Y 方向居中**让 max y 和 min y 关于 0 对称。
   - 用 `scripts/bake_yup.py <src> <dst>` 一步到位（基于 trimesh，避免 pygltflib 重新打包 GLB 时 bufferView 错位）。
   - **Pivot 统一 bottom center**（用户硬性要求）：X/Z 方向居中（min x ≈ -max x），**Y 底部贴地（min y = 0）**。验收：`trimesh.load` 后 `v[:,1].min() == 0` 且 `abs(v[:,0].min()+v[:,0].max()) < 0.5`、Z 同理。
   - 验收：trimesh 加载后 `vertices[:,1].min()` 应 = 0（bottom center）。注意：trimesh 渲染图**默认 Y 朝下**（屏幕坐标），与 model-viewer 相反，不要被渲染图骗了——以**顶点 Y 范围**为准。
6. **参考图质量参差**：别无脑图生 3D——先 Read 看分类（净背景/场景/剧照），C 类喂图会生成"人+报纸"这类垃圾。
7. **展示规则**：任何模型展示（验收页/画廊）都必须**把对应参考图一起展示**做对比（ref_image 字段）。
8. **token**：只走 --token-stdin 或 submit_image3d.py 参数，禁止把 token 写进环境变量前缀或命令行明文（除封装内传参）；不向用户展示 token。
9. **wecom-cli 版本**：需 ≥1.1.0（旧版 auth show --status 不存在）；wecom-cli 已升级，勿再降级。
10. **editor_sdk 大文件**：44MB xlsx 用 open_file 后要等流式加载，可能 "No workbook open"，直接切 openpyxl 兜底，不要死等。
11. **比例偏差必须修正，不留尾巴**：等比缩放后若某轴比例不对（手机厚、砂锅矮、报纸宽），用 `scripts/scale_glb_axis.py <src> <dst> <sx> <sy> <sz>` 按轴修正到表格尺寸，验收页标「已修正」，不要写"引擎内自行压缩"这类话。
12. **验证必须展示完整画廊**：任何时候给用户验证/展示，都打开 `props_gallery.html`（含之前所有模型 + 参考图），不要只给新模型。
13. **AI 配额/权限卡死的程序化兜底**：图生 3D / view2tex 等可能遇 401 或「配额超限」；对于"本质是带贴图薄片"的道具（报纸/海报/菜单等），用 `scripts/create_textured_quad.py <image> <out.glb> <W cm> <H cm> [crop=l,t,r,b]` 自建薄板 GLB，图片作为 base64 内嵌贴图，1:1 精准，零依赖。
14. **生成后必须自审**（不可跳）：每件道具生成完成后，AI 必须 Read `props_out/<命名>/<命名>_preview.png` 和 `props_out/_参考图/R<行号>_<道具>.png`（或已清理图），对**形态/年代/风格**做匹配判定，分级 ✅通过 / ⚠️风格偏差 / ⚠️数据矛盾(参考图错) / ❌形态不符，结论写到 `props_out/_audit/self_audit_<日期>.md`。❌ 项必须先修正才能进下一批；⚠️ 数据矛盾需用户定方向。
15. **生图通道优先级**（2026-08-17 用户确认混元生图不行）：
   - **首选 Azure gpt-image**（`mcp__image-azure-gpt__text_to_image`）：白底产品图、中文渲染好、效果强
   - 备选 **Gemini**（`mcp__gemini-image__text_to_image`）：gemini-2.5-flash-image 快 / gemini-3-pro-image-preview 更高质量（max 4096px，文字渲染更好）
   - 兜底 **ImageGen**（系统级）
   - **避开** 混元文生图（`mcp__image-hunyuan__generate_image`）——效果不达标
16. **图生 3D 备份原则**：原始下载文件必须**独立命名**（如 `*_img_raw.glb`）且**绝不覆盖**主文件。`scale_glb.py` 会直接修改目标文件，二次调用 = 二次缩放 = 尺寸爆炸。正确顺序：原始下载文件 → 备份为 `*_img_raw.glb` → 处理主文件 → 失败时只重下原始，不重处理。
17. **图生 3D 官方渲染图经常崩坏**（2026-08-17 发现连续 2/2 中招）：茶杯、茶壶的官方 preview.png 出现 UV 展开错误、贴图爆裂、多物体交织等问题。**自审以 viewer.html 实际 3D 为准**，不要看 preview.png 就否定 GLB。GLB 文件结构若尺寸达标、文件大小正常（>5MB），就生成 viewer 让用户目检。
17. **AI 配额/权限卡死的程序化兜底**：图生 3D / view2tex 等可能遇 401 或「配额超限」；对于"本质是带贴图薄片"的道具（报纸/海报/菜单等），用 `scripts/create_textured_quad.py <image> <out.glb> <W cm> <H cm> [crop=l,t,r,b]` 自建薄板 GLB，图片作为 base64 内嵌贴图，1:1 精准，零依赖。

## Verification
- 每个 GLB 生成后：`measure_glb.py` 复测，确认目标轴尺寸 ≈ 表格尺寸（±5%）
- 验收页能通过 `http://localhost:18899/props_out/<命名>/viewer.html` 打开，模型可旋转，参考图同屏可见
- Handoff 队列状态与磁盘产物一致（每项都有 .glb/.obj.zip/_preview.png/viewer.html）
- 每日提交数 < 5（或确认用户无上限）

## 配套文件
- scripts/extract_images.py — xlsx 内嵌图提取（openpyxl anchor 定位行）
- scripts/measure_glb.py — GLB 包围盒测量（pygltflib）
- scripts/scale_glb.py — GLB 顶点等比缩放 + 更新 min/max（numpy）
- scripts/submit_image3d.py — 图生 3D 封装（base64 直传 + 结果落盘 _jobs/*.json）
- scripts/generate_viewer.py — JSON 配置生成验收页（含参考图对比）
- templates/props_gallery.html — 画廊模板（ITEMS 数组 + ref 字段，模态框显示参考图）
