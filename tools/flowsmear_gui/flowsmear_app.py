#!/usr/bin/env python3
"""FlowSmear Studio — Artist-friendly desktop UI for high-FPS optical-flow motion blur to MP4.

Supports 120fps / 90fps / 240fps / custom image sequences -> optical-flow smeared 30fps MP4.
Double-click FlowSmear_Studio.bat to launch.
"""

from __future__ import annotations

import ctypes
import os
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageTk

# Ensure local imports work regardless of CWD
HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import smear_core as core  # noqa: E402

# Dark DCC Palette
BG_DARK = "#14171c"
BG_CARD = "#1c2028"
BG_INPUT = "#252a34"
BORDER = "#303746"
FG_TEXT = "#e8ecf2"
FG_MUTED = "#9aa4b2"
ACCENT = "#4c8bf5"
ACCENT_HOVER = "#639bff"
SUCCESS = "#34c759"
WARN = "#f5a623"
DANGER = "#e5534b"


def enable_windows_dpi_awareness() -> None:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def bgr_to_tk_image(bgr: np.ndarray, max_w: int, max_h: int, label: str | None = None) -> ImageTk.PhotoImage:
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    im = Image.fromarray(rgb)
    im.thumbnail((max(64, max_w), max(64, max_h)), Image.Resampling.LANCZOS)
    if label:
        draw = ImageDraw.Draw(im)
        pad = 6
        box_w = len(label) * 7 + pad * 2
        draw.rectangle([8, 8, 8 + box_w, 30], fill=(15, 18, 24))
        draw.text((8 + pad, 12), label, fill=(235, 240, 248))
    return ImageTk.PhotoImage(im)


