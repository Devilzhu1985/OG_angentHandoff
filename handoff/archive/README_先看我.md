# OG2 / IMMO 交接包 — 2026-11-30

给另一台电脑 / 新会话接续用。先读 `交接文档/OG2_IMMO_完整交接_2026-11-30.md`，
里面第 13 节就是这套 skills 的索引、工作流程、铁律和崩溃记录。

## 里面有什么

| 目录 | 内容 | 放到哪里 |
|---|---|---|
| `交接文档/` | 完整交接 md（13 节）+ 11-29 的历史版本 | 随便放，能打开就行 |
| `skills/` | 9 个用户级 WorkBuddy skill（SKILL.md、references/、scripts/、board/、templates/、docs/、_libs/） | 整个 `skills/` 目录覆盖到新机器的 `~/.workbuddy/skills/`（Windows 上是 `C:\Users\<你>\.workbuddy\skills\`） |
| `workspace-scripts/` | 本次会话在 `WorkBuddy/2026-11-27-15-49-28` 下写的所有工作流脚本、job 配置、探针输出、A/B 报告（不含 PNG 图片和日志） | 当作参考留着即可；`handoff/` 里是重建 120fps render graph 的那套脚本，可复用 |

## 解压之后要做的事

1. 拷 `skills/` 到新机器的 `~/.workbuddy/skills/`。
2. **重新核对 P4**：skill 文档里写死的 server / client 是旧值，一律以 `p4 info`
   和 `Saved/Config/WindowsEditor/SourceControlSettings.ini` 为准。
3. 确认 `IMMO_Client.uproject` 里 `MovieRenderPipeline` / `PythonScriptPlugin` /
   `EditorScriptingUtilities` 已启用，`DefaultEngine.ini` 的 `bRemoteExecution=True`。
4. 确认 toolbuild python venv（3.12 + numpy / Pillow / tkinter）和
   MRO Packer / Texture Converter / Mesh Importer 三个工具在；缺就按各 skill 的
   `INSTALL.txt` / `PICKUP.md` 重建。
5. `og-mesh-decal/_libs/` 是随包带的 cv2 等 Windows 二进制依赖（体积主要来自这里）；
   如果新机器 Python 版本不是 3.12，改用 pip 重装即可，不要硬拷这些 .pyd。

## 注意

- 源码里有些硬编码的本机路径（例如 `D:\OG2\MMO\UE5\IMMO_Client`、
  `C:/Users/hongczhu/...`），换机器后要按交接文档 §1.2 重映射。
- 包里**不含**任何凭证、token、P4 密码。
- 沙盒资产（`/Game/Developers/hongczhu/...` 的 .uasset）和渲染输出（MP4 / PNG 序列）
  不在这个包里，它们是 UE 项目文件和磁盘上的大文件，要单独拷。
