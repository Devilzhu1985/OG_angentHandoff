# -*- coding: utf-8 -*-
"""Chinese text for Mesh Importer, on top of mro_packer's t() machinery.

English is the key, so a missing entry shows readable English rather than a
symbol. _t_mesh_lang.py fails if a t("...") in the GUI has no entry here, or if
an entry's {placeholders} differ from its key.

ZH covers the window. LINES covers messages built outside it, in mesh_import,
gltf_to_fbx and inside the editor: those stay English at the source (the editor
log has to be greppable) and are translated only when shown. Asset paths and
names are never translated.
"""
import re

import mro_packer as mp

ZH = {
    # ---- project bar ---- #
    "Unreal project": "Unreal 项目",
    "Browse...": "浏览...",
    "Refresh": "刷新",
    "Language": "语言",
    "editor: looking...": "编辑器：查找中...",
    "editor: open - {name}": "编辑器：已打开 - {name}",
    "editor: not found (headless import would be used)": "编辑器：未找到（将用后台方式导入）",
    "editor: no project found - Browse to the .uproject": "编辑器：未找到项目，请点「浏览」选 .uproject",
    "editor: {detail}": "编辑器：{detail}",
    # ---- cards ---- #
    "1. What to import  (or drop here)": "1. 导入内容（可拖入）",
    "Folder...": "文件夹...",
    "Zip/Mesh...": "Zip/模型...",
    "Clear": "清空",
    "Scan": "扫描",
    "2. Where it goes": "2. 导入位置",
    "Root": "根目录",
    "Category": "分类",
    "New...": "新建...",
    "per-set folder": "每套一个文件夹",
    "Folders": "文件夹",
    "Naming": "命名",
    "mesh": "模型",
    "tex": "贴图",
    "MI": "MI",
    "type": "类型",
    "no.": "编号",
    "packed": "打包图",
    "colour": "颜色",
    "(root - no category)": "（根目录 - 无分类）",
    "3. Material": "3. 材质",
    "Remember": "记住",
    "make MIs": "生成 MI",
    "assign to slots": "挂到材质槽",
    "Nanite": "Nanite",
    "combine": "合并",
    "collision": "碰撞",
    "lightmap UVs": "光照贴图 UV",
    "p4 add": "p4 add",
    "scale": "缩放",
    "4. Sets": "4. 资产列表",
    "tick the ones to import": "勾选要导入的项",
    "All": "全选",
    "None": "全不选",
    "source": "来源",
    "mesh  (SM_)": "模型 (SM_)",
    "textures": "贴图",
    "instance": "材质实例",
    "maps": "贴图项",
    "state": "状态",
    "rename": "改名",
    "Apply": "应用",
    "Reset names": "恢复命名",
    "Dry run": "预演",
    "Import into Unreal": "导入 Unreal",
    "Open staging": "打开暂存目录",
    # ---- table ---- #
    "convert": "转换",
    "copy": "复制",
    "scale to 4K": "缩到 4K",
    "no texture set matched": "没有匹配的贴图",
    "{sel} of {total} ticked  -  {meshes} mesh(es), {sets} texture set(s)":
        "已选 {sel} / {total}  -  {meshes} 个模型，{sets} 套贴图",
    # ---- status ---- #
    "Ready": "就绪",
    "Scanning...": "扫描中...",
    "Scanned.": "扫描完成。",
    "Scan failed.": "扫描失败。",
    "Preparing files...": "准备文件中...",
    "Files staged.": "文件已就绪。",
    "Prepare failed.": "准备失败。",
    "Fix the problems above, then try again.": "请先解决上面的问题再试。",
    "Previewing...": "预演中...",
    "Importing...": "导入中...",
    "Preview done.": "预演完成。",
    "Import done.": "导入完成。",
    "Import failed.": "导入失败。",
    # ---- log ---- #
    "=== scan ===": "=== 扫描 ===",
    "=== prepare ===": "=== 准备 ===",
    "=== preview ===": "=== 预演 ===",
    "=== IMPORT ===": "=== 导入 ===",
    "project: {path}": "项目：{path}",
    "editor scan failed: {err}": "查找编辑器失败：{err}",
    "remembered parent: {path}": "已记住父材质：{path}",
    "skipped: {why}": "已跳过：{why}",
    "found {meshes} mesh(es), {sets} texture set(s)": "找到 {meshes} 个模型，{sets} 套贴图",
    "manifest: {path}": "清单：{path}",
    "{n} asset(s) written. Nothing was submitted.": "已写入 {n} 个资产。没有提交任何内容。",
    "p4: the editor marked {n} new file(s) for add - undoing (files kept)":
        "p4：编辑器把 {n} 个新文件标记为 add，正在撤销（文件保留）",
    "! p4 revert failed: {err}": "! p4 撤销失败：{err}",
    "! still marked for add: {files}": "! 仍标记为 add：{files}",
    "p4: {n} file(s) left untracked on disk - add them yourself when you're ready":
        "p4：{n} 个文件保留在磁盘上且未加入 P4，需要时请自行添加",
    "p4: new files are marked for add (the \"p4 add\" box is ticked). Nothing was submitted.":
        "p4：新文件已标记为 add（已勾选「p4 add」）。没有提交任何内容。",
    # ---- dialogs ---- #
    "Pick the .uproject": "选择 .uproject",
    "Unreal project file": "Unreal 项目文件",
    "New category folder under\n{root}": "在此目录下新建分类文件夹：\n{root}",
    "'{name}' is not a usable folder name.": "「{name}」不能用作文件夹名。",
    "Asset root (inside Content)": "资产根目录（在 Content 内）",
    "Pick a folder inside the project's Content.": "请选择项目 Content 内的文件夹。",
    "Give a /Game/... path to a material or material instance.":
        "请填写材质或材质实例的 /Game/... 路径。",
    "Folder with meshes and textures": "包含模型和贴图的文件夹",
    "Zip or mesh file": "Zip 或模型文件",
    "Other (needs Blender)": "其他（需要 Blender）",
    "via Blender": "经 Blender",
    "= mesh": "= 模型名",
    "up": "向上",
    "{axis}-up": "{axis} 轴向上",
    "Meshes and zips": "模型和压缩包",
    "Nothing scanned yet.": "还没有扫描内容。",
    "Asset root: {why}": "资产根目录：{why}",
    "Set your Unreal project first (top bar).": "请先设置 Unreal 项目（顶部）。",
    "Add a folder or zip first.": "请先添加文件夹或 zip。",
    "Tick at least one row in the list.": "请在列表中至少勾选一行。",
    "Fix this row first:\n\n{why}": "请先修正这一行：\n\n{why}",
    "new files are marked for add": "新文件标记为 add",
    "new files stay out of Perforce": "新文件不加入 Perforce",
    "Import into {project}\n\n{lines}\n\nExisting assets are checked out before being replaced, "
    "{add}.\nNothing is submitted.":
        "导入到 {project}\n\n{lines}\n\n已有资产会先 checkout 再替换，{add}。\n不会提交任何内容。",
    "Unreal Editor is open on this project but isn't answering right now. "
    "Wait a moment, press Refresh, then import again.":
        "编辑器已打开此项目，但暂时没有响应。请稍等，点「刷新」后再导入。",
    # ---- checks ---- #
    "the root must be a /Game/... folder": "根目录必须是 /Game/... 文件夹",
    "must be under {roots}": "必须在 {roots} 之下",
    "folder names must be plain (letters, digits, _ -)": "文件夹名只能用字母、数字、_ 和 -",
    "'{name}' is a content folder, not a category": "「{name}」是内容文件夹，不是分类",
    "'{name}' is not a usable category name": "「{name}」不能用作分类名",
}

