---
name: static-html-bundle
description: 将本地 HTML 页面（含多张图片、外部
  iframe、子页面）打包成完全自包含的离线单文件（双击即开，无需本地服务器）。当用户要求"打包成单文件 / 离线版 / 不依赖服务器 / 双击打开 /
  发给别人用"时使用。典型场景：设计稿/分镜/资产参考页等多图 HTML，内嵌图片可达 100+ 张。
description_zh: 打包离线 HTML
description_en: Bundle HTML offline
agent_created: true
---

# static-html-bundle

把一个依赖本地图片和子页面的 HTML 项目，合并成**单文件**——双击直接打开、拷到 U 盘能用、不需要任何本地服务器。

## When to use

- 多图 HTML（设计稿 / 资产参考 / 分镜 / 看板），含几十到几百张图
- 通过 `<iframe src="...">` 引用同目录的子页面（review 页面、对比页等）
- 用户的原话：打包成单文件 / 离线版 / 不要服务器 / 双击打开 / 发给别人看 / 我找不到文件

## When NOT to use

- 单文件简单 HTML（无图无 iframe）→ 直接用
- 需要长期维护的内部项目 → 保留原结构，不必打包
- 包含 CDN 资源 → 可以打包但会失去 CDN 加速
- 含需要服务端 API 的功能（fetch / localStorage on data: origin 会受限制）

## Steps

### 1. 规划压缩参数（按用途）
- 设计稿/参考/招牌：宽 1024, JPEG q80（保留细节）
- 分镜板图/大面积展示：宽 900, JPEG q76（控制体积）
- 全部用 JPEG 输出（PNG 太占体积）

### 2. 准备 Python 环境（Pillow）
```bash
# 受管 Python venv 隔离原则
"C:/Users/hongczhu/.workbuddy/binaries/python/versions/3.13.12/python.exe" -m venv "C:/Users/hongczhu/.workbuddy/binaries/python/envs/default"
"C:/Users/hongczhu/.workbuddy/binaries/python/envs/default/Scripts/pip.exe" install pillow
```

### 3. 图片处理 + base64 内嵌
- 用 PIL 读取 → 按上表参数缩放/重编码
- 每张图变成 `data:image/jpeg;base64,....` 字符串
- 用 dict 缓存（`{rel_path: data_uri}`），全文 str.replace 替换

### 4. 处理子页面（关键陷阱）
**陷阱 1：iframe data URL 尺寸上限**
- 不要把子页 base64 后塞进 `<iframe src="data:text/html;base64,...">`
- 浏览器对 iframe data URL 有上限（Chrome 约 2MB 起开始出问题），子页 5MB+ 会整个 iframe 加载失败 → tab 空白
- 修复：**直接合并进主文档**，不用 iframe

**陷阱 2：CSS 命名空间**
- 两个页面的 CSS 会有同名 class（`.card` `.tag` `.views` 等），合并后会全局冲突
- 修复：用 CSS 命名空间前缀器，给每个子页的所有选择器加 `#sr` / `#st` 前缀
- 简版实现：处理 `@media` 递归、`@keyframes`/`@font-face` 跳过、`body` 选择器映射为命名空间根

**陷阱 3：id 与 JS 函数冲突**
- 两个 lightbox/弹窗都用 `id="lb"`、函数 `openLb/closeLb` → 合并后第二个覆盖第一个
- 修复：id 改名 `lb → sr-lb`、JS 函数改名 `openLb → srOpenLb`，所有引用同步替换

**陷阱 4：脚本被重复注入**
- 从 `<body>` 提取内容时会把里面的 `<script>` 一起包进去
- 如果再在尾部单独注入一次脚本 → 脚本执行两遍 → JS 生成的图片/卡片全部翻倍
- 修复：body 提取后先 `re.sub` 剔除 `<script>...</script>`，再单独追加一次

### 5. 合并与写入
- 主文件图片直接 str.replace 为 data URI
- 子页生成内容块（`<div id="sr"><style>...</style>...body...</div><script>...</script>`）替换主文件里的 iframe 行
- 写入新文件（**不要覆盖原文件**，如 `xxx_standalone.html`）

### 6. 验证清单
```python
# 0 iframe 残留
main.count('<iframe') == 0
# 0 相对路径残留
sum(main.count(p) for p in ['./img/', 'assets/', 'images/']) == 0
# data:image 数量 = 期望唯一图数 + 重复引用数（JS 模板/重复 src）
# 命名空间选择器存在
main.count('#sr .') > 0 and main.count('#st .') > 0
# 函数定义各 1 次
main.count('function srOpenLb') == 1
main.count('function stOpenLb') == 1
# HTML 结构平衡
HTMLParser 跑完 stack == []
```

## Pitfalls

1. **iframe data URL 尺寸上限** —— 这是最容易踩的坑。店铺 review 页 31 张图 base64 后 6MB 超出 Chrome iframe 限制，tab 全挂。**不要用 iframe 方案**
2. **PIL 必须在受管 venv** —— 系统 python 缺 pillow，受管 venv 隔离安装
3. **base64 路径里如果有特殊字符（如中文 `_ref_6_tin棚_staircase.jpg`）** —— Python 处理 OK，但要注意编码一致性（全程 utf-8）
4. **重复注入脚本** —— 提取 body 时连带 script 一起拿走，造成顶层生成代码跑两遍（图/卡片翻倍）。必剔除
5. **display:none 不阻止脚本执行** —— 合并后子页脚本在 tab 隐藏态也跑（不阻塞加载），gallery 正常构建
6. **main 文件可能定义全局 `figure`/`img` 样式** —— 合并后会作用于子页内容（无 iframe 隔离）。多数情况无害
7. **`<meta/>` / `<img/>` 自闭合标签** —— Python `html.parser` 报假性 mismatch（unclosed=[] 即为真平衡），不影响浏览器渲染
8. **CDN 引用** —— 离线版会失去 CDN 加速；如字体/JS 库走 CDN 需评估

## Verification

跑完后必查：
- `iframes left: 0`（已彻底去掉 iframe）
- `residual paths: 0`（所有相对路径都替换完）
- `data:image count` 与唯一图数 + 重复引用对得上
- 函数定义各 1 次、id 唯一
- HTMLParser unclosed 列表为空（结构平衡）
- 文件大小（参考：100 张图+2 子页 ≈ 20-30MB）

## Reference

- 完整实现参考：`scripts/bundle.py`（带注释的合并脚本模板）
- 关键技巧：CSS 命名空间前缀器 + body 剔除 script + 递归处理 @media
