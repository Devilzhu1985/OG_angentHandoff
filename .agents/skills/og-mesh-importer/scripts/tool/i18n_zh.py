# -*- coding: utf-8 -*-
"""Chinese (Simplified) catalog for MRO Packer.

English source strings are the keys. That is deliberate: a missing entry
degrades to readable English instead of showing a symbolic key like
`btn.pack.label`, and adding a new UI string never requires touching this file
before the tool still works.

Rules for editing:
  * Keep every {placeholder} exactly as it appears in the English key.
    They are named, not positional, so the order may be changed freely to suit
    Chinese word order - but a typo'd or dropped name breaks the format call.
  * Keep translations short. Chinese glyphs are wider than Latin text and the
    left column of the UI is a fixed width, so a faithful-but-long rendering
    will be clipped where the English fit.
  * Terms left in English on purpose, because they are what the file names,
    the DCC tools and the shader code actually say: MRO / SRO / ORM, Spec,
    BaseColor, PS (Photoshop levels), RGB channel letters.
"""

ZH = {
    # ---------------- window / header ---------------- #
    "metallic + specular packed into one MRO channel": "金属度 + 高光打包进同一个 MRO 通道",
    "Text": "字号",
    "Language: {name}": "语言：{name}",
    "Text size: {label} (saved; reopen the app for a fully consistent layout)":
        "字号：{label}（已保存；重开程序可获得完全一致的排版）",

    # ---------------- steps / sections ---------------- #
    "Source": "来源",
    "Assets": "资产",
    "Maps": "贴图",
    "Packing": "打包",
    "Asset": "资产",
    "Status": "状态",
    "Write to": "写入",

    # ---------------- folder drop ---------------- #
    "Drop a texture folder here      or click to browse":
        "把贴图文件夹拖到这里      或点击浏览",
    "Pick a folder of textures": "选择贴图文件夹",
    "every asset inside is found and paired automatically": "自动识别并配对其中的每个资产",
    "Include subfolders": "包含子文件夹",
    "Re-scan": "重新扫描",
    "Browse...": "浏览...",
    "{folder}   -   {total} asset(s), {ready} ready":
        "{folder}   -   {total} 个资产，{ready} 个就绪",
    "{folder}   -   nothing recognised": "{folder}   -   未识别到任何贴图",
    "All": "全选",
    "None": "全不选",

    # ---------------- map slots ---------------- #
    "MRO  -  gets overwritten": "MRO  -  会被覆盖",
    "drop the MRO / SRO / ORM texture here": "把 MRO / SRO / ORM 贴图拖到这里",
    "Specular": "高光",
    "drop a Spec texture, or a BaseColor map to derive one":
        "拖入 Spec 贴图，或用 BaseColor 贴图推导",
    "Metallic  (optional)": "金属度（可选）",
    "empty = use MRO.R as the metallic signal": "留空 = 用 MRO.R 作为金属度信号",
    "drop a file on a slot to override": "把文件拖到槽位上可手动覆盖",
    "Image maps": "图像贴图",
    "All files": "所有文件",

    # ---------------- conventions ---------------- #
    "Studio S-channel": "工作室 S 通道",
    "metal PS 180-255    spec PS 115-140": "金属 PS 180-255    高光 PS 115-140",
    "Even 50 / 50": "均分 50 / 50",
    "metal PS 128-255    spec PS 0-125": "金属 PS 128-255    高光 PS 0-125",
    "Custom": "自定义",
    "opens the band controls below": "展开下方的区间控制",
    "Changing these leaves the studio convention. The shader constants must be "
    "updated to match - re-copy the decode snippet.":
        "修改这些值将偏离工作室规范。着色器常量必须同步更新 —— 请重新复制解码代码段。",

    # ---------------- band controls ---------------- #
    "Band edges": "区间边界",
    "Linked split (one slider)": "联动分割（单滑杆）",
    "Split": "分割点",
    "Guard gap": "保护间隔",
    "Manual band edges": "手动区间边界",
    "Metal lo": "金属下限",
    "Metal hi": "金属上限",
    "Spec lo": "高光下限",
    "Spec hi": "高光上限",
    "Metal thresh": "金属阈值",
    "Analyze...": "分析...",

    # ---------------- mode ---------------- #
    "Mode": "模式",
    "Zone (safe)": "分区（安全）",
    "Add (clips)": "叠加（会截断）",

    # ---------------- source range ---------------- #
    "Source range": "源范围",
    "Auto-fit metallic range": "自动匹配金属度范围",
    "Auto-fit specular range": "自动匹配高光范围",
    "Metal in lo": "金属输入下限",
    "Metal in hi": "金属输入上限",
    "Spec in lo": "高光输入下限",
    "Spec in hi": "高光输入上限",
    "Trim pct": "裁剪百分比",
    "Auto-fit is on and should stay on for the studio convention: the 26-level "
    "spec band keeps only 14 levels without it.":
        "自动匹配已开启，工作室规范下应保持开启：关闭后 26 级的高光区间只剩 14 级。",

    # ---------------- channels & grade ---------------- #
    "Channels & grade": "通道与调色",
    "Metallic src": "金属度源",
    "Specular src": "高光源",
    "Invert specular": "反转高光",
    "Multiply": "乘法",
    "Offset": "偏移",
    "Gamma": "伽马",

    # ---------------- output ---------------- #
    "Output & backups": "输出与备份",
    "Bit depth": "位深",
    "Save preset": "保存预设",
    "Load preset": "载入预设",
    "Decode snippet": "解码代码段",
    "Run": "运行",

    # ---------------- split analysis ---------------- #
    "Metal lv": "金属级数",
    "Spec lv": "高光级数",
    "Used m/s": "已用 金/高",
    "Metal err (rms/max)": "金属误差（rms/最大）",
    "Spec err (rms/max)": "高光误差（rms/最大）",
    "Wrong band": "错误区间",
    "Verdict": "结论",

    # ---------------- metal albedo check ---------------- #
    # Kept identical to the GUI's wording on purpose: one greppable token for
    # "no verdict" across both interfaces.
    "NOT CHECKED: {reason}": "未检查：{reason}",
    "NO METAL: no metal pixels to test.": "无金属：没有可检测的金属像素。",
    "mask: {src}": "遮罩：{src}",
    "Metal area {pct:.1f}% of map ({px} px), darkest metal albedo "
    "{lum:.4f} linear (PS {ps})":
        "金属区域占贴图 {pct:.1f}%（{px} 像素），最暗金属基色 {lum:.4f}（线性，PS {ps}）",
    "PASS - all metal is at or above the {ref} floor "
    "({floor:.4f} linear / PS {floor_ps}).":
        "通过 —— 所有金属区域均不低于 {ref} 下限（{floor:.4f} 线性 / PS {floor_ps}）。",
    "FAIL - {px} metal pixel(s) ({pct:.2f}% of the metal area) are darker than "
    "{ref} ({floor:.4f} linear / PS {floor_ps}), the darkest metal on the chart. "
    "Brighten the basecolor in those areas, or fix the metallic mask if they "
    "were not meant to be metal.":
        "未通过 —— 有 {px} 个金属像素（占金属区域 {pct:.2f}%）比图表中最暗的金属 {ref}"
        "（{floor:.4f} 线性 / PS {floor_ps}）还要暗。请提亮这些区域的 BaseColor，"
        "若这些区域本不该是金属，请修正金属度遮罩。",

    # ---------------- albedo check controls ---------------- #
    "Check metal albedo against the chart": "按图表校验金属基色",
    "needs a basecolor map; the metal mask comes from the metallic map, "
    "or from MRO.R if there is none":
        "需要 BaseColor 贴图；金属遮罩取自金属度贴图，若没有则取自 MRO.R",
    "Refuse to pack when it fails": "校验失败时拒绝打包",
    "BaseColor is sRGB (recommended)": "BaseColor 为 sRGB（推荐）",
    "Floor: {ref} at {floor:.4f} linear (PS {ps}) - the darkest metal on the chart.":
        "下限：{ref}，{floor:.4f} 线性（PS {ps}）—— 图表中最暗的金属。",
    "Metal albedo check failed": "金属基色校验未通过",
    "BLOCKED: metal too dark": "已阻止：金属过暗",
    "{n} asset(s) were NOT packed because metal areas of their basecolor are "
    "darker than the darkest metal on the reference chart ({ref}, {floor:.4f} "
    "linear / PS {ps}).\n\nWrite them anyway?\n\n"
    "They will read as too dark in engine. Answer No to go back "
    "and fix the basecolor or the metallic mask; the per-asset "
    "numbers are in the log.":
        "有 {n} 个资产未被打包，因为其 BaseColor 的金属区域比参考图表中最暗的金属"
        "（{ref}，{floor:.4f} 线性 / PS {ps}）更暗。\n\n"
        "仍要写入吗？\n\n"
        "这些金属在引擎中会显得过暗。选择「否」可返回修正 BaseColor 或金属度遮罩；"
        "每个资产的具体数值见日志。",
    "{n} asset(s) would be blocked: metal areas of their basecolor "
    "are darker than the darkest metal on the reference chart "
    "({ref}, {floor:.4f} linear / PS {ps}). Nothing was written "
    "(dry run).":
        "有 {n} 个资产将被阻止：其 BaseColor 的金属区域比参考图表中最暗的金属"
        "（{ref}，{floor:.4f} 线性 / PS {ps}）更暗。未写入任何文件（试运行）。",
    "Metal albedo reference chart (linear)": "金属基色参考图表（线性）",
    "Floor in use: {floor:.6f} linear (PS {ps}) from {ref}":
        "当前下限：{floor:.6f} 线性（PS {ps}），来自 {ref}",

    # ---------------- preview ---------------- #
    "Preview": "预览",
    "nothing loaded": "未载入",
    "MRO.R  (before)": "MRO.R（打包前）",
    "Packed channel  (after)": "打包后的通道",
    "Result  (RGB)": "结果（RGB）",
    "Branch map  (red=metal / cyan=spec)": "分支图（红=金属 / 青=高光）",
    "Diagnostics": "诊断信息",
    "Drop a texture folder to begin.": "拖入贴图文件夹即可开始。",

    # ---------------- actions ---------------- #
    "Pack and overwrite": "打包并覆盖",
    "Dry run": "试运行",
    "Save As...": "另存为...",
    "Restore backup": "还原备份",
    "Open folder": "打开文件夹",
    "Reset to defaults": "恢复默认",
    "Log": "日志",
    "Backup original before overwrite": "覆盖前备份原文件",
    "Keep backups": "保留备份数",
    "(16-bit unavailable in this build)": "（此版本不支持 16 位）",

    # ---------------- dialogs ---------------- #
    "Nothing to pack": "没有可打包的内容",
    "Drop a texture folder, or drop maps onto the slots.":
        "请拖入贴图文件夹，或把贴图拖到对应槽位。",
    "No asset is checked.\n\nCheck all {n} ready asset(s) and pack them?":
        "尚未勾选任何资产。\n\n是否勾选全部 {n} 个就绪资产并打包？",
    "No packable asset in the list. Each row needs an MRO map plus a spec or "
    "a basecolor - the Status column says what each one is missing.":
        "列表中没有可打包的资产。每行都需要一张 MRO 贴图，外加 Spec 或 BaseColor"
        "——「状态」列会说明每一行缺什么。",
    "{name} cannot be packed: {why}": "{name} 无法打包：{why}",
    "{name}: channel order read from the file name - metallic source set to "
    "{ch}.":
        "{name}：已从文件名读取通道顺序 —— 金属度来源设为 {ch}。",
    "Metallic source set to {ch} (read from the file name).":
        "金属度来源已设为 {ch}（由文件名推断）。",
    # SIZE stays English: it is the token to grep for when hunting maps that
    # were resampled rather than authored at the MRO's resolution.
    "SIZE {name}: resampled {w}x{h} -> {tw}x{th} to match the MRO.":
        "SIZE {name}：已重采样 {w}x{h} -> {tw}x{th} 以匹配 MRO。",
    "could not match map sizes to the MRO":
        "无法将贴图尺寸匹配到 MRO",
    "Pack and overwrite?": "打包并覆盖？",
    "{n} asset(s) will have their MRO map REPLACED in place.\n"
    "Original: {backup}.{extra}\n\nProceed?":
        "将就地替换 {n} 个资产的 MRO 贴图。\n原文件：{backup}。{extra}\n\n是否继续？",
    "NOTE: {n} of them have NO specular map. Their specular half will be "
    "DERIVED from the basecolor - a placeholder, not authored reflectance.":
        "注意：其中 {n} 个没有高光贴图，其高光部分将由 BaseColor 推导得出 —— "
        "这只是占位数据，并非真正绘制的反射率。",
    "backed up first": "会先备份",
    "NO BACKUP": "不备份",
    "Overwrite original?": "覆盖原文件？",
    "{path}\n\nwill be REPLACED with the packed version.\n"
    "Original: {bak}{extra}\n\nProceed?":
        "{path}\n\n将被替换为打包后的版本。\n原文件：{bak}{extra}\n\n是否继续？",
    "NOTE: the specular half was DERIVED from the basecolor map, not authored. "
    "It is a placeholder.":
        "注意：高光部分由 BaseColor 贴图推导得出，并非手工绘制，仅为占位数据。",
    "Confirm": "确认",
    "{name} is lossy (jpg/webp).\nOverwrite anyway?":
        "{name} 是有损格式（jpg/webp）。\n仍要覆盖吗？",
    "Refusing": "已拒绝",
    "That file looks like a backup. Pick the original MRO.":
        "该文件看起来是备份。请选择原始 MRO 文件。",
    "Restore": "还原",
    "No backup found for this file.": "未找到该文件的备份。",
    "Restore {path}\nfrom\n{bak} ?": "要把\n{bak}\n还原到 {path} 吗？",
    "Write failed": "写入失败",
    "Load failed": "载入失败",
    "Folder scan failed": "文件夹扫描失败",
    "Preset": "预设",
    "Analyze": "分析",
    "Load an MRO and a Spec map first.": "请先载入 MRO 和 Spec 贴图。",
    "Size mismatch.": "尺寸不一致。",

    # ---------------- run status ---------------- #
    # These are looked up through a variable (`t(a.status)`) rather than a
    # literal, because Asset.status holds an English machine key that decides
    # the row colour. A plain source scan cannot see them, so they are grouped
    # here and pinned by name in the test suite.
    "ready": "就绪",
    "waiting": "等待中",
    "no MRO map": "缺 MRO 贴图",
    "working...": "处理中...",
    "done": "完成",
    "dry ok": "试运行通过",
    "clipped {pct}": "截断 {pct}",
    "derived spec": "推导高光",
    "no spec": "无高光",
    "packing {i}/{n}...": "正在打包 {i}/{n}...",
    "DRY {name}": "试运行 {name}",
    "WROTE {name}": "已写入 {name}",
    "[spec DERIVED from basecolor]": "[高光由 BaseColor 推导]",
    "FAILED: {err}": "失败：{err}",
    "FAILED {name}: {err}": "失败 {name}：{err}",
    "Complete: {ok} ok, {fail} failed": "完成：成功 {ok}，失败 {fail}",
    "(dry run)": "（试运行）",

    # ---------------- text size labels ---------------- #
    # Also indirect: looked up as UI_SCALES[key]["label"]. The double space
    # before the bracket is part of the key - keep it.
    "Normal  (9 pt)": "标准  (9 pt)",
    "Large  (11 pt)": "大  (11 pt)",
    "Larger  (13 pt)": "更大  (13 pt)",
    "Largest  (16 pt)": "最大  (16 pt)",

    # ---------------- scan summary ---------------- #
    "{n} asset(s) in {f} folder(s)": "{f} 个文件夹中共 {n} 个资产",
    "{n} ready": "{n} 个就绪",
    "{n} with DERIVED spec": "{n} 个高光为推导",
    "{n} not packable": "{n} 个不可打包",
    "{n} checked": "已勾选 {n} 个",
    "Scanned {folder} ({depth}): {bits}": "已扫描 {folder}（{depth}）：{bits}",
    "recursive": "含子文件夹",
    "top level only": "仅当前层",
    "Nothing recognisable here.\n"
    "Expected names like T_Asset_A_MRO.png next to T_Asset_A_Spec.png, or "
    "separate Roughness / AO maps.":
        "这里没有可识别的贴图。\n"
        "预期文件名形如 T_Asset_A_MRO.png，且与 T_Asset_A_Spec.png 同目录；"
        "也可能是分开的 Roughness / AO 贴图。",
    "Try turning on 'Include subfolders'.": "可以试试勾选「包含子文件夹」。",

    # ---------------- map report ---------------- #
    "Metallic": "金属度",
    "[weak name match]": "[命名弱匹配]",
    "not found": "未找到",

    # ---------------- busy indicators ---------------- #
    "scanning...": "扫描中...",
    "computing...": "计算中...",
    "writing...": "写入中...",
    "Error: {err}": "错误：{err}",

    # ---------------- convention presets ---------------- #
    # Indirect: read as CONVENTIONS[name]["label"] / ["note"].
    "Studio S-channel (PS metal 180-255, spec 115-140)":
        "工作室 S 通道（PS 金属 180-255，高光 115-140）",
    "Studio S-channel convention. Specular gets 26 levels, so source "
    "range remapping is effectively mandatory here.":
        "工作室 S 通道约定。高光只分到 26 个色阶，因此这里几乎必须启用源范围重映射。",
    "Even 50/50 split": "均分 50/50",
    "Balanced default; maximum precision for both signals.":
        "均衡的默认值；两种信号都获得最高精度。",
    "metal PS {pm_lo}-{pm_hi} = {ml} levels, "
    "spec PS {ps_lo}-{ps_hi} = {sl} levels, "
    "threshold PS {thr}. ":
        "金属 PS {pm_lo}-{pm_hi} = {ml} 阶，高光 PS {ps_lo}-{ps_hi} = {sl} 阶，"
        "阈值 PS {thr}。",
    "Auto-fit was switched on for you.": "已自动为你开启自适应拟合。",
    "convention applied: {label}  (metal {ml} lv, spec {sl} lv, "
    "threshold PS {thr})":
        "已应用约定：{label}  （金属 {ml} 阶，高光 {sl} 阶，阈值 PS {thr}）",
    "Custom bands: the decode snippet is now the only source of "
    "truth for the shader. Re-copy it after every change - a band "
    "edge moved here and not mirrored in the shader silently shifts "
    "every decoded value.":
        "自定义分段：解码代码片段现在是着色器唯一的依据。每次改动后都要重新复制——"
        "在这里移动了分段边界却没有同步到着色器，会静默改变所有解码结果。",
    "Convention: custom (advanced sections opened)":
        "约定：自定义（已展开高级设置）",

    # ---------------- band bar / range note ---------------- #
    "thr {ps}": "阈值 {ps}",
    "Remap gain: {gains} more levels than a nominal 0-1 fit. "
    "Shader must undo this - re-copy the decode snippet.":
        "重映射增益：{gains}，比标准 0-1 拟合多出的色阶。着色器必须做逆运算——"
        "请重新复制解码代码片段。",
    "Nominal 0-1 range - no remap gain. Turn auto-fit on to "
    "reclaim unused levels.":
        "标准 0-1 范围——没有重映射增益。开启自适应拟合可回收闲置的色阶。",

    # ---------------- split analysis window ---------------- #
    "Split analysis": "分割点分析",
    "Measured round-trip decode error at each split point":
        "各分割点的往返解码误差实测值",
    "Double-click a row to use that split.": "双击某一行即可采用该分割点。",
    "Applied split {v}": "已应用分割点 {v}",
    "Use selected": "使用所选",

    # ---------------- decode snippet window ---------------- #
    "Decode convention": "解码约定",
    "Measured from the loaded maps:  metal {m_lo}..{m_hi}   "
    "spec {s_lo}..{s_hi}\nThese constants are part of the "
    "convention. Re-export if the input maps change.":
        "根据已载入的贴图测得：金属 {m_lo}..{m_hi}   高光 {s_lo}..{s_hi}\n"
        "这些常量是该约定的一部分。输入贴图变化后请重新导出。",
    "Copy HLSL": "复制 HLSL",
    "Copy Python": "复制 Python",
    "Close": "关闭",
    "Snippet copied to clipboard": "代码片段已复制到剪贴板",

    # ---------------- CLI ---------------- #
    # Only the prose is translated. The leading tokens (ERROR / SKIP / NOTE /
    # PACK / ALBEDO), the flag names and the numeric diagnostic tables stay
    # English: scripts grep the tokens, and CJK glyphs are double-width so a
    # translated table would no longer line up in its fixed-width columns.
    "--folder: not a directory: {path}": "--folder：不是一个目录：{path}",
    "--out cannot be combined with --recursive (many outputs).":
        "--out 不能与 --recursive 同时使用（输出不止一个）。",
    "--{what}-ps expects LO-HI in 0-255, got {got}":
        "--{what}-ps 需要 0-255 之间的 LO-HI，实际收到 {got}",
    "--{what}-ps needs 0 <= LO < HI <= 255, got {lo}-{hi}":
        "--{what}-ps 需要满足 0 <= LO < HI <= 255，实际收到 {lo}-{hi}",
    "16-bit RGB is not supported by this Pillow build; using 8-bit.":
        "当前 Pillow 版本不支持 16 位 RGB，改用 8 位。",
    "Need --mro and --spec, or --folder, or --batch-dir":
        "需要 --mro 和 --spec，或 --folder，或 --batch-dir",
    "bands overlap (spec top {s} >= metal bottom {m} in PS "
    "levels). The decoder could not tell them apart.":
        "分段重叠（高光上限 {s} >= 金属下限 {m}，以 PS 色阶计）。解码器无法区分两者。",
    "no MRO / SRO / ORM map found in that folder.":
        "该文件夹中没有找到 MRO / SRO / ORM 贴图。",
    "no spec - deriving from basecolor": "没有 Spec — 将从 BaseColor 推导",
    "no spec and no basecolor": "既没有 Spec 也没有 BaseColor",
    "no spec map (pass --from-basecolor to derive one)":
        "没有 Spec 贴图（加 --from-basecolor 可推导一张）",
    "no specular map - deriving one from the basecolor "
    "luminance (placeholder, not authored reflectance).":
        "没有高光贴图 — 将由 BaseColor 亮度推导一张（占位用，并非真正绘制的反射率）。",
    "no specular map and no basecolor to derive one from.":
        "既没有高光贴图，也没有可用于推导的 BaseColor。",
    "no specular map found. A basecolor map is present - "
    "pass --from-basecolor to derive a placeholder spec "
    "from it.":
        "没有找到高光贴图。但存在 BaseColor 贴图 — 加 --from-basecolor 可由它推导一张占位 Spec。",
    "nothing packable found.": "没有找到可打包的资产。",
    "{n} to pack, {b} to build, {s} skipped":
        "待打包 {n} 个，待新建 {b} 个，跳过 {s} 个",

    # ---------------- diagnostics block ---------------- #
    # The row labels go through tpad(), which pads to a DISPLAY width of 13
    # cells. Keep each one at 6 CJK glyphs or fewer or the value column shifts.
    "bands": "分段",
    "PS levels": "PS 色阶",
    "src range": "源范围",
    "levels kept": "保留色阶",
    "range": "范围",
    "split": "占比",
    "clipped": "截断",
    "decode thr": "解码阈值",
    "decode err": "解码误差",
    "branch": "分支",
    "build": "新建",
    "resized": "重采样",
    "defaults": "默认值",
    "note": "说明",
    "(total {n}, {bits} out)": "（合计 {n}，输出 {bits}）",
    "mean {v}": "均值 {v}",
    "100% recoverable (0 px misclassified)": "100% 可还原（0 px 判错）",
    "!! {n} px ({pct}%) decode to the WRONG band":
        "!! 有 {n} px（{pct}%）会解码到错误的分段",
    "!! clipping - use Zone mode or narrow the bands":
        "!! 出现截断 — 请改用 Zone 模式或收窄分段",
    "!! bands overlap - decoder cannot separate them":
        "!! 分段重叠 — 解码器无法区分两者",
    "!! very few levels - expect banding": "!! 色阶极少 — 预计会出现色带",
    "!  {tag} band holds {cap} levels but the source has "
    "{used} distinct values ({ratio}x compression)":
        "!  {tag} 分段只能容纳 {cap} 个色阶，而源图有 {used} 个不同取值"
        "（压缩 {ratio} 倍）",
    "!  spec is DERIVED from basecolor, not authored ({note})":
        "!  Spec 由 BaseColor 推导而来，并非手工绘制（{note}）",

    # --- v1.5.1: the gate reports every outcome, including PASS and "could not
    # check". Those strings are what make a check that never ran distinguishable
    # from one that succeeded. The ALBEDO token itself is added by the caller
    # and stays English, because build scripts grep for it.
    "{path}\n\n{err}\n\nWrite it anyway?\n\n"
    "The metal will read as too dark in engine. Answer No to go back "
    "and brighten the basecolor.":
        "{path}\n\n{err}\n\n仍要写入吗？\n\n"
        "这些金属在引擎中会显得过暗。选择「否」可返回提亮 BaseColor。",
    # OVERRIDE stays English: it is the token to grep for when auditing which
    # textures shipped despite a failed check.
    "ALBEDO OVERRIDE - writing anyway at your request. This "
    "is recorded in {log}.":
        "ALBEDO OVERRIDE —— 按你的要求仍然写入。此操作已记录在 {log} 中。",
    "ALBEDO OVERRIDE - {n} blocked asset(s) re-running with the check "
    "in warn-only mode.":
        "ALBEDO OVERRIDE —— {n} 个被阻止的资产正以「仅警告」模式重新执行。",
    "ALBEDO OVERRIDE declined - nothing was written.":
        "ALBEDO OVERRIDE 已拒绝 —— 未写入任何文件。",

    # ---------------- assemble: build an MRO from separate maps ------------- #
    "assemble MRO": "新建 MRO",
    "output exists": "输出已存在",
    "already assembled": "已新建过",
    "preview": "预览",
    "Roughness": "粗糙度",
    "AO": "AO",
    "Normal": "法线",
    "Builds a new MRO from separate maps (sources are not modified):":
        "将用这些分离的单通道贴图新建一张 MRO（源文件不会被修改）：",
    "default {v}": "默认值 {v}",
    "(copy of {src})": "（复制自 {src}）",
    "not used: {f}": "未使用：{f}",
    "{f} exists - it is backed up before it is replaced.":
        "{f} 已存在 —— 覆盖前会先备份。",
    "BUILT {name}": "已新建 {name}",
    "  COPY {name} - {what}": "  复制 {name} —— {what}",
    "copied": "已复制",
    "unchanged": "内容相同，未改动",
    "replaced": "已覆盖",
    "replaced (backed up)": "已覆盖（已备份）",
    "already named": "文件名已经正确",
    "  no source map for {ch} - used the default":
        "  没有 {ch} 的源贴图 —— 用了默认值",
    "no source map for {ch} - used the default":
        "没有 {ch} 的源贴图 —— 用了默认值",
    "(dry run - nothing written)": "（试运行 —— 未写入任何文件）",
    "--sweep needs an existing MRO and specular map.":
        "--sweep 需要一张已有的 MRO 和高光贴图。",
    "{n} new MRO map(s) will be BUILT from the separate channel "
    "maps. Existing outputs are {backup}. The source files are "
    "not modified.{extra}\n\nProceed?":
        "将用分离的单通道贴图新建 {n} 张 MRO。已存在的输出{backup}。"
        "源文件不会被修改。{extra}\n\n继续吗？",
    "{b} new MRO map(s) built and {p} existing MRO map(s) "
    "REPLACED in place. Existing outputs are {backup}.{extra}"
    "\n\nProceed?":
        "将新建 {b} 张 MRO，并就地覆盖 {p} 张已有的 MRO。已存在的输出{backup}。"
        "{extra}\n\n继续吗？",

    # ---------------- the two pages (Pack / Build) ---------------- #
    # Tab labels are one word each: the tab strip is narrow and the step
    # headings underneath already say what the page does.
    "Pack": "打包",
    "Build": "新建",
    "Build MRO": "新建 MRO",
    "both pages": "两页共用",
    "Channel maps": "单通道贴图",
    "Output": "输出",
    "Specular  (optional)": "高光（可选）",
    "BaseColor  (optional)": "BaseColor（可选）",
    "Normal  (optional)": "法线（可选）",
    "written to G  -  no map here = {v}": "写入 G 通道 —— 此处为空则用 {v}",
    "written to B  -  no map here = {v}": "写入 B 通道 —— 此处为空则用 {v}",
    "packed into R  -  no map here = {v}": "打包进 R 通道 —— 此处为空则用 {v}",
    "no map  -  using {v}": "没有贴图 —— 使用 {v}",
    "source": "源贴图",
    "copied to {what}": "字节复制为 {what}",
    "none  -  no {what} is written": "无 —— 不写出 {what}",
    "{kind} set to {name}": "{kind} 已设为 {name}",
    "Roughness  (G)": "粗糙度（G）",
    "Packed R  (metal+spec)": "打包后的 R（金属度+高光）",
    "AO  (B)": "AO（B）",
    "build": "新建",
    "the source maps are not modified": "源贴图不会被修改",
    "no source map for {ch} - the default was used":
        "没有 {ch} 的源贴图 —— 已使用默认值",
    "Nothing to build on this page. A build needs a roughness or an AO map - "
    "the Pack page is the one that needs an MRO map, a spec and a metallic.":
        "这一页没有可新建的资产。新建需要一张粗糙度或 AO 贴图；"
        "「打包」页要的才是 MRO、高光与金属度。",
}