_R = re.compile
LINES = [
    (_R(r"^(.+): no mesh name matches '(.*)'$"), r"\1：没有名字匹配「\2」的模型"),
    (_R(r"^(.+): no mesh to match it to$"), r"\1：没有可配对的模型"),
    (_R(r"^(.+): needs Blender to read (\.\w+) files - install Blender, or point the tool at blender\.exe$"),
     r"\1：读取 \2 需要 Blender，请安装 Blender"),
    (_R(r"^(.+): ([\d.]+) GB is too large to convert - export a lighter version$"),
     r"\1：\2 GB 太大无法转换，请导出精简版本"),
    (_R(r"^(.+): Blender took over (\d+) minutes - is the file very large\?$"),
     r"\1：Blender 转换超过 \2 分钟，文件可能太大"),
    (_R(r"^(.+): Blender couldn't read it - (.+)$"), r"\1：Blender 无法读取 - \2"),
    (_R(r"^(.+): 3ds Max scene - export FBX from Max$"), r"\1：3ds Max 场景文件，请从 Max 导出 FBX"),
    (_R(r"^(.+): Maya scene - export FBX from Maya$"), r"\1：Maya 场景文件，请从 Maya 导出 FBX"),
    (_R(r"^(.+): Cinema 4D scene - export FBX from C4D$"), r"\1：C4D 场景文件，请从 C4D 导出 FBX"),
    (_R(r"^(.+): ZBrush (tool|project) - export FBX or OBJ$"), r"\1：ZBrush 文件，请导出 FBX 或 OBJ"),
    (_R(r"^(.+): not a folder, zip or supported mesh file$"), r"\1：不是文件夹、zip 或支持的模型文件"),
    (_R(r"^no mesh file found in (.+)$"), r"在 \1 中没有找到模型文件"),
    (_R(r"^OBJ: Y-up assumed - if it lies on its side, set up = Z; 1 unit = 1 cm$"),
     "OBJ：默认 Y 轴向上，若导入后侧躺，请把「向上」改为 Z；1 单位 = 1 厘米"),
    (_R(r"^read by Blender \((\d+) mesh\(es\), (\d+) triangles\)$"), r"由 Blender 读取（\1 个模型，\2 面）"),
    (_R(r"^removed (.+) \(made by the importer, not wanted\)$"), r"已删除 \1（导入器自动生成，不需要）"),
    (_R(r"^(.+): same mesh as (.+) - used that one$"), r"\1：与 \2 是同一模型，已使用后者"),
    (_R(r"^(.+): not a folder, zip, FBX, glTF or GLB$"), r"\1：不是文件夹、zip、FBX、glTF 或 GLB"),
    (_R(r"^(.+): unsafe path in zip$"), r"\1：zip 内路径不安全"),
    (_R(r"^(.+): no mesh or image files inside$"), r"\1：里面没有模型或图片"),
    (_R(r"^no colour map$"), "缺颜色图"),
    (_R(r"^no normal map$"), "缺法线图"),
    (_R(r"^no texture set matched this mesh$"), "没有贴图配到这个模型"),
    (_R(r"^mesh only - no MI will be made$"), "只有模型，不生成 MI"),
    (_R(r"^no textures in this file$"), "文件里没有贴图"),
    (_R(r"^mesh name must start with SM_$"), "模型名必须以 SM_ 开头"),
    (_R(r"^no mesh folder$"), "没有模型文件夹"),
    (_R(r"^(.+): texture base must start with T_$"), r"\1：贴图名必须以 T_ 开头"),
    (_R(r"^(.+): MI name must start with MI_$"), r"\1：MI 名必须以 MI_ 开头"),
    (_R(r"^(.+): (\d+) triangles - over the (\d+) cap$"), r"\1：\2 面，超过 \3 面上限"),
    (_R(r"^(.+) has (\d+) triangles - over the (\d+) cap$"), r"\1 有 \2 面，超过 \3 面上限"),
    (_R(r"^(.+) is (\d+)x(\d+) - over the 4K limit$"), r"\1 为 \2x\3，超过 4K 上限"),
    (_R(r"^(.+): (\w+) is (\d+)x(\d+), over the (\d+) limit - not importing$"),
     r"\1：\2 为 \3x\4，超过 \5 上限，不导入"),
    (_R(r"^normal green: tangents say OpenGL, flipped for UE$"), "法线绿通道：切线显示为 OpenGL，已为 UE 翻转"),
    (_R(r"^normal green: tangents say DirectX, left as is$"), "法线绿通道：切线显示为 DirectX，保持不变"),
    (_R(r"^normal green: no tangents, assumed OpenGL, flipped for UE$"),
     "法线绿通道：没有切线，按 OpenGL 处理并翻转"),
    (_R(r"^metallicFactor 0: blue of the ORM ignored, not metal$"), "metallicFactor 为 0：忽略 ORM 蓝通道，非金属"),
    (_R(r"^no metallic / roughness map - Surface map left at the parent's default$"),
     "没有金属/粗糙度图，Surface map 使用父材质默认值"),
    (_R(r"^(.+) -> (.+)  \((.*)\)$"), r"\1 -> \2 (\3)"),
    (_R(r"^would create (.+)$"), r"将创建 \1"),
    (_R(r"^would replace (.+)$"), r"将替换 \1"),
    (_R(r"^created (.+)$"), r"已创建 \1"),
    (_R(r"^replaced (.+)$"), r"已替换 \1"),
    (_R(r"^saved (.+)$"), r"已保存 \1"),
    (_R(r"^would assign (\d+) instance\(s\) to (.+)$"), r"将把 \1 个材质实例挂到 \2"),
    (_R(r"^assigned (\d+) instance\(s\) to (.+)$"), r"已把 \1 个材质实例挂到 \2"),
    (_R(r"^done - (\d+) asset\(s\), (\d+) error\(s\)$"), r"完成 - \1 个资产，\2 个错误"),
    (_R(r"^auto p4 add: off for this run \(was on\)$"), "自动 p4 add：本次已关闭（原为开启）"),
    (_R(r"^auto p4 add: restored$"), "自动 p4 add：已恢复"),
    (_R(r"^!! the editor marked (\d+) file\(s\) for add anyway.*$"), r"!! 编辑器仍把 \1 个文件标记为 add"),
    (_R(r"^nothing to do$"), "没有要处理的内容"),
    (_R(r"^profile expects height in colour alpha, but the colour map has no alpha$"),
     "按此格式高度应在颜色图 Alpha 通道，但颜色图没有 Alpha"),
    (_R(r"^planned _H but no height data found - skipped$"), "没有高度数据，已跳过 _H"),
]


def tr_line(text):
    """A message from outside the GUI, in the active language."""
    if mp.get_lang() != "zh" or not text:
        return text
    body = text.lstrip(" ")
    pad = text[:len(text) - len(body)]
    for rx, repl in LINES:
        if rx.match(body):
            return pad + rx.sub(repl, body)
    return text


def install():
    mp.TRANSLATIONS.setdefault("zh", {}).update(ZH)
