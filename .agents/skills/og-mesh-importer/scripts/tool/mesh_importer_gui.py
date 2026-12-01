"""Mesh Importer - GUI for dropping meshes + textures into Unreal.

Give it a folder or a zip holding FBX, glTF or GLB files and their texture
maps. It pairs
them up, names them the way the project already does (SM_ / T_ / MI_), packs
foreign sets (ORM / MRA / RMA) into a single packed map, then imports into the
editor you already have open and hangs material instances off the mesh.

Everything that touches pixels lives in mesh_import (and through it,
texture_convert and mro_packer); everything that touches Unreal lives in
ue_import_mesh, run inside the editor through ue_bridge. This file is the UI.
"""
import json
import os
import queue
import sys
import threading
import time
from tkinter import filedialog, messagebox, ttk
import tkinter as tk

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import mro_packer as mp               # noqa: E402  theme + UI scale
import mesh_i18n                      # noqa: E402
import mesh_formats as mf             # noqa: E402
import mesh_import as mi              # noqa: E402
import ue_bridge                      # noqa: E402
import project_config as pc           # noqa: E402

mesh_i18n.install()
t = mp.t
tr_line = mesh_i18n.tr_line

APP_NAME = "Mesh Importer"
APP_VERSION = "1.0.6"

if mp._HAVE_DND:
    from tkinterdnd2 import DND_FILES, TkinterDnD      # noqa: E402


def _bundled(name):
    base = getattr(sys, "_MEIPASS", HERE)
    return os.path.join(base, name)


IMPORT_MODULE = _bundled("ue_import_mesh.py")

DEFAULT_ROOT = "/Game/OG2/IMMOArts/Environments/Props/KWC"
OLD_DEFAULT_ROOT = "/Game/OG2/IMMOArts/Environments/Props/Common"
# Folders inside a root that hold assets by kind. They are where Mesh /
# Textures / MI land, not categories: offering them made Common/Mesh/Mesh.
STRUCTURAL = {"bp", "mi", "mesh", "meshes", "material", "materials", "texture",
              "textures", "prefabs"}
NO_CATEGORY = "(root - no category)"
ROOT_PRESETS = [
    DEFAULT_ROOT,
    "/Game/OG2/IMMOArts/Environments/Props/Common",
    "/Game/OG2/IMMOArts/Environments/Prop/Common",
    "/Game/OG2/IMMOArts/Environments/Building/Common",
    "/Game/OG2/IMMOArts/Environments/Building/HK",
]
# TA change 258450..258748 (Nov 2026) deleted Props/MT_Props_SimpleVariation; its
# referencers went to GenericShaders/MT_Props_MS (same chain -> M_Variation_Simple,
# same parameters, not virtual-textured). M_VT_Simple is left out: its textures were
# switched to VT streaming and this tool does not enable VT.
_GS = "/Game/OG2/IMMOArts/Materials/03_MaterialTemplates/GenericShaders/"
DEFAULT_MI_PARENT = _GS + "MT_Props_MS"
MI_PARENT_PRESETS = [
    DEFAULT_MI_PARENT,
    "/Game/OG2/IMMOArts/Materials/02_MasterMaterials/M_Variation_Simple",
    _GS + "MT_Props_Simple_Mask",
    _GS + "MT_Props_SimpleVariation_Mask",
]
# Saved parents that no longer exist -> where they went ("" = gone, drop it).
_OLD_T = "/Game/OG2/IMMOArts/Materials/03_MaterialTemplates/"
MOVED_PARENTS = {}
for _d in ("Props/", "Base/GenericShaders/", "GenericShaders/"):
    MOVED_PARENTS[_OLD_T + _d + "MT_Props_SimpleVariation"] = DEFAULT_MI_PARENT
    MOVED_PARENTS[_OLD_T + _d + "MT_Props_Simple_01"] = ""
    if _d != "GenericShaders/":
        for _n in ("MT_Props_Simple_Mask", "MT_Props_SimpleVariation_Mask",
                   "MT_Props_SimpleVariation_SS", "MT_Props_SimpleEmissive_01"):
            MOVED_PARENTS[_OLD_T + _d + _n] = _GS + _n
PACKED_SUFFIXES = ["_SRO", "_MRO"]
# Set on every new instance - same value Texture Converter uses. A parent that
# does not have the parameter is reported, not failed.
MI_SCALARS = {"MetalnessThreshold": 0.2}
ALLOWED_ROOTS = ("/Game/OG2/IMMOArts/", "/Game/Developers/")

CHECK_ON, CHECK_OFF = "\u2611", "\u2610"
MESH_EXTS = tuple(e.lstrip(".") for e in mf.ALL)

T = mp.THEME
# mro_packer's theme keys, under the names this file uses.
C = dict(bg=T["bg"], card=T["surface"], entry=T["surface"], fg=T["text"],
         faint=T["faint"], accent=T["accent"], good=T["ok"], bad=T["err"],
         warn=T["warn"],
         # Field labels and hints. THEME "faint" (#8b93a1) is 3:1 on white -
         # fine for a placeholder, too light for labels, worst on CJK strokes.
         # "muted" (#5d6673) is 5.9:1.
         label=T["muted"], header=T["sunken"], line=T["border"])


# --------------------------------------------------------------------------- #
#  Prefs
# --------------------------------------------------------------------------- #
def _prefs_file():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    d = os.path.join(base, "MeshImporter")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "prefs.json")


DEFAULT_STAGING = os.path.join(os.environ.get("LOCALAPPDATA") or
                               os.path.expanduser("~"), "MeshImporter", "staging")

PREFS_VERSION = 3
PREF_DEFAULTS = dict(
    prefs_version=PREFS_VERSION, lang="auto",
    staging=DEFAULT_STAGING, root=DEFAULT_ROOT, roots=list(ROOT_PRESETS),
    category="", mesh_dir="Mesh", tex_dir="Textures", mi_dir="MI",
    type_token="Props", number="01", per_set=False,
    mi_parent=DEFAULT_MI_PARENT, mi_parents=list(MI_PARENT_PRESETS),
    packed_suffix="_SRO", color_suffix="D", nanite=True, combine=True,
    collision=False, lightmap=False, scale_field=1.0, assign=True, make_mi=True,
    add_to_p4=False, scale=mp.DEFAULT_UI_SCALE, geometry="",
    uproject="", engine_root="", blender="")


def load_prefs():
    p = dict(PREF_DEFAULTS)
    try:
        with open(_prefs_file(), encoding="utf-8") as f:
            d = json.load(f)
    except Exception:
        return p
    version = d.get("prefs_version", 1)
    for k, v in d.items():
        if k in ("roots", "mi_parents"):
            if isinstance(v, list):
                p[k] = [str(x) for x in v][:40]
        elif k in p and isinstance(v, type(p[k])):
            p[k] = v
    if version < PREFS_VERSION:
        migrate_prefs(p)
    return p


def migrate_prefs(p):
    """Saved prefs win over defaults, so a new default needs moving by hand.
    A root the user picked for themselves is left alone."""
    if p["root"] == OLD_DEFAULT_ROOT:
        p["root"] = DEFAULT_ROOT
    if p["category"].lower() in STRUCTURAL or p["category"] == NO_CATEGORY:
        p["category"] = ""
    p["roots"] = list(dict.fromkeys([DEFAULT_ROOT] + p["roots"]))
    if "meshgui_" in p["staging"]:     # a test run wrote its temp folder here
        p["staging"] = DEFAULT_STAGING
    p["mi_parent"] = moved_parent(p["mi_parent"]) or DEFAULT_MI_PARENT
    p["mi_parents"] = [x for x in dict.fromkeys(
        [DEFAULT_MI_PARENT] + [moved_parent(x) for x in p["mi_parents"]]) if x]
    p["prefs_version"] = PREFS_VERSION


def moved_parent(path):
    """A parent path as it is now: moved templates follow their new home,
    deleted ones come back "" (the caller drops them)."""
    key = (path or "").split(".")[0].rstrip("/")
    return MOVED_PARENTS.get(key, path)