def make_side_by_side(raw_bgr: np.ndarray, smear_bgr: np.ndarray, max_w: int, max_h: int) -> ImageTk.PhotoImage:
    """Create a crisp side-by-side Before (Raw) | After (Flow-Smeared) preview image."""
    h, w = raw_bgr.shape[:2]
    half_w = max(120, (max_w - 6) // 2)
    scale = min(half_w / w, max_h / h)
    tw, th = max(64, int(w * scale)), max(64, int(h * scale))

    raw_rgb = Image.fromarray(cv2.cvtColor(raw_bgr, cv2.COLOR_BGR2RGB)).resize((tw, th), Image.Resampling.LANCZOS)
    sm_rgb = Image.fromarray(cv2.cvtColor(smear_bgr, cv2.COLOR_BGR2RGB)).resize((tw, th), Image.Resampling.LANCZOS)

    canvas = Image.new("RGB", (tw * 2 + 6, th), (20, 23, 28))
    canvas.paste(raw_rgb, (0, 0))
    canvas.paste(sm_rgb, (tw + 6, 0))

    draw = ImageDraw.Draw(canvas)
    for x, text, color in ((8, "RAW (1 frame)", (220, 226, 235)), (tw + 14, "FLOW SMEARED", (110, 225, 150))):
        bw = len(text) * 7 + 12
        draw.rectangle([x, 8, x + bw, 30], fill=(16, 19, 25))
        draw.text((x + 6, 12), text, fill=color)
    return ImageTk.PhotoImage(canvas)


class FlowSmearApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("FlowSmear Studio — High-FPS Optical-Flow Motion Blur")
        self.root.geometry("1220x780")
        self.root.minsize(1040, 700)
        self.root.configure(bg=BG_DARK)

        self.sequences: list[core.SequenceInfo] = []
        self.current_seq: core.SequenceInfo | None = None
        self.cancel_event = threading.Event()
        self.worker_thread: threading.Thread | None = None
        self.last_output_mp4: Path | None = None
        self._preview_tk: ImageTk.PhotoImage | None = None
        self._busy = False

        self.cuda_ok, self.dev_text = core.get_device_info()

        # Tk Variables
        self.var_src_dir = tk.StringVar()
        self.var_seq_choice = tk.StringVar()
        self.var_seq_info = tk.StringVar(value="Select a folder containing 120fps or 90fps rendered PNG frames.")
        self.var_preset = tk.StringVar(value="120 fps -> 30 fps")
        self.var_sub = tk.IntVar(value=4)
        self.var_k = tk.IntVar(value=32)
        self.var_out_fps = tk.IntVar(value=30)
        self.var_flow_clamp = tk.DoubleVar(value=160.0)
        self.var_cut_thresh = tk.DoubleVar(value=35.0)
        self.var_dis_preset = tk.StringVar(value="medium")

        self.var_full_range = tk.BooleanVar(value=True)
        self.var_start_frame = tk.IntVar(value=0)
        self.var_end_frame = tk.IntVar(value=1857)
        self.var_range_summary = tk.StringVar(value="Range: —")

        self.var_out_mp4 = tk.StringVar()
        self.var_quality = tk.StringVar(value="Master (CRF 16, Native Res)")
        self.var_verify = tk.BooleanVar(value=True)
        self.var_keep_pngs = tk.BooleanVar(value=False)

        self.var_preview_idx = tk.IntVar(value=0)
        self.var_preview_caption = tk.StringVar(value="No preview loaded")
        self.var_progress_pct = tk.DoubleVar(value=0.0)
        self.var_status = tk.StringVar(value="Ready.")
        self.var_metrics = tk.StringVar(value="0 / 0 frames  |  Speed: —  |  ETA: —")

        self._configure_styles()
        self._build_ui()
        self._apply_preset()
        self._update_range_controls()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        # Auto-point default browse folder if D:\OG2\_renders exists
        default_renders = Path(r"D:\OG2\_renders")
        self._last_browse_dir = str(default_renders if default_renders.is_dir() else Path.home())

    def _configure_styles(self) -> None:
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure(".", background=BG_DARK, foreground=FG_TEXT, font=("Segoe UI", 10))
        style.configure("Card.TFrame", background=BG_CARD)
        style.configure("Dark.TFrame", background=BG_DARK)
        style.configure("CardTitle.TLabel", background=BG_CARD, foreground=FG_TEXT, font=("Segoe UI", 10, "bold"))
        style.configure("Card.TLabel", background=BG_CARD, foreground=FG_TEXT, font=("Segoe UI", 9))
        style.configure("Muted.TLabel", background=BG_CARD, foreground=FG_MUTED, font=("Segoe UI", 9))
        style.configure("DarkMuted.TLabel", background=BG_DARK, foreground=FG_MUTED, font=("Segoe UI", 9))
        style.configure("Card.TRadiobutton", background=BG_CARD, foreground=FG_TEXT, font=("Segoe UI", 9))
        style.map("Card.TRadiobutton", background=[("active", BG_CARD)])
        style.configure("Card.TCheckbutton", background=BG_CARD, foreground=FG_TEXT, font=("Segoe UI", 9))
        style.map("Card.TCheckbutton", background=[("active", BG_CARD)])
        style.configure(
            "TEntry",
            fieldbackground=BG_INPUT,
            foreground=FG_TEXT,
            insertcolor=FG_TEXT,
            bordercolor=BORDER,
            lightcolor=BORDER,
            darkcolor=BORDER,
        )
        style.configure(
            "TCombobox",
            fieldbackground=BG_INPUT,
            background=BG_INPUT,
            foreground=FG_TEXT,
            arrowcolor=FG_TEXT,
            bordercolor=BORDER,
        )
        style.map(
            "TCombobox",
            fieldbackground=[("readonly", BG_INPUT)],
            foreground=[("readonly", FG_TEXT)],
        )
        style.configure(
            "TSpinbox",
            fieldbackground=BG_INPUT,
            foreground=FG_TEXT,
            arrowcolor=FG_TEXT,
            bordercolor=BORDER,
        )
        style.configure(
            "Accent.TButton",
            background=ACCENT,
            foreground="#ffffff",
            font=("Segoe UI", 10, "bold"),
            padding=(14, 8),
            borderwidth=0,
        )
        style.map("Accent.TButton", background=[("active", ACCENT_HOVER), ("disabled", "#2e3545")])
        style.configure(
            "Secondary.TButton",
            background=BG_INPUT,
            foreground=FG_TEXT,
            font=("Segoe UI", 9),
            padding=(10, 6),
            borderwidth=1,
        )
        style.map("Secondary.TButton", background=[("active", "#323949"), ("disabled", "#222630")])
        style.configure(
            "Danger.TButton",
            background=DANGER,
            foreground="#ffffff",
            font=("Segoe UI", 10, "bold"),
            padding=(12, 8),
            borderwidth=0,
        )
        style.map("Danger.TButton", background=[("active", "#f06860"), ("disabled", "#38272a")])
        style.configure(
            "Blue.Horizontal.TProgressbar",
            troughcolor=BG_INPUT,
            background=ACCENT,
            bordercolor=BG_CARD,
            lightcolor=ACCENT,
            darkcolor=ACCENT,
            thickness=12,
        )

    def _make_card(self, parent: tk.Widget, title: str) -> ttk.Frame:
        outer = tk.Frame(parent, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        outer.pack(fill="x", pady=(0, 10))
        inner = ttk.Frame(outer, style="Card.TFrame", padding=(12, 10))
        inner.pack(fill="both", expand=True)
        ttk.Label(inner, text=title, style="CardTitle.TLabel").pack(anchor="w", pady=(0, 8))
        return inner

    def _build_ui(self) -> None:
        # Top Header
        hdr = tk.Frame(self.root, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        hdr.pack(fill="x")
        hdr_in = tk.Frame(hdr, bg=BG_CARD, padx=16, pady=10)
        hdr_in.pack(fill="x")

        title_col = tk.Frame(hdr_in, bg=BG_CARD)
        title_col.pack(side="left")
        tk.Label(title_col, text="FlowSmear Studio", bg=BG_CARD, fg=FG_TEXT, font=("Segoe UI", 14, "bold")).pack(anchor="w")
        tk.Label(
            title_col,
            text="120fps / 90fps / 240fps Image Sequence  →  Bidirectional GPU Optical-Flow Motion Blur MP4",
            bg=BG_CARD,
            fg=FG_MUTED,
            font=("Segoe UI", 9),
        ).pack(anchor="w")

        pill_color = SUCCESS if self.cuda_ok else WARN
        tk.Label(
            hdr_in,
            text=f"●  {self.dev_text}",
            bg="#16281d" if self.cuda_ok else "#2d2415",
            fg=pill_color,
            font=("Segoe UI", 9, "bold"),
            padx=12,
            pady=5,
        ).pack(side="right", anchor="center")

        # Main Two-Column Body
        body = tk.Frame(self.root, bg=BG_DARK, padx=14, pady=12)
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=0, minsize=475)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)

        left = tk.Frame(body, bg=BG_DARK)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 12))

        right = tk.Frame(body, bg=BG_DARK)
        right.grid(row=0, column=1, sticky="nsew")

        # === CARD 1: INPUT SEQUENCE ===
        c1 = self._make_card(left, "1. Input Image Sequence")
        row1 = ttk.Frame(c1, style="Card.TFrame")
        row1.pack(fill="x")
        ttk.Entry(row1, textvariable=self.var_src_dir).pack(side="left", fill="x", expand=True, padx=(0, 6))
        ttk.Button(row1, text="Browse...", style="Secondary.TButton", command=self._browse_input).pack(side="left")

        seq_row = ttk.Frame(c1, style="Card.TFrame")
        seq_row.pack(fill="x", pady=(6, 0))
        ttk.Label(seq_row, text="Sequence:", style="Card.TLabel").pack(side="left", padx=(0, 6))
        self.cmb_seq = ttk.Combobox(seq_row, textvariable=self.var_seq_choice, state="readonly")
        self.cmb_seq.pack(side="left", fill="x", expand=True)
        self.cmb_seq.bind("<<ComboboxSelected>>", self._on_seq_selected)

        ttk.Label(c1, textvariable=self.var_seq_info, style="Muted.TLabel", wraplength=435).pack(anchor="w", pady=(6, 0))

        # === CARD 2: FPS & MOTION BLUR SETTINGS ===
        c2 = self._make_card(left, "2. Input FPS & Motion Blur Preset")
        preset_frame = ttk.Frame(c2, style="Card.TFrame")
        preset_frame.pack(fill="x")
        for idx, name in enumerate(["120 fps -> 30 fps", "90 fps -> 30 fps", "240 fps -> 30 fps", "Custom"]):
            r = ttk.Radiobutton(
                preset_frame,
                text=name,
                variable=self.var_preset,
                value=name,
                style="Card.TRadiobutton",
                command=self._apply_preset,
            )
            r.grid(row=idx // 2, column=idx % 2, sticky="w", padx=(0, 18), pady=2)

        # Advanced numeric controls
        adv = ttk.Frame(c2, style="Card.TFrame")
        adv.pack(fill="x", pady=(8, 0))
        self.adv_widgets: list[tk.Widget] = []

        fields = [
            ("SUB (in/out):", self.var_sub, 1, 16, 1),
            ("K steps/sub:", self.var_k, 1, 128, 1),
            ("Out FPS:", self.var_out_fps, 12, 120, 1),
            ("Flow Clamp (px):", self.var_flow_clamp, 0, 500, 8),
            ("Cut Guard MAE:", self.var_cut_thresh, 5, 100, 5),
        ]
        for i, (lbl, var, lo, hi, inc) in enumerate(fields):
            r, col = divmod(i, 2)
            ttk.Label(adv, text=lbl, style="Card.TLabel").grid(row=r, column=col * 2, sticky="w", pady=3, padx=(0, 6))
            sp = ttk.Spinbox(adv, textvariable=var, from_=lo, to=hi, increment=inc, width=8, command=self._update_range_summary)
            sp.grid(row=r, column=col * 2 + 1, sticky="w", pady=3, padx=(0, 14))
            sp.bind("<KeyRelease>", lambda _e: self._update_range_summary())
            self.adv_widgets.append(sp)

        ttk.Label(adv, text="DIS Flow:", style="Card.TLabel").grid(row=2, column=2, sticky="w", pady=3, padx=(0, 6))
        cmb_dis = ttk.Combobox(adv, textvariable=self.var_dis_preset, values=("ultrafast", "fast", "medium"), state="readonly", width=9)
        cmb_dis.grid(row=2, column=3, sticky="w", pady=3)
        self.adv_widgets.append(cmb_dis)

        # Range / Trim row
        sep = tk.Frame(c2, bg=BORDER, height=1)
        sep.pack(fill="x", pady=(8, 8))
        rng = ttk.Frame(c2, style="Card.TFrame")
        rng.pack(fill="x")
        ttk.Checkbutton(
            rng, text="Full sequence", variable=self.var_full_range, style="Card.TCheckbutton", command=self._update_range_controls
        ).pack(side="left", padx=(0, 10))
        ttk.Label(rng, text="Start:", style="Card.TLabel").pack(side="left", padx=(0, 4))
        self.sp_start = ttk.Spinbox(rng, textvariable=self.var_start_frame, from_=0, to=99999, width=7, command=self._update_range_summary)
        self.sp_start.pack(side="left", padx=(0, 8))
        ttk.Label(rng, text="End:", style="Card.TLabel").pack(side="left", padx=(0, 4))
        self.sp_end = ttk.Spinbox(rng, textvariable=self.var_end_frame, from_=1, to=99999, width=7, command=self._update_range_summary)
        self.sp_end.pack(side="left")
        self.sp_start.bind("<KeyRelease>", lambda _e: self._update_range_summary())
        self.sp_end.bind("<KeyRelease>", lambda _e: self._update_range_summary())

        ttk.Label(c2, textvariable=self.var_range_summary, style="Muted.TLabel").pack(anchor="w", pady=(5, 0))

        # === CARD 3: OUTPUT MP4 ===
        c3 = self._make_card(left, "3. Output MP4")
        out_row = ttk.Frame(c3, style="Card.TFrame")
        out_row.pack(fill="x")
        ttk.Entry(out_row, textvariable=self.var_out_mp4).pack(side="left", fill="x", expand=True, padx=(0, 6))
        ttk.Button(out_row, text="Save As...", style="Secondary.TButton", command=self._browse_output).pack(side="left")

        q_row = ttk.Frame(c3, style="Card.TFrame")
        q_row.pack(fill="x", pady=(8, 0))
        ttk.Label(q_row, text="Quality:", style="Card.TLabel").pack(side="left", padx=(0, 8))
        ttk.Combobox(
            q_row,
            textvariable=self.var_quality,
            state="readonly",
            values=(
                "Master (CRF 16, Native Res)",
                "Master + 1080p Share (Both MP4s)",
                "1080p Share (CRF 21, 12 Mbps)",
            ),
        ).pack(side="left", fill="x", expand=True)

        chk_row = ttk.Frame(c3, style="Card.TFrame")
        chk_row.pack(fill="x", pady=(8, 0))
        ttk.Checkbutton(chk_row, text="Verify MP4 decode", variable=self.var_verify, style="Card.TCheckbutton").pack(side="left", padx=(0, 14))
        ttk.Checkbutton(chk_row, text="Also save smeared PNGs", variable=self.var_keep_pngs, style="Card.TCheckbutton").pack(side="left")

        # === ACTION BUTTONS ===
        act = tk.Frame(left, bg=BG_DARK)
        act.pack(fill="x", pady=(4, 0))
        self.btn_start = ttk.Button(act, text="▶  Start Smear & Export MP4", style="Accent.TButton", command=self._start_render)
        self.btn_start.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self.btn_cancel = ttk.Button(act, text="Cancel", style="Danger.TButton", command=self._cancel_render, state="disabled")
        self.btn_cancel.pack(side="left")

        post_act = tk.Frame(left, bg=BG_DARK)
        post_act.pack(fill="x", pady=(8, 0))
        self.btn_play = ttk.Button(post_act, text="▶ Play Output MP4", style="Secondary.TButton", command=self._play_mp4, state="disabled")
        self.btn_play.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self.btn_open_dir = ttk.Button(post_act, text="Open Output Folder", style="Secondary.TButton", command=self._open_output_folder, state="disabled")
        self.btn_open_dir.pack(side="left", fill="x", expand=True)

        # === RIGHT COLUMN: PREVIEW + PROGRESS + LOG ===
        prev_outer = tk.Frame(right, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        prev_outer.pack(fill="both", expand=True, pady=(0, 10))
        prev_in = ttk.Frame(prev_outer, style="Card.TFrame", padding=(12, 10))
        prev_in.pack(fill="both", expand=True)

        prev_hdr = ttk.Frame(prev_in, style="Card.TFrame")
        prev_hdr.pack(fill="x", pady=(0, 6))
        ttk.Label(prev_hdr, text="Preview (Before / After)", style="CardTitle.TLabel").pack(side="left")
        ttk.Label(prev_hdr, textvariable=self.var_preview_caption, style="Muted.TLabel").pack(side="right")

        self.preview_label = tk.Label(
            prev_in,
            text="Browse an input image sequence folder,\nthen click 'Preview Frame' to inspect motion blur on GPU.",
            bg="#0e1015",
            fg=FG_MUTED,
            font=("Segoe UI", 10),
            anchor="center",
            height=14,
        )
        self.preview_label.pack(fill="both", expand=True)

        scrub = ttk.Frame(prev_in, style="Card.TFrame")
        scrub.pack(fill="x", pady=(8, 0))
        ttk.Label(scrub, text="Frame:", style="Card.TLabel").pack(side="left", padx=(0, 6))
        self.scale_preview = ttk.Scale(scrub, from_=0, to=100, orient="horizontal", command=self._on_scrub)
        self.scale_preview.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.lbl_scrub_val = ttk.Label(scrub, text="0", style="Card.TLabel", width=6)
        self.lbl_scrub_val.pack(side="left", padx=(0, 8))
        self.btn_preview = ttk.Button(scrub, text="Preview Frame (GPU)", style="Secondary.TButton", command=self._run_preview)
        self.btn_preview.pack(side="left")

        # Progress Card
        prog_card = self._make_card(right, "Progress")
        ttk.Label(prog_card, textvariable=self.var_status, style="Card.TLabel").pack(anchor="w")
        ttk.Progressbar(
            prog_card,
            style="Blue.Horizontal.TProgressbar",
            variable=self.var_progress_pct,
            maximum=100.0,
        ).pack(fill="x", pady=(6, 4))
        ttk.Label(prog_card, textvariable=self.var_metrics, style="Muted.TLabel").pack(anchor="w")

        # Log Card
        log_outer = tk.Frame(right, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        log_outer.pack(fill="x")
        log_in = ttk.Frame(log_outer, style="Card.TFrame", padding=(10, 8))
        log_in.pack(fill="both", expand=True)
        ttk.Label(log_in, text="Activity Log", style="CardTitle.TLabel").pack(anchor="w", pady=(0, 4))
        self.txt_log = tk.Text(
            log_in,
            height=7,
            bg="#0e1015",
            fg="#c9d3e0",
            font=("Consolas", 8),
            relief="flat",
            wrap="word",
            state="disabled",
        )
        self.txt_log.pack(fill="both", expand=True)

    # --- UI Helpers ---

    def _append_log(self, msg: str) -> None:
        def _do() -> None:
            self.txt_log.configure(state="normal")
            self.txt_log.insert("end", msg + "\n")
            self.txt_log.see("end")
            self.txt_log.configure(state="disabled")

        self.root.after(0, _do)

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        state = "disabled" if busy else "normal"
        self.btn_start.configure(state=state)
        self.btn_preview.configure(state=state)
        self.btn_cancel.configure(state="normal" if busy else "disabled")

    def _apply_preset(self) -> None:
        name = self.var_preset.get()
        is_custom = name == "Custom"
        if not is_custom and name in core.FPS_PRESETS:
            p = core.FPS_PRESETS[name]
            self.var_sub.set(p["sub"])
            self.var_k.set(p["k"])
            self.var_out_fps.set(p["out_fps"])
            self.var_flow_clamp.set(p["flow_clamp"])

        for w in self.adv_widgets:
            if isinstance(w, ttk.Combobox):
                w.configure(state="readonly" if is_custom else "disabled")
            else:
                w.configure(state="normal" if is_custom else "disabled")
        self._update_range_summary()

    def _update_range_controls(self) -> None:
        st = "disabled" if self.var_full_range.get() else "normal"
        self.sp_start.configure(state=st)
        self.sp_end.configure(state=st)
        self._update_range_summary()

    def _update_range_summary(self) -> None:
        if self.current_seq is None:
            self.var_range_summary.set("Range: Select an input folder first.")
            return
        try:
            sub = max(1, int(self.var_sub.get()))
            k = max(1, int(self.var_k.get()))
            out_fps = max(1, int(self.var_out_fps.get()))
        except Exception:
            return
        avail = self.current_seq.count // sub
        if self.var_full_range.get():
            start, end = 0, avail
        else:
            try:
                start = max(0, int(self.var_start_frame.get()))
                end = min(avail, int(self.var_end_frame.get()))
            except Exception:
                return
        n = max(0, end - start)
        dur = n / float(out_fps)
        self.var_range_summary.set(
            f"Output: {n:,} frames ({dur:.2f}s @ {out_fps} fps)  ·  {sub * k} continuous samples/frame  ·  avail={avail:,}"
        )
        self.scale_preview.configure(to=max(0, avail - 1))

    def _browse_input(self) -> None:
        folder = filedialog.askdirectory(title="Select High-FPS Image Sequence Folder", initialdir=self._last_browse_dir)
        if not folder:
            return
        self._last_browse_dir = folder
        self.var_src_dir.set(folder)
        self._scan_input_folder(Path(folder))

    def _scan_input_folder(self, folder: Path) -> None:
        try:
            seqs = core.scan_sequences(folder)
        except Exception as exc:
            messagebox.showerror("Scan Error", str(exc))
            return

        if not seqs:
            self.sequences = []
            self.current_seq = None
            self.cmb_seq["values"] = []
            self.var_seq_choice.set("")
            self.var_seq_info.set("No numbered image sequences (.png/.jpg/.tga/.tif) found in that folder.")
            return

        self.sequences = seqs
        labels = [f"{s.prefix}*{s.ext}  ({s.count:,} frames, {s.width}x{s.height})" for s in seqs]
        self.cmb_seq["values"] = labels
        self.cmb_seq.current(0)
        self._select_sequence(0)

    def _on_seq_selected(self, _event=None) -> None:
        idx = self.cmb_seq.current()
        if 0 <= idx < len(self.sequences):
            self._select_sequence(idx)

    def _select_sequence(self, idx: int) -> None:
        seq = self.sequences[idx]
        self.current_seq = seq
        miss_txt = "0 missing" if seq.missing_count == 0 else f"WARNING: {seq.missing_count} missing!"
        self.var_seq_info.set(
            f"Detected: {seq.count:,} frames [{seq.first_index}..{seq.last_index}]  |  {seq.width}×{seq.height}  |  {miss_txt}"
        )
        # Auto-suggest preset based on folder name if 90/120/240 is mentioned
        low = seq.folder.name.lower()
        if "90" in low:
            self.var_preset.set("90 fps -> 30 fps")
        elif "240" in low:
            self.var_preset.set("240 fps -> 30 fps")
        elif "120" in low:
            self.var_preset.set("120 fps -> 30 fps")
        self._apply_preset()

        avail = seq.count // max(1, int(self.var_sub.get()))
        self.var_start_frame.set(0)
        self.var_end_frame.set(avail)
        self._update_range_summary()

        # Auto-fill default MP4 path next to input folder
        out_name = f"{seq.folder.name}_flowsmear_{int(self.var_out_fps.get())}fps.mp4"
        self.var_out_mp4.set(str(seq.folder.parent / out_name))

        # Show raw first frame in preview immediately
        mid = min(avail - 1, max(0, avail // 2))
        self.scale_preview.set(mid)
        self.var_preview_idx.set(mid)
        self.lbl_scrub_val.configure(text=str(mid))
        try:
            raw = cv2.imread(str(seq.frames[min(mid * int(self.var_sub.get()), seq.count - 1)][1]), cv2.IMREAD_COLOR)
            if raw is not None:
                pw = max(560, self.preview_label.winfo_width() - 12)
                ph = max(280, self.preview_label.winfo_height() - 12)
                self._preview_tk = bgr_to_tk_image(raw, pw, ph, label=f"RAW frame {mid} (click Preview Frame for GPU smear)")
                self.preview_label.configure(image=self._preview_tk, text="")
                self.var_preview_caption.set(f"Frame {mid} (raw)")
        except Exception:
            pass
        self._append_log(f"Loaded sequence: {seq.prefix} ({seq.count:,} frames, {seq.width}x{seq.height})")

    def _browse_output(self) -> None:
        initial = self.var_out_mp4.get() or str(Path(self._last_browse_dir) / "output_flowsmear_30fps.mp4")
        p = filedialog.asksaveasfilename(
            title="Save Output MP4 As",
            defaultextension=".mp4",
            initialdir=str(Path(initial).parent),
            initialfile=Path(initial).name,
            filetypes=[("MP4 Video", "*.mp4"), ("All Files", "*.*")],
        )
        if p:
            self.var_out_mp4.set(p)

    def _on_scrub(self, val: str) -> None:
        idx = int(float(val))
        self.var_preview_idx.set(idx)
        self.lbl_scrub_val.configure(text=str(idx))

    def _run_preview(self) -> None:
        if self.current_seq is None:
            messagebox.showinfo("No Input", "Please select an input image sequence folder first.")
            return
        if self._busy:
            return
        seq = self.current_seq
        idx = int(self.var_preview_idx.get())
        sub = int(self.var_sub.get())
        k = int(self.var_k.get())
        clamp = float(self.var_flow_clamp.get())
        cut = float(self.var_cut_thresh.get())
        dis_preset = self.var_dis_preset.get()

        self._set_busy(True)
        self.var_status.set(f"Rendering single-frame GPU preview for frame {idx}...")

        def _job() -> None:
            try:
                raw, smeared, elapsed = core.preview_single_frame(
                    seq, idx, sub=sub, k_steps=k, flow_clamp=clamp, cut_threshold=cut, dis_preset=dis_preset
                )

                def _show() -> None:
                    pw = max(620, self.preview_label.winfo_width() - 12)
                    ph = max(290, self.preview_label.winfo_height() - 12)
                    self._preview_tk = make_side_by_side(raw, smeared, pw, ph)
                    self.preview_label.configure(image=self._preview_tk, text="")
                    self.var_preview_caption.set(f"Frame {idx}  ·  SUB={sub}, K={k}, clamp={clamp:g}  ({elapsed:.2f}s)")
                    self.var_status.set(f"Preview ready for frame {idx} ({elapsed:.2f}s).")
                    self._set_busy(False)

                self.root.after(0, _show)
                self._append_log(f"Preview frame {idx}: done in {elapsed:.2f}s (SUB={sub}, K={k}, clamp={clamp:g})")
            except Exception as exc:
                self.root.after(0, lambda: (self._set_busy(False), messagebox.showerror("Preview Error", str(exc))))

        threading.Thread(target=_job, daemon=True).start()

    def _quality_key(self) -> str:
        q = self.var_quality.get()
        if "Both" in q:
            return "both"
        if "1080p Share" in q:
            return "share"
        return "master"

    def _start_render(self) -> None:
        if self.current_seq is None:
            messagebox.showinfo("No Input", "Please select an input image sequence folder first.")
            return
        out_str = self.var_out_mp4.get().strip()
        if not out_str:
            messagebox.showinfo("No Output", "Please choose an output MP4 file path.")
            return

        sub = int(self.var_sub.get())
        k = int(self.var_k.get())
        out_fps = int(self.var_out_fps.get())
        start_f = 0 if self.var_full_range.get() else int(self.var_start_frame.get())
        end_f = -1 if self.var_full_range.get() else int(self.var_end_frame.get())

        cfg = core.SmearJobConfig(
            src_dir=self.current_seq.folder,
            output_mp4=Path(out_str),
            prefix=self.current_seq.prefix,
            out_fps=out_fps,
            sub=sub,
            k_steps=k,
            flow_clamp=float(self.var_flow_clamp.get()),
            cut_threshold=float(self.var_cut_thresh.get()),
            dis_preset=self.var_dis_preset.get(),
            quality_mode=self._quality_key(),
            start_out=start_f,
            end_out=end_f,
            keep_pngs=bool(self.var_keep_pngs.get()),
            verify_decode=bool(self.var_verify.get()),
        )

        self.cancel_event.clear()
        self._set_busy(True)
        self.btn_play.configure(state="disabled")
        self.btn_open_dir.configure(state="disabled")
        self.var_progress_pct.set(0.0)
        self.var_status.set("Running GPU optical-flow smear & streaming to MP4...")
        self._append_log("─" * 60)

        def _on_progress(done: int, total: int, spf: float, eta_s: float, cuts: int, thumb: np.ndarray | None) -> None:
            pct = (100.0 * done) / max(total, 1)

            def _ui() -> None:
                self.var_progress_pct.set(pct)
                self.var_metrics.set(
                    f"{done:,} / {total:,} frames ({pct:.1f}%)  |  {spf:.3f} s/frame  |  ETA {eta_s/60.0:.1f} min  |  Cuts: {cuts}"
                )
                if thumb is not None:
                    pw = max(620, self.preview_label.winfo_width() - 12)
                    ph = max(290, self.preview_label.winfo_height() - 12)
                    self._preview_tk = bgr_to_tk_image(thumb, pw, ph, label=f"RENDERING {done}/{total}")
                    self.preview_label.configure(image=self._preview_tk, text="")
                    self.var_preview_caption.set(f"Live output {done:,} / {total:,}")

            self.root.after(0, _ui)

        def _worker() -> None:
            try:
                res = core.run_smear_pipeline(
                    cfg,
                    seq=self.current_seq,
                    cancel_event=self.cancel_event,
                    on_progress=_on_progress,
                    on_log=self._append_log,
                )

                def _done_ui() -> None:
                    self._set_busy(False)
                    if res.get("cancelled"):
                        self.var_status.set("Cancelled.")
                        return
                    self.var_progress_pct.set(100.0)
                    self.last_output_mp4 = cfg.output_mp4
                    self.btn_play.configure(state="normal")
                    self.btn_open_dir.configure(state="normal")
                    outs = ", ".join(f"{Path(o['path']).name} ({o['size_mb']} MB)" for o in res.get("outputs", []))
                    self.var_status.set(f"Complete in {res['elapsed_sec']:.1f}s!  →  {outs}")
                    messagebox.showinfo("Export Complete", f"MP4 exported & verified!\n\n{outs}")

                self.root.after(0, _done_ui)
            except Exception as exc:
                self._append_log(f"ERROR: {exc}")
                self.root.after(
                    0,
                    lambda: (
                        self._set_busy(False),
                        self.var_status.set(f"Error: {exc}"),
                        messagebox.showerror("Render Failed", str(exc)),
                    ),
                )

        self.worker_thread = threading.Thread(target=_worker, daemon=True)
        self.worker_thread.start()

    def _cancel_render(self) -> None:
        if self._busy:
            self.cancel_event.set()
            self.var_status.set("Cancelling... waiting for active frame to finish.")
            self._append_log("Cancel requested...")

    def _play_mp4(self) -> None:
        if self.last_output_mp4 and self.last_output_mp4.is_file():
            os.startfile(str(self.last_output_mp4))

    def _open_output_folder(self) -> None:
        target = self.last_output_mp4.parent if self.last_output_mp4 else Path(self.var_out_mp4.get()).parent
        if target.is_dir():
            os.startfile(str(target))

    def _on_close(self) -> None:
        if self._busy:
            if not messagebox.askyesno("Render In Progress", "A smear export is currently running. Cancel and close?"):
                return
            self.cancel_event.set()
        self.root.destroy()


def main() -> None:
    enable_windows_dpi_awareness()
    root = tk.Tk()
    FlowSmearApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