def save_prefs(p):
    try:
        with open(_prefs_file(), "w", encoding="utf-8") as f:
            json.dump(p, f, indent=2)
    except Exception:
        pass


# --------------------------------------------------------------------------- #
#  App
# --------------------------------------------------------------------------- #
class App:
    def __init__(self, root, prefs=None, persist=True):
        self.root = root
        self.prefs = prefs or load_prefs()
        self.persist = persist
        self.q = queue.Queue()
        self.busy = False
        self.project = None
        self.editor = None
        self.sets = []
        self.sources = []
        self.manifest_path = None
        self.last_summary = None
        self._pending_import = None
        self.rows = {}                # iid -> (MeshSet, TexSet or None)
        self._log_lines = []          # raw (text, tag), so a language change redraws them
        self._editor_state = ("looking", "")
        self._projects = {}
        self._new_cats = set()
        root.title("%s  v%s" % (APP_NAME, APP_VERSION))
        root.geometry(self.prefs.get("geometry") or "1180x860")
        root.minsize(900, 640)
        try:
            root.configure(bg=C.get("bg", "#f5f5f5"))
        except Exception:
            pass
        mp.set_lang(mp.resolve_lang(self.prefs.get("lang", "auto")))
        self.fs = mp.apply_ui_scale(root, self.prefs.get("scale") or mp.DEFAULT_UI_SCALE)
        self._styles()
        self._vars()
        self._build()
        self._after_build()
        root.protocol("WM_DELETE_WINDOW", self._on_close)
        root.after(120, self._poll)
        root.after(400, lambda: self.detect_projects(auto=True))

    # ------------------------------------------------------------- styles --- #
    def _styles(self):
        # apply_ui_scale returns point sizes, not fonts - build the tuples here.
        s = self.fs
        zh = mp.get_lang() == "zh"
        # Chinese at Latin sizes reads small and its strokes crowd: no "small"
        # size for CJK, the base size everywhere, and real bold for headings.
        face = "Microsoft YaHei UI" if zh else "Segoe UI"
        small = s["base"] if zh else s["small"]
        self.F = {
            "ui": (face, s["base"]),
            "small": (face, small),
            "head": (face, s["heading"], "bold") if zh else ("Segoe UI Semibold", s["heading"]),
            "mono": (face if zh else "Consolas", s["mono"]),
            "table": (face, small),
        }
        f = self.F
        import tkinter.font as tkfont
        st = ttk.Style()
        try:
            st.theme_use("clam")
        except Exception:
            pass
        st.configure(".", background=C["bg"], fieldbackground=C["entry"],
                     foreground=C["fg"], font=f["ui"])
        st.configure("TFrame", background=C["bg"])
        st.configure("Card.TFrame", background=C["card"], relief="flat")
        st.configure("TLabel", background=C["bg"], foreground=C["fg"], font=f["ui"])
        st.configure("Card.TLabel", background=C["card"], foreground=C["fg"], font=f["ui"])
        st.configure("Muted.TLabel", background=C["bg"], foreground=C["label"],
                     font=f["small"])
        st.configure("Card.Muted.TLabel", background=C["card"], foreground=C["label"],
                     font=f["small"])
        st.configure("Head.TLabel", background=C["bg"], foreground=C["fg"],
                     font=f["head"])
        # Tight on purpose: at 1080x750 the old padding pushed the Import button
        # off the bottom of the window. _t_mesh_lang.py measures this.
        st.configure("TButton", font=f["small"], padding=(6, 1), width=-6)
        st.configure("Accent.TButton", font=f["ui"], padding=(12, 2))
        st.configure("Small.TButton", font=f["small"], padding=(4, 1), width=-1)
        # clam draws a 9 px indicator whatever the font: scale it with the text.
        box = max(12, int(tkfont.Font(root=self.root, font=f["ui"]).metrics("ascent") * 0.8))
        for name, bg in (("TCheckbutton", C["bg"]), ("Card.TCheckbutton", C["card"])):
            st.configure(name, background=bg, font=f["ui"], indicatorsize=box,
                         indicatormargin=(0, 0, 4, 0))
            st.map(name, background=[("active", bg)])
        st.configure("TCombobox", font=f["ui"], padding=(3, 0))
        st.configure("TEntry", font=f["ui"], padding=(3, 0))
        line = tkfont.Font(root=self.root, font=f["table"]).metrics("linespace")
        st.configure("Treeview", font=f["table"], rowheight=line + (10 if zh else 8))
        st.configure("Treeview.Heading", font=f["table"], background=C["header"],
                     relief="flat", padding=(4, 3))
        st.map("Treeview.Heading", background=[("active", C["line"])])
        st.configure("TProgressbar", background=C["accent"])

    def _vars(self):
        p = self.prefs
        self.v_staging = tk.StringVar(value=p["staging"])
        self.v_root = tk.StringVar(value=p["root"])
        self.v_category = tk.StringVar(value=p["category"])
        self.v_mesh_dir = tk.StringVar(value=p["mesh_dir"])
        self.v_tex_dir = tk.StringVar(value=p["tex_dir"])
        self.v_mi_dir = tk.StringVar(value=p["mi_dir"])
        self.v_type = tk.StringVar(value=p["type_token"])
        self.v_number = tk.StringVar(value=p["number"])
        self.v_per_set = tk.BooleanVar(value=p["per_set"])
        self.v_mi_parent = tk.StringVar(value=p["mi_parent"])
        self.v_packed = tk.StringVar(value=p["packed_suffix"])
        self.v_color = tk.StringVar(value=p["color_suffix"])
        self.v_nanite = tk.BooleanVar(value=p["nanite"])
        self.v_combine = tk.BooleanVar(value=p["combine"])
        self.v_collision = tk.BooleanVar(value=p["collision"])
        self.v_lightmap = tk.BooleanVar(value=p["lightmap"])
        self.v_scale = tk.StringVar(value=str(p["scale_field"]))
        self.v_assign = tk.BooleanVar(value=p["assign"])
        self.v_mi = tk.BooleanVar(value=p["make_mi"])
        self.v_add = tk.BooleanVar(value=p["add_to_p4"])
        self.v_status = tk.StringVar(value=t("Ready"))
        self.v_lang = tk.StringVar()
        self.v_count = tk.StringVar(value="")
        self.v_proj = tk.StringVar(value="")
        self.v_editor = tk.StringVar()
        self.v_sel_mesh = tk.StringVar(value="")
        self.v_sel_tex = tk.StringVar(value="")
        self.v_sel_mi = tk.StringVar(value="")
        self.v_up = tk.StringVar(value="")

    # -------------------------------------------------------------- build --- #
    def _build(self):
        """Layout, top to bottom:
            project (one line)
            [1. what to import | 2. where it goes]
            3. material (two lines)
            4. sets table   <- takes the spare height
            log
            buttons
        The first build stacked every card full width and the table got zero
        height at 900 px - the one part that matters most was invisible."""
        R = self.root
        R.columnconfigure(0, weight=1)
        self._build_project(R, 0)
        mid = ttk.Frame(R)
        mid.grid(row=1, column=0, sticky="ew", padx=8, pady=(4, 0))
        mid.columnconfigure(0, weight=2, uniform="mid")
        mid.columnconfigure(1, weight=3, uniform="mid")
        self._build_sources(mid, 0, 0)
        self._build_where(mid, 0, 1)
        self._build_material(R, 2)
        self._build_table(R, 3)
        self._build_log(R, 4)
        self._build_bottom(R, 5)
        R.rowconfigure(3, weight=1)
        R.rowconfigure(4, weight=0)
        # the table must never collapse to its header: reserve 3 rows
        try:
            import tkinter.font as tkfont
            line = tkfont.Font(root=R, font=self.F["small"]).metrics("linespace") + 8
            R.rowconfigure(3, minsize=line * 4 + 76)
        except Exception:
            pass

    def _card(self, parent, row, title, column=0, padx=10):
        f = ttk.Frame(parent, style="Card.TFrame", padding=(10, 4))
        if parent is self.root:
            f.grid(row=row, column=column, sticky="nsew", padx=8, pady=(4, 0))
        else:
            f.grid(row=row, column=column, sticky="nsew",
                   padx=(0 if column == 0 else 8, 0))
        f.columnconfigure(1, weight=1)
        if title:
            ttk.Label(f, text=t(title), style="Head.TLabel").grid(
                row=0, column=0, columnspan=6, sticky="w", pady=(0, 4))
        return f

    def _build_project(self, parent, row):
        f = self._card(parent, row, "")
        ttk.Label(f, text=t("Unreal project"), style="Head.TLabel").grid(
            row=0, column=0, sticky="w", padx=(0, 8))
        self.proj_combo = ttk.Combobox(f, textvariable=self.v_proj, width=60)
        self.proj_combo.grid(row=0, column=1, sticky="ew", padx=(0, 6))
        ttk.Button(f, text=t("Browse..."), command=self.browse_project).grid(row=0, column=2)
        ttk.Button(f, text=t("Refresh"), command=lambda: self.detect_projects()).grid(
            row=0, column=3, padx=(6, 0))
        self.editor_lbl = ttk.Label(f, textvariable=self.v_editor, style="Card.Muted.TLabel")
        self.editor_lbl.grid(row=0, column=4, sticky="w", padx=(12, 0))
        self.proj_combo.bind("<<ComboboxSelected>>", self._project_picked)
        ttk.Label(f, text=t("Language"), style="Card.Muted.TLabel").grid(
            row=0, column=5, padx=(12, 4))
        self._lang_order = ("auto", "en", "zh")
        self.lang_combo = ttk.Combobox(f, textvariable=self.v_lang, state="readonly", width=11,
                                       values=[mp.LANG_LABELS[k] for k in self._lang_order])
        self.lang_combo.grid(row=0, column=6)
        self.v_lang.set(mp.LANG_LABELS.get(self.prefs.get("lang", "auto"), mp.LANG_LABELS["auto"]))
        self.lang_combo.bind("<<ComboboxSelected>>", self._lang_picked)

    def _build_sources(self, parent, row, column):
        f = self._card(parent, row, "1. What to import  (or drop here)",
                       column=column, padx=0)
        f.columnconfigure(0, weight=1)
        f.columnconfigure(1, weight=0)
        f.rowconfigure(1, weight=1)
        self.src_list = tk.Listbox(f, height=2, font=self.F["small"],
                                   bg=C["entry"], relief="flat")
        self.src_list.grid(row=1, column=0, columnspan=4, sticky="nsew", pady=(0, 4))
        bar = ttk.Frame(f, style="Card.TFrame")
        bar.grid(row=2, column=0, columnspan=4, sticky="w")
        # explicit widths: ttk buttons otherwise reserve ~11 characters each,
        # and four of them did not fit the left column
        for i, (key, cmd) in enumerate((("Folder...", self._browse_folder),
                                        ("Zip/Mesh...", self._browse_files),
                                        ("Clear", self.clear_sources))):
            ttk.Button(bar, text=t(key), command=cmd, style="Small.TButton").grid(
                row=0, column=i, padx=(0, 4))
        self.btn_scan = ttk.Button(bar, text=t("Scan"), command=self.scan,
                                   style="Small.TButton")
        self.btn_scan.grid(row=0, column=3)
        self._dnd(self.src_list, f)

    def _build_where(self, parent, row, column):
        f = self._card(parent, row, "2. Where it goes", column=column, padx=0)
        f.columnconfigure(1, weight=1)
        ttk.Label(f, text=t("Root"), style="Card.TLabel").grid(row=1, column=0, sticky="w")
        self.root_combo = ttk.Combobox(f, textvariable=self.v_root, width=30)
        self.root_combo.grid(row=1, column=1, columnspan=2, sticky="ew", padx=(6, 6))
        for ev in ("<<ComboboxSelected>>", "<FocusOut>", "<Return>"):
            self.root_combo.bind(ev, lambda e: self.refresh_categories())
        ttk.Button(f, text=t("Browse..."), command=self.browse_root).grid(row=1, column=3)
        ttk.Label(f, text=t("Category"), style="Card.TLabel").grid(row=2, column=0, sticky="w")
        self.cat_combo = ttk.Combobox(f, textvariable=self.v_category, width=20,
                                      values=[t(NO_CATEGORY)])
        self.cat_combo.grid(row=2, column=1, sticky="ew", padx=(6, 6), pady=(3, 0))
        for ev in ("<<ComboboxSelected>>", "<FocusOut>", "<Return>"):
            self.cat_combo.bind(ev, lambda e: self._where_changed())
        ttk.Button(f, text=t("New..."), command=self.new_category).grid(
            row=2, column=2, sticky="w", pady=(3, 0))
        ttk.Checkbutton(f, text=t("per-set folder"), variable=self.v_per_set,
                        style="Card.TCheckbutton", command=self._where_changed).grid(
            row=2, column=3, sticky="w", padx=(6, 0), pady=(3, 0))
        ttk.Label(f, text=t("Folders"), style="Card.TLabel").grid(row=3, column=0, sticky="w")
        sub = ttk.Frame(f, style="Card.TFrame")
        sub.grid(row=3, column=1, columnspan=3, sticky="w", padx=(6, 0), pady=(3, 0))
        for i, (lbl, var, w) in enumerate((("mesh", self.v_mesh_dir, 7),
                                           ("tex", self.v_tex_dir, 9),
                                           ("MI", self.v_mi_dir, 5))):
            ttk.Label(sub, text=t(lbl), style="Card.Muted.TLabel").grid(row=0, column=i * 2,
                                                                      padx=(0, 3))
            e = ttk.Entry(sub, textvariable=var, width=w)
            e.grid(row=0, column=i * 2 + 1, padx=(0, 8))
            e.bind("<FocusOut>", lambda e: self._where_changed())
        ttk.Label(f, text=t("Naming"), style="Card.TLabel").grid(row=4, column=0, sticky="w")
        nm = ttk.Frame(f, style="Card.TFrame")
        nm.grid(row=4, column=1, columnspan=3, sticky="w", padx=(6, 0), pady=(3, 0))
        for i, (lbl, w) in enumerate((
                ("type", ttk.Entry(nm, textvariable=self.v_type, width=8)),
                ("no.", ttk.Entry(nm, textvariable=self.v_number, width=3)),
                ("packed", ttk.Combobox(nm, textvariable=self.v_packed,
                                        values=PACKED_SUFFIXES, width=5)),
                ("colour", ttk.Combobox(nm, textvariable=self.v_color,
                                        values=["D", "C"], width=2)))):
            ttk.Label(nm, text=t(lbl), style="Card.Muted.TLabel").grid(row=0, column=i * 2,
                                                                       padx=(0, 3))
            w.grid(row=0, column=i * 2 + 1, padx=(0, 8))
            w.bind("<FocusOut>", lambda e: self._where_changed())
        self.where_note = ttk.Label(f, text="", style="Card.Muted.TLabel")
        self.where_note.grid(row=0, column=1, columnspan=3, sticky="e", pady=(0, 4))

    def _build_material(self, parent, row):
        f = self._card(parent, row, "")
        ttk.Label(f, text=t("3. Material"), style="Head.TLabel").grid(
            row=0, column=0, sticky="w", padx=(0, 8))
        self.parent_combo = ttk.Combobox(f, textvariable=self.v_mi_parent, width=50)
        self.parent_combo.grid(row=0, column=1, sticky="ew", padx=(0, 6))
        ttk.Button(f, text=t("Remember"), command=self.remember_parent).grid(row=0, column=2)
        opt = ttk.Frame(f, style="Card.TFrame")
        opt.grid(row=1, column=0, columnspan=3, sticky="w", pady=(4, 0))
        c = 0
        for key, var, cmd in (("make MIs", self.v_mi, self._where_changed),
                              ("assign to slots", self.v_assign, None),
                              ("Nanite", self.v_nanite, None),
                              ("combine", self.v_combine, None),
                              ("collision", self.v_collision, None),
                              ("lightmap UVs", self.v_lightmap, None),
                              ("p4 add", self.v_add, None)):
            kw = {"command": cmd} if cmd else {}
            ttk.Checkbutton(opt, text=t(key), variable=var, style="Card.TCheckbutton",
                            **kw).grid(row=0, column=c, padx=(0, 10))
            c += 1
        ttk.Label(opt, text=t("scale"), style="Card.Muted.TLabel").grid(row=0, column=c,
                                                                  padx=(4, 3))
        ttk.Entry(opt, textvariable=self.v_scale, width=4).grid(row=0, column=c + 1)

    def _build_table(self, parent, row):
        f = ttk.Frame(parent, style="Card.TFrame", padding=(10, 4))
        f.grid(row=row, column=0, sticky="nsew", padx=8, pady=(4, 0))
        f.columnconfigure(0, weight=1)
        f.rowconfigure(1, weight=1)
        head = ttk.Frame(f, style="Card.TFrame")
        head.grid(row=0, column=0, columnspan=2, sticky="ew")
        head.columnconfigure(1, weight=1)
        ttk.Label(head, text=t("4. Sets"), style="Head.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(head, textvariable=self.v_count, style="Card.Muted.TLabel").grid(
            row=0, column=1, sticky="w", padx=(12, 0))
        ttk.Label(head, text=t("tick the ones to import"), style="Card.Muted.TLabel").grid(
            row=0, column=2, sticky="e", padx=(0, 8))
        ttk.Button(head, text=t("All"), style="Small.TButton",
                   command=lambda: self.set_all(True)).grid(row=0, column=3, padx=(0, 4))
        ttk.Button(head, text=t("None"), style="Small.TButton",
                   command=lambda: self.set_all(False)).grid(row=0, column=4)
        cols = ("run", "fbx", "mesh", "tex", "inst", "maps", "state")
        self.tree = ttk.Treeview(f, columns=cols, show="headings", selectmode="browse",
                                 height=5)
        # The mesh name is what you check, so it gets the room. Texture and MI
        # names are the same name with another prefix: shown in full in the
        # rename boxes below when a row is selected, and on hover.
        for c, txt, w, anc in (("run", "", 34, "center"), ("fbx", "source", 110, "w"),
                               ("mesh", "mesh  (SM_)", 380, "w"),
                               ("tex", "textures", 105, "w"),
                               ("inst", "instance", 105, "w"),
                               ("maps", "maps", 90, "w"),
                               ("state", "state", 120, "w")):
            self.tree.heading(c, text=t(txt) if txt else "", anchor="w" if anc == "w" else "center")
            self.tree.column(c, width=w, minwidth=34, anchor=anc,
                             stretch=c in ("mesh", "state", "fbx"))
        self.tree.heading("run", text=CHECK_ON, command=self.toggle_all)
        self.tree.tag_configure("off", foreground=C["faint"])
        self.tree.tag_configure("odd", background="#f7f8fa")
        self._tip = None
        self.tree.bind("<Motion>", self._tree_hover)
        self.tree.bind("<Leave>", lambda e: self._hide_tip())
        self.tree.grid(row=1, column=0, sticky="nsew", pady=(4, 0))
        sb = ttk.Scrollbar(f, orient="vertical", command=self.tree.yview)
        sb.grid(row=1, column=1, sticky="ns", pady=(4, 0))
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.bind("<ButtonRelease-1>", self._tree_click)
        self.tree.bind("<<TreeviewSelect>>", self._on_select)
        self.tree.bind("<space>", lambda e: self._tree_click())

        ed = ttk.Frame(f, style="Card.TFrame")
        ed.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(3, 0))
        for i in (1, 3, 5):
            ed.columnconfigure(i, weight=1, uniform="ren")
        for i, (key, v) in enumerate((("SM_", self.v_sel_mesh), ("T_", self.v_sel_tex),
                                      ("MI_", self.v_sel_mi))):
            ttk.Label(ed, text=key, style="Card.Muted.TLabel").grid(
                row=0, column=i * 2, padx=(0 if i == 0 else 6, 3))
            ttk.Entry(ed, textvariable=v, width=10).grid(row=0, column=i * 2 + 1, sticky="ew")
        ttk.Button(ed, text=t("Apply"), command=self.apply_rename).grid(row=0, column=6,
                                                                      padx=(8, 0))
        ttk.Button(ed, text=t("Reset names"), command=self.rename_all).grid(
            row=0, column=7, padx=(6, 0))
        # OBJ files don't say which way is up. Shown only for an OBJ row.
        self.up_lbl = ttk.Label(ed, text=t("up"), style="Card.Muted.TLabel")
        self.up_combo = ttk.Combobox(ed, textvariable=self.v_up, values=list(mf.UP_AXES),
                                     state="readonly", width=3)
        self.up_combo.bind("<<ComboboxSelected>>", self._up_picked)

    def _build_log(self, parent, row):
        f = ttk.Frame(parent, style="Card.TFrame", padding=(10, 3))
        f.grid(row=row, column=0, sticky="nsew", padx=8, pady=(4, 0))
        f.columnconfigure(0, weight=1)
        f.rowconfigure(0, weight=1)
        self.log = tk.Text(f, height=2, font=self.F["mono"], bg=C["entry"],
                           relief="flat", wrap="word", spacing1=1, spacing3=1,
                           padx=4, pady=2)
        self.log.grid(row=0, column=0, sticky="nsew")
        lsb = ttk.Scrollbar(f, orient="vertical", command=self.log.yview)
        lsb.grid(row=0, column=1, sticky="ns")
        self.log.configure(yscrollcommand=lsb.set)
        for tag, col in (("head", C["accent"]), ("err", C["bad"]), ("warn", C["warn"]),
                         ("muted", C["faint"]), ("ok", C["good"])):
            self.log.tag_configure(tag, foreground=col)
        self.log.configure(state="disabled")

    def _build_bottom(self, parent, row):
        f = ttk.Frame(parent, padding=(10, 2))
        f.grid(row=row, column=0, sticky="ew", padx=8, pady=(2, 4))
        ttk.Button(f, text=t("Dry run"), command=lambda: self.run_ue(True)).grid(row=0, column=0)
        self.btn_import = ttk.Button(f, text=t("Import into Unreal"), style="Accent.TButton",
                                     command=lambda: self.run_ue(False))
        self.btn_import.grid(row=0, column=1, padx=(8, 0))
        ttk.Button(f, text=t("Open staging"), command=self.open_staging).grid(row=0, column=2, padx=(8, 0))
        ttk.Label(f, textvariable=self.v_status).grid(row=0, column=3, sticky="w", padx=(14, 0))
        self.progress = ttk.Progressbar(f, mode="indeterminate")
        self.progress.grid(row=0, column=4, sticky="ew", padx=(14, 0))
        f.columnconfigure(4, weight=1)

    def _dnd(self, *widgets):
        if not mp._HAVE_DND:
            return
        for w in widgets:
            try:
                w.drop_target_register(DND_FILES)
                w.dnd_bind("<<Drop>>", self._on_drop)
            except Exception:
                pass

    def _after_build(self):
        """Fill freshly built widgets from state. Runs after every rebuild."""
        self.root_combo.configure(values=self.prefs.get("roots"))
        self.parent_combo.configure(values=self.prefs.get("mi_parents"))
        for s in self.sources:
            self.src_list.insert("end", s)
        self.proj_combo.configure(values=[p.uproject for p in self._projects.values() if p.ok])
        self._show_editor()
        self.refresh_categories()
        self._where_changed()
        self._redraw_log()
        self._set_buttons()

    # ----------------------------------------------------------- language --- #
    def _lang_picked(self, _e=None):
        code = self._lang_order[self.lang_combo.current()]
        # after_idle: the rebuild destroys the combobox that is firing this event
        self.root.after_idle(lambda: self.set_language(code))

    def set_language(self, pref):
        """pref is auto / en / zh. Applies at once, nothing needs a restart."""
        if self.busy:
            self.v_lang.set(mp.LANG_LABELS.get(self.prefs.get("lang", "auto")))
            return
        self.prefs["lang"] = pref
        mp.set_lang(mp.resolve_lang(pref))
        self._save()
        for w in self.root.winfo_children():
            w.destroy()
        self._styles()
        self._build()
        self._after_build()
        self.v_status.set(t("Ready"))

    def _save(self):
        if self.persist:
            save_prefs(self.prefs)

    def _show_editor(self):
        kind, detail = self._editor_state
        self.v_editor.set({
            "looking": lambda: t("editor: looking..."),
            "open": lambda: t("editor: open - {name}", name=detail),
            "none": lambda: t("editor: not found (headless import would be used)"),
            "noproject": lambda: t("editor: no project found - Browse to the .uproject"),
            "error": lambda: t("editor: {detail}", detail=detail)}[kind]())

    def _set_editor(self, kind, detail=""):
        self._editor_state = (kind, detail)
        self._show_editor()

    # ------------------------------------------------------------ project --- #
    def detect_projects(self, auto=False, block=False):
        self._set_editor("looking")

        def work():
            try:
                nodes = ue_bridge.find_editors(None, wait=2.5)
                found = pc.detect_projects(nodes)
                self.q.put(("projects", (found, nodes, auto)))
            except Exception as e:
                self.q.put(("projects", ([], [], auto)))
                self.q.put(("log", (t("editor scan failed: {err}", err=e), "muted")))
        if block:
            work(); self.drain()
        else:
            threading.Thread(target=work, daemon=True).start()

    def _fill_project_combo(self, projects, auto=True):
        vals = [p.uproject for p in projects if p.ok]
        self.proj_combo.configure(values=vals)
        self._projects = {p.uproject: p for p in projects}
        want = self.prefs.get("uproject") or ""
        if want in self._projects and self._projects[want].ok:
            self.set_project(self._projects[want])
        elif vals and auto:
            self.set_project(self._projects[vals[0]])
        elif not vals:
            self.v_proj.set("")
            self.project = None

    def set_project(self, p, save=True):
        self.project = p
        self.v_proj.set(p.uproject)
        self.prefs["uproject"] = p.uproject
        self.prefs["engine_root"] = p.engine_root or ""
        self.say(t("project: {path}", path=p.uproject), "muted")
        if p.problems:
            self.say("! %s" % "; ".join(p.problems), "warn")
        self.refresh_categories()
        self.check_editor()
        if save:
            self._save()

    def _project_picked(self, _e=None):
        p = self._projects.get(self.v_proj.get().strip())
        if p is not None:
            self.set_project(p)

    def browse_project(self):
        path = filedialog.askopenfilename(title=t("Pick the .uproject"),
                                          filetypes=[(t("Unreal project file"), "*.uproject")])
        if not path:
            return
        p = pc.make_project(path, source="picked")
        if not p.ok:
            messagebox.showwarning(APP_NAME, "\n".join(p.problems))
            return
        self.set_project(p)

    def check_editor(self, block=False):
        proj = self.project

        def work():
            try:
                self.q.put(("editor", self.find_my_editor(proj)))
            except Exception as e:
                self.q.put(("editor_err", str(e)))
        if block:
            work(); self.drain()
        else:
            threading.Thread(target=work, daemon=True).start()

    @staticmethod
    def find_my_editor(proj, waits=(2.5, 8.0)):
        if proj is None:
            return None
        for w in waits:
            n = ue_bridge.pick_editor(ue_bridge.find_editors(proj.engine_dir, wait=w),
                                      proj.uproject)
            if n:
                return n
        return None

    # ------------------------------------------------------------- where --- #
    def root_dir(self):
        return self.v_root.get().strip().rstrip("/")

    def category(self):
        c = (self.v_category.get() or "").strip()
        return "" if c in (NO_CATEGORY, mesh_i18n.ZH[NO_CATEGORY]) else c

    def name_token(self):
        """The middle of SM_Props_<token>_Name: the category, or the root's
        own name - that gives the SM_Props_KWC_* the KWC folder is full of."""
        return self.category() or self.root_dir().rsplit("/", 1)[-1]

    def base_dir(self):
        c = self.category()
        return self.root_dir() + (("/" + c) if c else "")

    def dirs(self):
        b = self.base_dir()
        return (b + "/" + (self.v_mesh_dir.get().strip() or "Mesh"),
                b + "/" + (self.v_tex_dir.get().strip() or "Textures"),
                b + "/" + (self.v_mi_dir.get().strip() or "MI"))

    def root_problem(self):
        r = self.root_dir()
        if not r.startswith("/Game/"):
            return t("the root must be a /Game/... folder")
        if not any(r == a.rstrip("/") or r.startswith(a) for a in ALLOWED_ROOTS):
            return t("must be under {roots}", roots=" / ".join(ALLOWED_ROOTS))
        if not pc.valid_game_path(r):
            return t("folder names must be plain (letters, digits, _ -)")
        c = self.category()
        if c.lower() in STRUCTURAL:
            return t("'{name}' is a content folder, not a category", name=c)
        if c and not pc.valid_folder_name(c):
            return t("'{name}' is not a usable category name", name=c)
        return ""

    def where_text(self):
        """One short line: the part below the root that changes, and the
        three subfolders. The full paths wrapped onto three lines and pushed
        the table off a 1080-px-tall screen."""
        why = self.root_problem()
        if why:
            return "\u26a0 " + why
        c = self.category()
        subs = ", ".join(x.get().strip() for x in (self.v_mesh_dir, self.v_tex_dir,
                                                   self.v_mi_dir))
        tail = self.root_dir().rsplit("/", 1)[-1]
        return "\u2192 \u2026/%s/%s{%s}" % (tail, (c + "/") if c else "", subs)

    def _where_changed(self, _e=None):
        self.where_note.configure(text=self.where_text())
        mi.apply_names(self.sets, self.v_type.get(), self.name_token(), self.v_number.get())
        self.sync_dirs()
        self._render_all()

    def sync_dirs(self):
        md, td, idir = self.dirs()
        for ms in self.sets:
            ms.mesh_dir, ms.tex_dir, ms.mi_dir = md, td, idir
            for ts in ms.sets:
                ts.dir = (td + "/" + ts.base) if self.v_per_set.get() else td

    def refresh_categories(self):
        if not self.project:
            return
        cats = [c for c in pc.list_categories(self.project, self.root_dir())
                if c.lower() not in STRUCTURAL]
        self.cat_combo.configure(values=[t(NO_CATEGORY)] + cats)
        # Never pick one on the user's behalf: taking "the first folder" is how
        # an import ended up in Common/Mesh/Mesh.
        cur = self.category()
        if cur and cur not in cats and cur not in self._new_cats:
            self.v_category.set("")
        self._where_changed()

    def new_category(self):
        from tkinter import simpledialog
        name = simpledialog.askstring(APP_NAME, t("New category folder under\n{root}",
                                                  root=self.root_dir()))
        if not name:
            return
        name = name.strip().strip("/")
        if not pc.valid_folder_name(name) or name.lower() in STRUCTURAL:
            messagebox.showwarning(APP_NAME, t("'{name}' is not a usable folder name.",
                                               name=name))
            return
        self._new_cats.add(name)
        self.cat_combo.configure(values=list(self.cat_combo.cget("values")) + [name])
        self.v_category.set(name)
        self._where_changed()

    def browse_root(self):
        start = self.project.content_dir if self.project else None
        d = filedialog.askdirectory(title=t("Asset root (inside Content)"), initialdir=start)
        if not d:
            return
        g = pc.disk_to_game(self.project, d) if self.project else None
        if not g:
            messagebox.showwarning(APP_NAME, t("Pick a folder inside the project's Content."))
            return
        self.v_root.set(g)
        self.remember_root()
        self.refresh_categories()

    def remember_root(self):
        v = self.root_dir()
        vals = [x for x in self.prefs.get("roots", []) if x != v]
        self.prefs["roots"] = ([v] + vals)[:40]
        self.root_combo.configure(values=self.prefs["roots"])
        self._save()

    def remember_parent(self):
        v = self.v_mi_parent.get().strip()
        if not v.startswith("/Game/"):
            messagebox.showwarning(APP_NAME, t("Give a /Game/... path to a material or "
                                               "material instance."))
            return
        vals = [x for x in self.prefs.get("mi_parents", []) if x != v]
        self.prefs["mi_parents"] = ([v] + vals)[:40]
        self.parent_combo.configure(values=self.prefs["mi_parents"])
        self._save()
        self.say(t("remembered parent: {path}", path=v), "ok")

    # ----------------------------------------------------------- sources --- #
    def _browse_folder(self):
        d = filedialog.askdirectory(title=t("Folder with meshes and textures"))
        if d:
            self.add_sources([d])

    def _browse_files(self):
        paths = filedialog.askopenfilenames(
            title=t("Zip or mesh file"),
            filetypes=[(t("Meshes and zips"), " ".join("*" + e for e in ("zip",) + MESH_EXTS)),
                       ("Zip", "*.zip"), ("FBX / OBJ", "*.fbx *.obj"),
                       ("glTF / GLB", "*.gltf *.glb"),
                       ("USD", "*.usd *.usda *.usdc *.usdz"),
                       (t("Other (needs Blender)"), "*.abc *.stl *.ply *.dae *.blend")])
        if paths:
            self.add_sources(list(paths))

    def _on_drop(self, event):
        try:
            raw = event.data
        except Exception:
            raw = ""
        # splitlist knows the {braces} Tk puts round paths with spaces in them
        paths = [p for p in self.root.tk.splitlist(raw) if os.path.exists(p)]
        if paths:
            self.add_sources(paths)

    def clear_sources(self):
        self.sources = []
        self.sets = []
        self.src_list.delete(0, "end")
        self.tree.delete(*self.tree.get_children())
        self.rows = {}
        self.manifest_path = None
        self.v_count.set("")
        self._set_buttons()

    def add_sources(self, paths):
        for p in paths:
            if p in self.sources:
                continue
            self.sources.append(p)
            self.src_list.insert("end", p)
        self.scan()

    def scan(self, block=False):
        if not self.sources:
            return
        self._busy(True, "Scanning...")
        self.say(t("=== scan ==="), "head")
        paths, staging = list(self.sources), self.v_staging.get()
        blender = mf.find_blender(self.prefs.get("blender", ""))

        def work():
            try:
                sets, skipped = mi.discover(paths, staging, blender=blender)
                self.q.put(("scanned", (sets, skipped)))
            except Exception as e:
                self.q.put(("scan_err", "%s: %s" % (type(e).__name__, e)))
        if block:
            work(); self.drain()
        else:
            threading.Thread(target=work, daemon=True).start()

    def _scanned(self, sets, skipped):
        old = {m.fbx_name.lower(): m for m in self.sets}
        self.sets = sets
        for s in skipped:
            self.say(t("skipped: {why}", why=tr_line(s)), "warn")
        for ms in sets:
            if ms.notes:
                self.say("%s:" % ms.fbx_name, "muted")
            for n in ms.notes:
                self.say("    %s" % n, "muted")
        mi.apply_names(self.sets, self.v_type.get(), self.name_token(), self.v_number.get())
        # Adding a second zip rescans everything; ticks and hand-typed names
        # on what was already listed have to survive that.
        for ms in self.sets:
            was = old.get(ms.fbx_name.lower())
            if was is None:
                continue
            ms.include, ms.custom = was.include, was.custom
            if was.custom:
                ms.mesh = was.mesh
            prior = {x.label: x for x in was.sets}
            for ts in ms.sets:
                w = prior.get(ts.label)
                if w is not None:
                    ts.include = w.include
                    if was.custom:
                        ts.base, ts.mi = w.base, w.mi
        self.sync_dirs()
        self._render_all()
        self.say(t("found {meshes} mesh(es), {sets} texture set(s)", meshes=len(self.sets),
                   sets=sum(len(m.sets) for m in self.sets)), "ok")

    def _render_all(self):
        # keep the selection across a re-render: renaming or toggling a row
        # must not throw the user back to the top of the list
        keep = self.rows.get(self.tree.focus())
        self.tree.delete(*self.tree.get_children())
        self.rows = {}
        refocus = None
        for ms in self.sets:
            if not ms.sets:
                tags = (() if ms.include else ("off",)) + (("odd",) if len(self.rows) % 2 else ())
                iid = self.tree.insert("", "end", tags=tags, values=(
                    CHECK_ON if ms.include else CHECK_OFF,
                    os.path.basename(ms.source or ms.fbx_name),
                    ms.mesh, "-", "-", "-", t("no texture set matched") + (
                        ", " + t("{axis}-up", axis=ms.up) if ms.up else "")))
                self.rows[iid] = (ms, None)
                if keep and keep[0] is ms:
                    refocus = iid
                continue
            for ts in ms.sets:
                issue = mi.problem(ms, ms.tex_dir, ms.mi_dir)
                state = tr_line(issue) or t("convert" if ts.needs_convert else "copy")
                ext = os.path.splitext(ms.source or ms.fbx_name)[1].lower()
                if mf.route(ext) == "blender":
                    state = "%s, %s" % (state, t("via Blender"))
                if ms.up:
                    state = "%s, %s" % (state, t("{axis}-up", axis=ms.up))
                if ts.oversize:
                    state = "%s, %s" % (state, t("scale to 4K"))
                extra = [tr_line(w) for w in (ms.warnings + ts.warnings)]
                if extra:
                    state = "\u26a0 " + state
                on = ms.include and ts.include
                tags = (() if on else ("off",)) + (("odd",) if len(self.rows) % 2 else ())
                iid = self.tree.insert("", "end", tags=tags, values=(
                    CHECK_ON if on else CHECK_OFF,
                    os.path.basename(ms.source or ms.fbx_name), ms.mesh,
                    self._short(ts.base, "T_", ms.mesh), self._short(ts.mi, "MI_", ms.mesh),
                    ts.roles, state))
                self.rows[iid] = (ms, ts)
                if keep and keep[0] is ms and keep[1] is ts:
                    refocus = iid
        if refocus:
            self.tree.focus(refocus)
            try:
                self.tree.selection_set(refocus)
            except Exception:
                pass
        self._update_count()

    def _toggles(self):
        """Every tick box in the table, as (owner object) - a TexSet, or the
        MeshSet for a mesh with no textures."""
        return [ts for ms in self.sets for ts in (ms.sets or [ms])]

    def _update_count(self):
        boxes = self._toggles()
        if not boxes:
            self.v_count.set("")
            return
        self.v_count.set(t("{sel} of {total} ticked  -  {meshes} mesh(es), {sets} texture set(s)",
                           sel=sum(1 for b in boxes if b.include), total=len(boxes),
                           meshes=sum(1 for m in self.sets if m.active),
                           sets=sum(1 for m in self.sets if m.active
                                    for x in m.sets if x.include)))

    def set_all(self, on):
        for ms in self.sets:
            ms.include = True
            for ts in ms.sets:
                ts.include = on
            if not ms.sets:
                ms.include = on
        self._render_all()

    def toggle_all(self):
        """The heading's box: anything unticked means tick all."""
        self.set_all(not all(b.include for b in self._toggles()))

    @staticmethod
    def _short(name, prefix, mesh):
        """'= SM' (+ whatever differs, e.g. _A) when a name is the mesh name
        with another prefix, which is nearly always. Anything else in full."""
        stem = mesh[3:] if mesh.startswith("SM_") else mesh
        if name.startswith(prefix + stem):
            rest = name[len(prefix + stem):]
            return t("= mesh") + (" " + rest if rest else "")
        return name

    # ---------------------------------------------------------- tooltip --- #
    def _row_detail(self, iid):
        """Everything about a row, in full - the table cuts long names."""
        row = self.rows.get(iid)
        if not row:
            return ""
        ms, ts = row
        lines = ["%s  %s" % (t("source"), os.path.basename(ms.source or ms.fbx_name)),
                 "SM_  %s" % ms.mesh]
        if ts is not None:
            lines += ["T_   %s" % ts.base, "MI_  %s" % ts.mi,
                      "%s  %s" % (t("maps"), ts.roles)]
        notes = [tr_line(w) for w in ms.warnings + (ts.warnings if ts else [])]
        notes += [tr_line(n) for n in ms.notes[:4]]
        if notes:
            lines.append("")
            lines += ["\u2022 " + n for n in notes]
        return "\n".join(lines)

    def _tree_hover(self, e):
        iid = self.tree.identify_row(e.y)
        if not iid or self.tree.identify_column(e.x) == "#1":
            self._hide_tip()
            return
        if self._tip is not None and getattr(self._tip, "iid", None) == iid:
            self._tip.geometry("+%d+%d" % (e.x_root + 16, e.y_root + 18))
            return
        self._hide_tip()
        text = self._row_detail(iid)
        if not text:
            return
        tw = tk.Toplevel(self.root)
        tw.wm_overrideredirect(True)
        tw.iid = iid
        tk.Label(tw, text=text, justify="left", font=self.F["ui"], bg="#ffffff",
                 fg=C["fg"], relief="solid", bd=1, padx=8, pady=6,
                 wraplength=640).pack()
        tw.geometry("+%d+%d" % (e.x_root + 16, e.y_root + 18))
        self._tip = tw

    def _hide_tip(self):
        if self._tip is not None:
            try:
                self._tip.destroy()
            except Exception:
                pass
            self._tip = None

    def _tree_click(self, event=None):
        if event is None:
            iid = self.tree.focus()
        elif (self.tree.identify_region(event.x, event.y) == "cell"
              and self.tree.identify_column(event.x) == "#1"):
            iid = self.tree.identify_row(event.y)
        else:
            return
        if not iid:
            return
        row = self.rows.get(iid)
        if not row:
            return
        ms, ts = row
        if ts is None:
            ms.include = not ms.include
        else:
            ts.include = not ts.include
        self._render_all()

    def _on_select(self, _e=None):
        row = self.rows.get(self.tree.focus())
        if not row:
            return
        ms, ts = row
        self.v_sel_mesh.set(ms.mesh)
        self.v_sel_tex.set(ts.base if ts else "")
        self.v_sel_mi.set(ts.mi if ts else "")
        self._show_up(ms)

    def _show_up(self, ms):
        if ms is not None and ms.up:
            self.v_up.set(ms.up)
            self.up_lbl.grid(row=0, column=8, padx=(10, 3))
            self.up_combo.grid(row=0, column=9)
        else:
            self.up_lbl.grid_remove()
            self.up_combo.grid_remove()

    def _up_picked(self, _e=None):
        row = self.rows.get(self.tree.focus())
        if row and row[0].up:
            mi.set_up_axis(row[0], self.v_up.get())
            self._render_all()

    def apply_rename(self, _e=None):
        row = self.rows.get(self.tree.focus())
        if not row:
            return
        ms, ts = row
        mesh = self.v_sel_mesh.get().strip()
        ms.custom = True
        if mesh:
            ms.mesh = mesh
        if ts is not None:
            ts.base = self.v_sel_tex.get().strip() or ts.base
            ts.mi = self.v_sel_mi.get().strip() or ts.mi
        self.sync_dirs()
        self._render_all()

    def rename_all(self, _e=None):
        mi.apply_names(self.sets, self.v_type.get(), self.name_token(),
                       self.v_number.get(), force=True)
        self.sync_dirs()
        self._render_all()

    # ----------------------------------------------------------- prepare --- #
    def prepare(self, block=False):
        """Convert / copy into staging, then write the manifest."""
        if not self.sets:
            messagebox.showinfo(APP_NAME, t("Nothing scanned yet."))
            return
        why = self.root_problem()
        if why:
            messagebox.showwarning(APP_NAME, t("Asset root: {why}", why=why))
            return
        self.sync_dirs()
        self._busy(True, "Preparing files...")
        self.say(t("=== prepare ==="), "head")
        staging = self.v_staging.get()
        color = (self.v_color.get().strip() or "D").lstrip("_")
        packed = self.v_packed.get().strip() or "_SRO"
        for ms in self.sets:
            for ts in ms.sets:
                if ts.needs_convert:
                    ts.packed_suffix = packed
        sets = self.sets

        def work():
            problems = mi.prepare(sets, staging, color_suffix=color,
                                  log=lambda m: self.q.put(("log", (m, "muted"))))
            path = os.path.join(staging, "manifest.json")
            try:
                mi.write_manifest(sets, {"root": self.root_dir(),
                                         "category": self.category(),
                                         "packed_suffix": packed}, path)
            except Exception as e:
                self.q.put(("prepare_err", str(e)))
                return
            self.q.put(("prepared", (problems, path)))
        if block:
            work(); self.drain()
        else:
            threading.Thread(target=work, daemon=True).start()

    # ------------------------------------------------------------- unreal --- #
    def _set_buttons(self):
        st = "normal" if (self.sets and not self.busy) else "disabled"
        self.btn_import.configure(state=st)
        self.btn_scan.configure(state="normal" if not self.busy else "disabled")
        self.lang_combo.configure(state="disabled" if self.busy else "readonly")

    def import_params(self, dry):
        return dict(manifest=self.manifest_path,
                    mi_root=self.dirs()[2] if self.v_mi.get() else "",
                    mi_parent=self.v_mi_parent.get().strip(),
                    mi_scalars=dict(MI_SCALARS),
                    nanite=self.v_nanite.get(),
                    combine_meshes=self.v_combine.get(),
                    auto_collision=self.v_collision.get(),
                    generate_lightmap_uvs=self.v_lightmap.get(),
                    import_scale=float(self.v_scale.get().strip() or 1.0),
                    assign_materials=self.v_assign.get(),
                    make_mi=self.v_mi.get(),
                    dry_run=dry,
                    add_to_p4=self.v_add.get(),
                    sync_browser=not dry)

    def run_ue(self, dry, block=False):
        """Stage the files first; the import starts when that finishes."""
        if self.busy:
            return
        if self.project is None:
            messagebox.showwarning(APP_NAME, t("Set your Unreal project first (top bar)."))
            return
        why = self.root_problem()
        if why:
            messagebox.showwarning(APP_NAME, t("Asset root: {why}", why=why))
            return
        if not self.sets:
            messagebox.showinfo(APP_NAME, t("Add a folder or zip first."))
            return
        chosen = [m for m in self.sets if m.active]
        if not chosen:
            messagebox.showinfo(APP_NAME, t("Tick at least one row in the list."))
            return
        self.sync_dirs()
        for ms in chosen:
            why = mi.problem(ms, ms.tex_dir, ms.mi_dir)
            if why:
                messagebox.showwarning(APP_NAME, t("Fix this row first:\n\n{why}",
                                                   why=tr_line(why)))
                return
        self._pending_import = dry
        self.prepare(block=block)
        if block and self.manifest_path:
            self.start_import(self._pending_import, block=block)
            self._pending_import = None

    def start_import(self, dry, block=False):
        if not self.manifest_path or not os.path.isfile(self.manifest_path):
            return
        if not dry and not messagebox.askokcancel(
                APP_NAME,
                t("Import into {project}\n\n{lines}\n\nExisting assets are checked out before "
                  "being replaced, {add}.\nNothing is submitted.",
                  project=self.project.name, lines="\n".join(mi.summary_lines(self.sets)[:12]),
                  add=t("new files are marked for add" if self.v_add.get()
                        else "new files stay out of Perforce")),
                icon="question"):
            return
        if not dry:
            self.remember_root()
        proj, editor = self.project, self.editor
        headless = editor is None
        self._busy(True, "Previewing..." if dry else "Importing...")
        self.say(t("=== preview ===" if dry else "=== IMPORT ==="), "head")
        params = self.import_params(dry)

        def work():
            nonlocal headless, editor
            try:
                if headless:
                    editor = self.find_my_editor(proj)
                    if editor:
                        headless = False
                        self.q.put(("editor", editor))
                    elif pc.editor_probably_open(proj):
                        raise RuntimeError(t(
                            "Unreal Editor is open on this project but isn't answering "
                            "right now. Wait a moment, press Refresh, then import again."))
                if headless:
                    s = ue_bridge.run_import_headless(
                        proj.engine_dir, proj.uproject, IMPORT_MODULE, params,
                        on_line=lambda l: self.q.put(("log", (l, "muted"))))
                else:
                    s = ue_bridge.run_import(editor["node_id"], IMPORT_MODULE,
                                             params, proj.engine_dir)
                self.q.put(("import_done", (dry, s)))
            except Exception as e:
                self.q.put(("import_err", "%s: %s" % (type(e).__name__, e)))
        if block:
            work(); self.drain()
        else:
            threading.Thread(target=work, daemon=True).start()

    def unadd(self, files, block=False):
        """Undo the adds the editor did behind our back. Files are kept."""
        proj = self.project
        self.say(t("p4: the editor marked {n} new file(s) for add - undoing (files kept)",
                   n=len(files)), "warn")

        def work():
            try:
                left = pc.p4_revert_keep(proj, files)
                self.q.put(("unadd_done", (files, left, None)))
            except Exception as e:
                self.q.put(("unadd_done", (files, [], str(e))))
        if block:
            work(); self.drain()
        else:
            threading.Thread(target=work, daemon=True).start()

    # -------------------------------------------------------------- misc --- #
    def open_staging(self):
        p = self.v_staging.get()
        os.makedirs(p, exist_ok=True)
        try:
            os.startfile(p)
        except Exception as e:
            messagebox.showerror(APP_NAME, str(e))

    def _busy(self, on, text=""):
        self.busy = on
        self.v_status.set(t(text or "Ready"))
        self._set_buttons()
        if on:
            self.progress.start(12)
        else:
            self.progress.stop()

    def say(self, text, tag=""):
        self._log_lines.append((text, tag))
        self.log.configure(state="normal")
        self.log.insert("end", tr_line(text) + "\n", tag)
        self.log.see("end")
        self.log.configure(state="disabled")

    def _redraw_log(self):
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        for text, tag in self._log_lines[-2000:]:
            self.log.insert("end", tr_line(text) + "\n", tag)
        self.log.see("end")
        self.log.configure(state="disabled")

    def _poll(self):
        self.drain()
        self.root.after(100, self._poll)

    def drain(self):
        while True:
            try:
                kind, payload = self.q.get_nowait()
            except queue.Empty:
                return
            try:
                self._handle(kind, payload)
            except Exception as e:
                self.say("[ui %s] %s" % (kind, e), "err")

    def _handle(self, kind, payload):
        if kind == "log":
            self.say(*payload)
        elif kind == "projects":
            projects, _nodes, auto = payload
            self._fill_project_combo(projects, auto)
            if not self._projects:
                self._set_editor("noproject")
        elif kind == "editor":
            self.editor = payload
            if payload:
                self._set_editor("open", payload.get("project_name", "?"))
            else:
                self._set_editor("none")
        elif kind == "editor_err":
            self._set_editor("error", payload)
        elif kind == "scanned":
            self._busy(False, "Scanned.")
            self._scanned(*payload)
            self._set_buttons()
        elif kind == "scan_err":
            self._busy(False, "Scan failed.")
            self.say("\u2716 " + payload, "err")
        elif kind == "prepared":
            problems, path = payload
            self.manifest_path = path
            for p in problems:
                self.say("! %s" % p, "err")
            if problems:
                # Don't carry on with half a set: the mesh would import with
                # no material and the reason would scroll away.
                self._pending_import = None
                self._busy(False, "Fix the problems above, then try again.")
                self._render_all()
                self._set_buttons()
                return
            self._busy(False, "Files staged.")
            self.say(t("manifest: {path}", path=path), "muted")
            self._render_all()
            self._set_buttons()
            if getattr(self, "_pending_import", None) is not None:
                dry, self._pending_import = self._pending_import, None
                self.start_import(dry)
        elif kind == "prepare_err":
            self._busy(False, "Prepare failed.")
            self.say("\u2716 " + payload, "err")
        elif kind == "import_done":
            dry, s = payload
            self._busy(False, "Preview done." if dry else "Import done.")
            self.last_summary = s
            for line in s.get("lines") or []:
                self.say(line)
            for w in s.get("warnings") or []:
                self.say("\u26a0 " + tr_line(w), "warn")
            if not dry:
                n = len([a for a in s.get("assets") or [] if a.get("ok")])
                self.say(t("{n} asset(s) written. Nothing was submitted.", n=n), "ok")
            un = s.get("unexpected_add") or []
            if un:
                self.unadd(un)
            elif not dry and any(a.get("p4_added") for a in s.get("assets") or []):
                self.say(t("p4: new files are marked for add (the \"p4 add\" box is ticked). "
                           "Nothing was submitted."), "warn")
        elif kind == "import_err":
            self._busy(False, "Import failed.")
            self.say("\u2716 " + payload, "err")
            messagebox.showerror(APP_NAME, payload)
        elif kind == "unadd_done":
            files, left, err = payload
            if err:
                self.say(t("! p4 revert failed: {err}", err=err), "err")
            elif left:
                self.say(t("! still marked for add: {files}", files=", ".join(left)), "err")
            else:
                self.say(t("p4: {n} file(s) left untracked on disk - add them yourself "
                           "when you're ready", n=len(files)), "ok")

    def collect_prefs(self):
        p = self.prefs
        p.update(staging=self.v_staging.get(), root=self.root_dir(),
                 category=self.category(), mesh_dir=self.v_mesh_dir.get(),
                 tex_dir=self.v_tex_dir.get(), mi_dir=self.v_mi_dir.get(),
                 type_token=self.v_type.get(), number=self.v_number.get(),
                 per_set=self.v_per_set.get(), mi_parent=self.v_mi_parent.get().strip(),
                 packed_suffix=self.v_packed.get(), color_suffix=self.v_color.get(),
                 nanite=self.v_nanite.get(), combine=self.v_combine.get(),
                 collision=self.v_collision.get(), lightmap=self.v_lightmap.get(),
                 assign=self.v_assign.get(), make_mi=self.v_mi.get(),
                 add_to_p4=self.v_add.get())
        try:
            p["scale_field"] = float(self.v_scale.get().strip() or 1.0)
        except Exception:
            pass
        if self.project:
            p.update(uproject=self.project.uproject,
                     engine_root=self.project.engine_root or "")
        try:
            p["geometry"] = self.root.geometry()
        except Exception:
            pass
        return p

    def _on_close(self):
        if self.persist:
            save_prefs(self.collect_prefs())
        self.root.destroy()


def selftest(path):
    """Frozen-build check, no window: are the bundled pieces where they should be.
    With a file path, also run it through discovery - the Blender route is the
    one that can only be proven from inside the packed exe."""
    ok = os.path.isfile(_bundled("ue_import_mesh.py"))
    print("bundled import module:", ok, path)
    ok2 = os.path.isfile(_bundled("blender_export.py"))
    print("bundled blender script:", ok2)
    print("blender:", mf.find_blender() or "not found")
    if path and os.path.exists(path):
        import tempfile
        st = tempfile.mkdtemp(prefix="selftest_")
        try:
            sets, skipped = mi.discover([path], st)
            for ms in sets:
                print("row:", ms.fbx_name, "sets", len(ms.sets), "|", "; ".join(ms.notes[:2]))
            for s in skipped:
                print("skipped:", s)
            ok2 = ok2 and bool(sets)
        finally:
            import shutil
            shutil.rmtree(st, ignore_errors=True)
    return ok and ok2


def main():
    if "--selftest" in sys.argv:
        sys.exit(0 if selftest(sys.argv[-1]) else 1)
    if mp._HAVE_DND:
        root = TkinterDnD.Tk()
    else:
        root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
