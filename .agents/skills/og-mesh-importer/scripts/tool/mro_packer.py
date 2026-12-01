#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
MRO Packer - pack Metallic + Specular into a single channel of an MRO texture.

GUI  : drag & drop an MRO map and a Specular map, preview, then overwrite the
       original MRO in place (original is backed up first).
CLI  : MRO_Packer.exe --mro X_MRO.png --spec X_Spec.png --in-place

All value math is raw data space (no sRGB/linear conversion), matching a Nuke
script running with OCIO off.
"""

from __future__ import annotations

APP_NAME = "MRO Packer"
APP_VERSION = "1.10.0"
BACKUP_SUFFIX = "_backup_"
LOG_NAME = "_mro_packer_backups.json"

import argparse
import json
import os
import queue
import re
import shutil
import sys
import threading
import time
import traceback
import unicodedata
from dataclasses import dataclass, asdict, replace
from datetime import datetime
from typing import Optional

import numpy as np
from PIL import Image, PngImagePlugin

import tkinter as tk
from tkinter import ttk, filedialog, messagebox

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD
    _HAVE_DND = True
except Exception:                                    # drop targets degrade to click-to-browse
    _HAVE_DND = False

IMG_EXTS = (".png", ".tga", ".tif", ".tiff", ".jpg", ".jpeg", ".bmp", ".exr", ".webp")
CHAN_CHOICES = ("R", "G", "B", "Luma", "Max")


# --------------------------------------------------------------------------- #
#  Localisation
# --------------------------------------------------------------------------- #
# English source strings are the lookup keys rather than invented symbols like
# "btn.pack_overwrite". Two reasons, both learned the hard way retrofitting
# i18n onto an app that already existed:
#   * A missing translation degrades to readable English instead of a raw key
#     leaking into the UI. With symbolic keys, one typo shows the user
#     "btn.pack_overwirte".
#   * The diff stays mechanical - text="Dry run" becomes text=t("Dry run") -
#     so wrapping ~200 strings cannot quietly change what any of them say.
#
# Interpolation uses str.format with NAMED fields, never f-strings: the
# translator has to be free to reorder them, and Chinese word order routinely
# differs from English.

LANGS = ("en", "zh")
LANG_LABELS = {"auto": "Auto / 自动", "en": "English", "zh": "中文"}

_LANG = "en"

# Filled in from i18n_zh.py at import time. Kept in a separate module because
# it is pure data and would otherwise be the single largest thing in this file.
TRANSLATIONS: dict = {}


def detect_system_lang() -> str:
    """Best guess at the OS UI language, as one of LANGS.

    Order matters. The Win32 UI language is the setting that actually controls
    what language the rest of the user's applications are in, so it is checked
    first; locale.getdefaultlocale() reflects the *regional format* setting,
    which is a different preference and is often en-US on machines running a
    Chinese UI. Environment variables are last and mostly matter on non-Windows.
    """
    # 1. Windows UI language.
    if sys.platform == "win32":
        try:
            import ctypes
            for fn in ("GetUserDefaultUILanguage", "GetUserDefaultLangID"):
                try:
                    langid = getattr(ctypes.windll.kernel32, fn)()
                except Exception:
                    continue
                # Primary language ID is the low 10 bits. 0x04 == Chinese,
                # covering zh-CN / zh-TW / zh-HK / zh-SG alike.
                if langid and (langid & 0x3FF) == 0x04:
                    return "zh"
                if langid:
                    return "en"
        except Exception:
            pass

    # 2. Standard library locale.
    try:
        import locale
        name = ""
        try:
            name = locale.getlocale()[0] or ""
        except Exception:
            name = ""
        if not name:
            try:                                  # deprecated in 3.11+, still useful
                name = (locale.getdefaultlocale()[0] or "")
            except Exception:
                name = ""
        if name.lower().replace("-", "_").startswith("zh"):
            return "zh"
        if name:
            return "en"
    except Exception:
        pass

    # 3. POSIX environment.
    for var in ("LC_ALL", "LC_MESSAGES", "LANG", "LANGUAGE"):
        val = os.environ.get(var, "")
        if val:
            return "zh" if val.lower().startswith("zh") else "en"

    return "en"


def resolve_lang(pref: str) -> str:
    """Turn a stored preference ('auto' / 'en' / 'zh') into a concrete language."""
    if pref in LANGS:
        return pref
    return detect_system_lang()


def set_lang(code: str) -> str:
    global _LANG
    _LANG = code if code in LANGS else "en"
    return _LANG


def get_lang() -> str:
    return _LANG


def t(s: str, /, **kw) -> str:
    """Translate `s` into the active language, then apply named formatting.

    Falls back to the English source on any missing key, and falls back to the
    *unformatted* string if formatting raises - a broken placeholder in one
    translated line should not take the whole window down.

    `s` is positional-only (the `/`) for a reason: without it, any translatable
    string containing a {s} placeholder collides with this parameter and raises
    "t() got multiple values for argument 's'". That is a crash at the call site
    of a *message*, i.e. usually on an error path, which is the worst place to
    find it. The marker makes the whole class of collision impossible, so
    placeholders can be named for what they mean instead of dodging this name.
    """
    out = s
    if _LANG != "en":
        out = TRANSLATIONS.get(_LANG, {}).get(s, s)
    if kw:
        try:
            return out.format(**kw)
        except Exception:
            try:
                return s.format(**kw)
            except Exception:
                return out
    return out


def tpad(s: str, width: int = 13) -> str:
    """Translate `s`, then pad it to a fixed DISPLAY width.

    For the monospaced diagnostics block, which is read as a table and so needs
    its columns to line up. len() is the wrong ruler once a label is Chinese: a
    CJK glyph takes two cells in Consolas, so a len()-padded Chinese label would
    push the rest of its row half a column to the right and the table would
    visibly stagger. East-Asian 'W'/'F' widths count as two cells.
    """
    out = t(s)
    cells = sum(2 if unicodedata.east_asian_width(c) in ("W", "F") else 1
                for c in out)
    return out + " " * max(1, width - cells)


def _load_translations():
    """Attach the catalog, tolerating its absence.

    The app must still start if the catalog is missing or malformed - it just
    stays in English. Packaging a GUI tool that refuses to launch because a
    translation file failed to import would be a bad trade.

    The import itself is at module top level (below), not in here: PyInstaller
    resolves imports by static analysis and does not reliably follow one buried
    in a function body, which would silently ship an exe with no Chinese in it.
    """
    global TRANSLATIONS
    TRANSLATIONS = {"zh": _ZH_CATALOG or {}}


try:
    from i18n_zh import ZH as _ZH_CATALOG
except Exception:                                    # stay English rather than fail to start
    _ZH_CATALOG = {}

_load_translations()


# --------------------------------------------------------------------------- #
#  Metal albedo reference chart
# --------------------------------------------------------------------------- #
# Studio reference chart of measured metal base colours, in LINEAR space.
# Real metals are bright: the darkest entry in the whole chart is black
# chromium at 0.1836, and everything else sits well above it. A metal area
# painted darker than this cannot be any of these materials, which in practice
# means the basecolor was authored as if it were a dielectric - the usual
# cause being baked-in shadow or an "it looked right in the viewport" tweak.
#
# Defined up here, above PackSettings, because the dataclass field defaults
# read MIN_METAL_ALBEDO / METAL_MASK_THRESHOLD at class-creation time.
#
# (name_en, name_zh, R, G, B)
METAL_ALBEDO = (
    ("Aluminum",             "铝",       0.911400, 0.913400, 0.911800),
    ("Aluminum_Matte",       "哑光铝",   0.911400, 0.913400, 0.911800),
    ("Aluminum_Rough",       "粗糙铝",   0.911400, 0.913400, 0.911800),
    ("Aluminum_Wear",        "磨损铝",   0.911400, 0.913400, 0.911800),
    ("Brass",                "黄铜",     0.845000, 0.737700, 0.481600),
    ("Brass_Matte",          "哑光黄铜", 0.865400, 0.786800, 0.493400),
    ("Brass_Rough",          "粗糙黄铜", 0.845200, 0.737700, 0.481600),
    ("Cast_Iron",            "铸铁",     0.599100, 0.587800, 0.572800),
    ("Chromium",             "铬",       0.642800, 0.651200, 0.661600),
    ("Chromium_Black",       "黑铬",     0.183629, 0.186029, 0.189000),
    ("Chromium_Black_Matte", "哑光黑铬", 0.183629, 0.186029, 0.189000),
    ("Chromium_Black_Rough", "粗糙黑铬", 0.183629, 0.186029, 0.189000),
    ("Chromium_Matte",       "哑光铬",   0.642800, 0.651200, 0.661600),
    ("Chromium_Rough",       "粗糙铬",   0.642800, 0.651200, 0.661600),
    ("Chromium_Wear",        "磨损铬",   0.642800, 0.651200, 0.661600),
    ("Copper",               "铜",       0.878200, 0.620600, 0.549900),
    ("Copper_Matte",         "哑光铜",   0.914400, 0.785400, 0.627300),
    ("Copper_Rough",         "粗糙铜",   0.878200, 0.620600, 0.549900),
    ("Gold",                 "金",       0.917900, 0.772000, 0.384800),
    ("Gold_Matte",           "哑光金",   0.946300, 0.839000, 0.347600),
    ("Gold_Rough",           "粗糙金",   0.917900, 0.772000, 0.384800),
    ("Silver",               "银",       0.938600, 0.913200, 0.836600),
    ("Silver_Matte",         "哑光银",   0.938600, 0.913200, 0.836600),
    ("Silver_Rough",         "粗糙银",   0.938600, 0.913200, 0.836600),
    ("Silver_Wear",          "磨损银",   0.938600, 0.913200, 0.836600),
    ("Steel",                "钢",       0.599100, 0.587800, 0.572800),
    ("Steel_Matte",          "哑光钢",   0.629800, 0.614100, 0.591100),
    ("Steel_Rough",          "粗糙钢",   0.599100, 0.587800, 0.572800),
    ("Titanium",             "钛",       0.538200, 0.529400, 0.511600),
    ("Titanium_Dark",        "深钛",     0.338000, 0.332473, 0.321295),
    ("Zinc_Spangle",         "锌花",     0.819700, 0.844200, 0.859900),
)


def _lum709(r, g, b) -> float:
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


# Luminance of the darkest chart entry. Using luminance (not the darkest single
# channel) keeps a strongly tinted-but-legal metal like gold from tripping the
# check on its weak blue channel.
MIN_METAL_ALBEDO = min(_lum709(r, g, b) for _n, _z, r, g, b in METAL_ALBEDO)
DARKEST_METAL = min(METAL_ALBEDO, key=lambda e: _lum709(*e[2:]))
METAL_MASK_THRESHOLD = 0.5      # metallic >= this counts as metal
METAL_FAIL_TOLERANCE = 0.005    # fraction of metal area allowed to fail



# --------------------------------------------------------------------------- #
#  Settings
# --------------------------------------------------------------------------- #
@dataclass
class PackSettings:
    mode: str = "zone"              # zone | add
    # --- linked split: one slider drives both bands (advanced mode) --------- #
    # Defaults ship as the STUDIO S-channel convention, which is stated in
    # Photoshop levels and is therefore absolute: link_split is off and the four
    # edges below are the PS 180-255 / 115-140 bands converted to floats.
    # Changing these defaults changes the shader constants, so don't drift them.
    link_split: bool = False
    split: float = 0.50            # boundary: metal gets [split..1], spec gets [0..split-guard]
    guard: float = 0.01            # dead zone between the bands so decoding is unambiguous
    # --- manual band edges: used when link_split is False --- #
    metal_lo: float = 180.0 / 255.0      # PS 180
    metal_hi: float = 255.0 / 255.0      # PS 255
    spec_lo: float = 115.0 / 255.0       # PS 115
    spec_hi: float = 140.0 / 255.0       # PS 140
    metal_threshold: float = 0.50
    metal_remap: bool = False       # legacy shorthand for metal_in = [threshold..1]
    # --- source-range normalisation -------------------------------------- #
    # The band is filled from the ACTUAL data range instead of the nominal
    # 0..1, so no output levels are wasted. This is a remap, never a clamp:
    # with auto range the true min/max are used, so nothing can fall outside.
    metal_auto_range: bool = True
    metal_in_lo: float = 0.0
    metal_in_hi: float = 1.0
    spec_auto_range: bool = True
    spec_in_lo: float = 0.0
    spec_in_hi: float = 1.0
    auto_percentile: float = 0.0    # 0 = true min/max (lossless). >0 clips outliers.
    metal_channel: str = "R"
    spec_channel: str = "R"
    out_channel: str = "R"
    invert_spec: bool = False
    multiply: float = 1.0
    offset: float = 0.0
    gamma: float = 1.0
    clamp: bool = True
    bit_depth: int = 8              # 8 | 16
    backup: bool = True
    keep_backups: int = 10
    # --- metal albedo validation ------------------------------------------ #
    # Compares the basecolor under the metallic mask against the studio metal
    # chart. On by default: it only ever fires when a map is genuinely wrong,
    # and a silent default-off check is a check nobody runs.
    check_albedo: bool = True
    albedo_block: bool = True       # True = refuse to pack, False = warn only
    albedo_mask_threshold: float = METAL_MASK_THRESHOLD
    albedo_floor: float = -1.0      # <0 = use MIN_METAL_ALBEDO from the chart
    albedo_srgb: bool = True        # basecolor is sRGB-encoded, linearise it
    albedo_tolerance: float = METAL_FAIL_TOLERANCE

    def albedo_floor_value(self) -> float:
        return MIN_METAL_ALBEDO if self.albedo_floor < 0 else self.albedo_floor

    def resolved(self) -> "PackSettings":
        """Apply the linked split to the band edges. Always pack with this."""
        if not self.link_split:
            return self
        return replace(self,
                       metal_lo=round(self.split, 6),
                       metal_hi=1.0,
                       spec_lo=0.0,
                       spec_hi=round(max(0.0, self.split - self.guard), 6))

    def decode_threshold(self) -> float:
        """Value the shader must compare against to tell the two bands apart."""
        r = self.resolved()
        return round((r.spec_hi + r.metal_lo) / 2.0, 6)

    def band_levels(self, bit_depth: int = 8) -> tuple:
        """(metal levels, spec levels) available at this bit depth."""
        r = self.resolved()
        n = (1 << bit_depth) - 1
        return (int(round((r.metal_hi - r.metal_lo) * n)) + 1,
                int(round((r.spec_hi - r.spec_lo) * n)) + 1)

    def bands_ps(self) -> tuple:
        """Band edges in Photoshop 0-255 units: (m_lo, m_hi, s_lo, s_hi)."""
        r = self.resolved()
        return (unit_to_ps(r.metal_lo), unit_to_ps(r.metal_hi),
                unit_to_ps(r.spec_lo), unit_to_ps(r.spec_hi))


DEFAULT_SETTINGS = PackSettings()


# --------------------------------------------------------------------------- #
#  Photoshop 0-255 units
# --------------------------------------------------------------------------- #
# Texture artists specify conventions in Photoshop levels ("metal 180-255"), not
# in normalised floats. Converting by hand is where a convention quietly breaks,
# so the tool speaks both and always shows the PS numbers next to the floats.
def ps_to_unit(v: float) -> float:
    return float(v) / 255.0


def unit_to_ps(v: float) -> int:
    return int(round(float(v) * 255.0))


def bands_from_ps(metal_lo, metal_hi, spec_lo, spec_hi) -> dict:
    """PackSettings kwargs for explicit Photoshop-level bands."""
    return dict(link_split=False,
                metal_lo=ps_to_unit(metal_lo), metal_hi=ps_to_unit(metal_hi),
                spec_lo=ps_to_unit(spec_lo), spec_hi=ps_to_unit(spec_hi))


# Named studio conventions. The shader constants must match whatever is chosen
# here, so these are documented values, not suggestions to tweak per asset.
CONVENTIONS = {
    "studio": {
        "label": "Studio S-channel (PS metal 180-255, spec 115-140)",
        "bands_ps": (180, 255, 115, 140),
        "note": ("Studio S-channel convention. Specular gets 26 levels, so source "
                 "range remapping is effectively mandatory here."),
    },
    "even": {
        "label": "Even 50/50 split",
        "bands_ps": None,
        "note": "Balanced default; maximum precision for both signals.",
    },
}


def apply_convention(st: "PackSettings", name: str) -> "PackSettings":
    c = CONVENTIONS.get(name)
    if not c:
        raise ValueError(f"unknown convention {name!r}; "
                         f"choose from {', '.join(CONVENTIONS)}")
    if c["bands_ps"] is None:
        return replace(st, link_split=True, split=0.50)
    return replace(st, **bands_from_ps(*c["bands_ps"]))



# --------------------------------------------------------------------------- #
#  Core math
# --------------------------------------------------------------------------- #
def extract_channel(arr: np.ndarray, chan: str) -> np.ndarray:
    """arr: float32 HxWxC (C>=1) in 0..1 -> float32 HxW"""
    c = arr.shape[2] if arr.ndim == 3 else 1
    if arr.ndim == 2:
        arr = arr[..., None]
        c = 1
    if chan == "R":
        return arr[..., 0].astype(np.float32)
    if chan == "G":
        return arr[..., min(1, c - 1)].astype(np.float32)
    if chan == "B":
        return arr[..., min(2, c - 1)].astype(np.float32)
    if chan == "Luma":
        r = arr[..., 0].astype(np.float32)
        g = arr[..., min(1, c - 1)].astype(np.float32)
        b = arr[..., min(2, c - 1)].astype(np.float32)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
    if chan == "Max":
        return arr[..., : min(3, c)].astype(np.float32).max(axis=-1)
    return arr[..., 0].astype(np.float32)


def _measure_range(data: np.ndarray, pct: float, fallback=(0.0, 1.0)):
    """Actual value range of `data`. pct>0 trims that percentile off each end."""
    if data.size == 0:
        return fallback
    if pct and pct > 0:
        lo, hi = np.percentile(data, [pct, 100.0 - pct])
    else:
        lo, hi = data.min(), data.max()
    lo, hi = float(lo), float(hi)
    if hi - lo < 1e-6:          # flat channel: remapping would divide by ~0
        return lo, lo + 1.0
    return lo, hi


def _normalize(x: np.ndarray, lo: float, hi: float) -> np.ndarray:
    """Remap [lo..hi] -> [0..1]. The clamp only catches percentile-trimmed outliers."""
    return np.clip((x - lo) / max(1e-6, hi - lo), 0.0, 1.0)


def spec_from_basecolor(arr: np.ndarray, pct: float = 0.0) -> tuple:
    """Derive a stand-in specular map from a basecolor / diffuse map.

    Greyscale by Rec.709 luminance, then normalise by the measured range so the
    result fills 0..1 and the band remap downstream has the full signal to work
    with. Returns (float32 HxW, note).

    This is a FALLBACK, not a correct specular map: basecolor encodes albedo,
    not reflectance, so dark paint becomes low spec and light paint becomes high
    spec, which is physically wrong for most materials (a black glossy tile and
    a white chalky wall get the same treatment in reverse). It is a reasonable
    placeholder to get an asset into engine, and the caller must label it as
    derived so nobody mistakes it for authored data.
    """
    lum = extract_channel(arr, "Luma")
    lo, hi = _measure_range(lum, pct)
    out = _normalize(lum, lo, hi)
    return out.astype(np.float32), (f"derived from basecolor luminance "
                                    f"(src {unit_to_ps(lo)}-{unit_to_ps(hi)} PS)")


# --------------------------------------------------------------------------- #
#  Metal albedo validation
# --------------------------------------------------------------------------- #
def srgb_to_linear(x: np.ndarray) -> np.ndarray:
    """sRGB EOTF. The chart is linear; 8-bit basecolor PNGs are not.

    Skipping this step is not a rounding difference - it changes the verdict.
    Raw 0.1857 in the file decodes to only ~0.029 linear, so comparing stored
    values straight against the chart would pass textures that are six times
    too dark to be metal.
    """
    x = np.clip(x.astype(np.float32), 0.0, 1.0)
    return np.where(x <= 0.04045, x / 12.92,
                    np.power((x + 0.055) / 1.055, 2.4)).astype(np.float32)


def linear_to_srgb(v: float) -> float:
    """Inverse EOTF, scalar. Used only to report numbers back in the units the
    artist actually works in - a linear 0.1857 floor is PS level 119 on screen,
    and telling them "47" would send them the wrong way."""
    v = min(1.0, max(0.0, float(v)))
    return v * 12.92 if v <= 0.0031308 else 1.055 * (v ** (1.0 / 2.4)) - 0.055


def linear_to_ps(v: float) -> int:
    """Linear value -> the Photoshop 0-255 level it appears as in an sRGB file."""
    return unit_to_ps(linear_to_srgb(v))



def check_metal_albedo(metal: np.ndarray, basecolor: np.ndarray,
                       threshold: float = METAL_MASK_THRESHOLD,
                       floor: float = None,
                       assume_srgb: bool = True,
                       tolerance: float = METAL_FAIL_TOLERANCE) -> dict:
    """Verify the metal areas of a basecolor map are bright enough to be metal.

    `metal` is the UNCOMBINED metallic map (HxW float 0..1) - it defines WHERE
    the metal is. `basecolor` is the diffuse/albedo map (HxWx3 or HxW) - it
    defines HOW BRIGHT that metal is. A pixel fails when the metallic map calls
    it metal but the basecolor there is darker than the darkest real metal.

    Returns a dict, always; `ok` False means the caller should raise/report.
    `checked` False means the inputs did not permit a verdict, which is NOT a
    failure - it must not be reported as if the texture were bad.
    """
    floor = MIN_METAL_ALBEDO if floor is None else floor
    # PS levels are reported in sRGB, because that is what the artist sees on
    # the Info palette - reporting the raw linear number as a level would send
    # them to a value ~2.5x too dark.
    res = {"ok": True, "checked": False, "reason": "",
           "floor": floor, "threshold": threshold, "srgb": assume_srgb,
           "metal_px": 0, "total_px": 0, "fail_px": 0, "fail_pct": 0.0,
           "min_lum": None, "mean_lum": None, "tolerance": tolerance,
           "floor_ps": linear_to_ps(floor) if assume_srgb else unit_to_ps(floor),
           "min_ps": None,
           "darkest_ref": DARKEST_METAL[0], "darkest_ref_zh": DARKEST_METAL[1]}


    if metal is None or basecolor is None:
        res["reason"] = "needs both a metallic map and a basecolor map"
        return res
    if metal.shape[:2] != basecolor.shape[:2]:
        res["reason"] = (f"size mismatch: metallic {metal.shape[1]}x{metal.shape[0]}"
                         f" vs basecolor {basecolor.shape[1]}x{basecolor.shape[0]}")
        return res

    mask = metal >= threshold
    res["total_px"] = int(mask.size)
    res["metal_px"] = int(mask.sum())
    res["checked"] = True
    if res["metal_px"] == 0:
        res["reason"] = "no metal pixels found (metallic map is all below threshold)"
        return res

    bc = basecolor[..., :3] if basecolor.ndim == 3 else basecolor[..., None]
    lin = srgb_to_linear(bc) if assume_srgb else bc.astype(np.float32)
    if lin.shape[-1] >= 3:
        lum = (0.2126 * lin[..., 0] + 0.7152 * lin[..., 1] + 0.0722 * lin[..., 2])
    else:
        lum = lin[..., 0]

    metal_lum = lum[mask]
    bad = metal_lum < floor
    res["fail_px"] = int(bad.sum())
    res["fail_pct"] = float(res["fail_px"]) / float(res["metal_px"]) * 100.0
    res["min_lum"] = float(metal_lum.min())
    res["mean_lum"] = float(metal_lum.mean())
    res["min_ps"] = linear_to_ps(res["min_lum"]) if assume_srgb else unit_to_ps(res["min_lum"])
    # A handful of stray pixels along a mask edge is antialiasing, not an
    # authoring mistake; anything above the tolerance is a real dark patch.
    res["ok"] = res["fail_pct"] <= tolerance * 100.0
    return res


class AlbedoError(ValueError):
    """Raised when metal areas of the basecolor are too dark to be any metal.

    Carries the full result dict so callers can show the numbers rather than
    just a string, and subclasses ValueError so existing `except ValueError`
    handlers in the GUI/CLI keep working.
    """

    def __init__(self, res: dict):
        self.res = res
        super().__init__(albedo_report(res))


def albedo_gate(st, metal_mask, basecolor, mask_source: str = ""):
    """THE metal-albedo gate. Every write path must call this, or not at all.

    It exists as a single function precisely because the first version of this
    feature was bolted onto `process_asset` only, while the GUI's single-asset
    path wrote through `_do_write` and never checked anything - the headline
    feature was silently dead on the most common path. One function is the only
    way to stop that recurring; call sites cannot be forgotten if there is just
    one thing to call.

    Never returns None: a result with `checked` False means no verdict was
    possible, and the caller MUST surface it, because silence reads as "passed".
    Raises AlbedoError when it fails and st.albedo_block is set.
    """
    def _skipped(reason):
        return {"ok": True, "checked": False, "reason": reason,
                "metal_px": 0, "total_px": 0, "fail_px": 0, "fail_pct": 0.0,
                "min_lum": None, "min_ps": None, "floor": st.albedo_floor_value(),
                "floor_ps": linear_to_ps(st.albedo_floor_value())
                if st.albedo_srgb else unit_to_ps(st.albedo_floor_value()),
                "darkest_ref": DARKEST_METAL[0], "darkest_ref_zh": DARKEST_METAL[1],
                "mask_source": mask_source}

    if not st.check_albedo:
        return _skipped("check disabled")
    if metal_mask is None:
        return _skipped("no metallic map")
    if basecolor is None:
        return _skipped("no basecolor map")

    res = check_metal_albedo(metal_mask, basecolor,
                             threshold=st.albedo_mask_threshold,
                             floor=st.albedo_floor_value(),
                             assume_srgb=st.albedo_srgb,
                             tolerance=st.albedo_tolerance)
    res["mask_source"] = mask_source
    if not res["ok"] and st.albedo_block:
        raise AlbedoError(res)
    return res


def stamp_albedo(rec: dict, albedo: dict) -> None:
    """Write a check verdict (and any override) into a sidecar record.

    Shared by all three write paths for the same reason `albedo_gate` is: the
    sidecar is the only surviving evidence of whether a shipped texture was
    ever validated, and three copies of this would drift apart.

    An override is recorded whenever the check ran, failed, and the write still
    happened - which covers both --albedo-warn-only and a GUI override. "Was
    this checked?" and "was this knowingly shipped anyway?" have to stay
    different questions.
    """
    if not albedo:
        return
    rec["albedo_check"] = {
        "ok": bool(albedo.get("ok")),
        "checked": bool(albedo.get("checked")),
        "floor_linear": albedo.get("floor"),
        "reference": albedo.get("darkest_ref"),
        "metal_px": albedo.get("metal_px"),
        "fail_px": albedo.get("fail_px"),
        "min_linear": albedo.get("min_lum"),
        "srgb_input": albedo.get("srgb"),
        "reason": albedo.get("reason", ""),
        "mask_source": albedo.get("mask_source", ""),
    }
    if albedo.get("checked") and not albedo.get("ok"):
        rec["albedo_override"] = {
            "time": datetime.now().isoformat(timespec="seconds"),
            "floor_linear": albedo.get("floor"),
            "min_linear": albedo.get("min_lum"),
            "fail_px": albedo.get("fail_px"),
            "metal_px": albedo.get("metal_px"),
            "note": "Shipped with metal darker than the reference floor, with the "
                    "block disabled or overridden by the user.",
        }
    else:
        rec.pop("albedo_override", None)


def albedo_verdict(res: dict) -> str:
    """PASS / FAIL / NOT CHECKED - one word, for logs and row status.

    A skipped check has to be named as a skip. Reporting nothing at all is what
    made a dead feature look like a working one.
    """
    if not res:
        return "NOT CHECKED"
    if not res.get("checked"):
        return "NOT CHECKED"
    if res.get("metal_px", 0) == 0:
        return "NO METAL"
    return "PASS" if res.get("ok") else "FAIL"


def previously_packed(mro_path: str) -> bool:
    """True when this MRO was already packed by this tool.

    Matters because the metal mask normally comes from MRO.R, and once packed,
    MRO.R holds COMBINED data: the spec band sits at 0.45-0.55, which a 0.5
    threshold would mistake for metal and then fail the basecolor underneath -
    a false error on a perfectly good texture. So a re-pack cannot use MRO.R as
    its own mask; it needs the separate metallic map.
    """
    try:
        folder = os.path.dirname(os.path.abspath(mro_path)) or "."
        rec = read_backup_log(folder).get(os.path.basename(mro_path), {})
        return bool(rec.get("decode"))
    except Exception:
        return False


def nearest_metal(r: float, g: float, b: float) -> tuple:
    """Closest chart entry to a linear colour, for 'did you mean...' hints."""
    best, bd = None, 1e9
    for name, zh, cr, cg, cb in METAL_ALBEDO:
        d = (r - cr) ** 2 + (g - cg) ** 2 + (b - cb) ** 2
        if d < bd:
            best, bd = (name, zh), d
    return best


def albedo_report(res: dict) -> str:
    """Human-readable version of check_metal_albedo, for the log and CLI."""
    if not res.get("checked"):
        # Same words the GUI uses. Two different phrasings for "no verdict"
        # meant a script could not grep for one token across GUI and CLI logs.
        return t("NOT CHECKED: {reason}", reason=res.get("reason", "?"))
    if res.get("metal_px", 0) == 0:
        return t("NO METAL: no metal pixels to test.")
    head = t("Metal area {pct:.1f}% of map ({px} px), darkest metal albedo "
             "{lum:.4f} linear (PS {ps})",
             pct=res["metal_px"] / max(1, res["total_px"]) * 100.0,
             px=res["metal_px"], lum=res["min_lum"], ps=res["min_ps"])
    # Which map supplied the mask matters when a result looks wrong, so it is
    # part of the report rather than something to go looking for.
    if res.get("mask_source"):
        head += "  " + t("mask: {src}", src=res["mask_source"])
    if res["ok"]:
        return head + "\n" + t("PASS - all metal is at or above the {ref} floor "
                               "({floor:.4f} linear / PS {floor_ps}).",
                               ref=res["darkest_ref"], floor=res["floor"],
                               floor_ps=res["floor_ps"])
    return head + "\n" + t(
        "FAIL - {px} metal pixel(s) ({pct:.2f}% of the metal area) are darker than "
        "{ref} ({floor:.4f} linear / PS {floor_ps}), the darkest metal on the chart. "
        "Brighten the basecolor in those areas, or fix the metallic mask if they "
        "were not meant to be metal.",
        px=res["fail_px"], pct=res["fail_pct"], ref=res["darkest_ref"],
        floor=res["floor"], floor_ps=res["floor_ps"])


def resolve_ranges(metal: np.ndarray, spec: np.ndarray, st: PackSettings):
    """
    Decide the input range each signal is remapped FROM.

    This is the fix for wasted range: instead of assuming the source fills 0..1,
    measure what it actually spans and stretch that across the whole band. Ranges
    are measured only over the pixels that land in the band, since the other
    branch's values would otherwise skew the normalisation.
    Returns ((m_lo, m_hi), (s_lo, s_hi), spec_used).
    """
    r = st.resolved()
    s_used = (1.0 - spec) if r.invert_spec else spec
    is_metal = metal >= r.metal_threshold
    if r.mode == "zone":
        m_pop, s_pop = metal[is_metal], s_used[~is_metal]
    else:
        m_pop, s_pop = metal, s_used

    if r.metal_auto_range:
        m_rng = _measure_range(m_pop, r.auto_percentile,
                               fallback=(r.metal_threshold, 1.0))
    elif r.metal_remap:                        # legacy shorthand
        m_rng = (r.metal_threshold, 1.0)
    else:
        m_rng = (r.metal_in_lo, r.metal_in_hi)

    if r.spec_auto_range:
        s_rng = _measure_range(s_pop, r.auto_percentile)
    else:
        s_rng = (r.spec_in_lo, r.spec_in_hi)
    return m_rng, s_rng, s_used


def pack_channel(metal: np.ndarray, spec: np.ndarray, st: PackSettings):
    """Returns (out float32 0..1, stats dict)."""
    st = st.resolved()
    (m_lo, m_hi), (s_lo, s_hi), s_used = resolve_ranges(metal, spec, st)

    mm = _normalize(metal, m_lo, m_hi)
    ss = _normalize(s_used, s_lo, s_hi)

    metal_band = st.metal_lo + (st.metal_hi - st.metal_lo) * mm
    spec_band = st.spec_lo + (st.spec_hi - st.spec_lo) * ss

    is_metal = metal >= st.metal_threshold
    if st.mode == "zone":
        out = np.where(is_metal, metal_band, spec_band)
        metal_pct = float(is_metal.mean() * 100.0)
    else:
        out = metal_band + spec_band
        metal_pct = float(np.count_nonzero(is_metal) * 100.0 / metal.size)

    over = int(np.count_nonzero(out > 1.0))
    under = int(np.count_nonzero(out < 0.0))
    if st.clamp:
        out = np.clip(out, 0.0, 1.0)

    if st.multiply != 1.0 or st.offset != 0.0:
        out = out * st.multiply + st.offset
    if st.gamma not in (0.0, 1.0) and st.gamma > 0:
        out = np.power(np.clip(out, 0.0, None), 1.0 / st.gamma)
    if st.clamp:
        out = np.clip(out, 0.0, 1.0)

    q8 = np.rint(out * 255.0).astype(np.uint8)
    # Per-band level counts: the real precision each signal ended up with.
    if st.mode == "zone" and is_metal.any() and (~is_metal).any():
        lv_metal = int(np.unique(q8[is_metal]).size)
        lv_spec = int(np.unique(q8[~is_metal]).size)
    else:
        lv_metal = lv_spec = int(np.unique(q8).size)

    # Distinct values the SOURCE holds in each zone, quantized to 8 bit. Compared
    # against the band capacity this is what says whether a narrow band is lossy:
    # a band with fewer levels than this cannot represent the input, however the
    # range is remapped. Measured on the same populations the ranges came from.
    def _src_levels(pop):
        if pop.size == 0:
            return 0
        return int(np.unique(np.rint(pop * 255.0).astype(np.uint8)).size)

    if st.mode == "zone" and is_metal.any() and (~is_metal).any():
        src_lv_metal = _src_levels(metal[is_metal])
        src_lv_spec = _src_levels(s_used[~is_metal])
    else:
        src_lv_metal = _src_levels(metal)
        src_lv_spec = _src_levels(s_used)

    stats = {
        "min": float(out.min()),
        "max": float(out.max()),
        "mean": float(out.mean()),
        "levels_8bit": int(np.unique(q8).size),
        "metal_pct": metal_pct,
        "spec_pct": 100.0 - metal_pct,
        "clipped_pct": float((over + under) * 100.0 / out.size),
        "clipped_px": over + under,
        "over": over,
        "under": under,
        "metal_in": (m_lo, m_hi),
        "spec_in": (s_lo, s_hi),
        "levels_metal": lv_metal,
        "levels_spec": lv_spec,
        "src_levels_metal": src_lv_metal,
        "src_levels_spec": src_lv_spec,
    }
    return out.astype(np.float32), stats


def roundtrip_error(metal: np.ndarray, spec: np.ndarray, st: PackSettings,
                    bit_depth: int = 8) -> dict:
    """
    Pack, quantize, then decode exactly as the shader would, and measure how much
    each signal actually lost.

    Errors are reported in levels of the ORIGINAL map (0-255), which is the unit a
    texture artist can act on. That scaling matters once source-range remapping is
    on: the packed signal is normalised over its measured range, so one normalised
    level is only `span` levels of the real map. Reporting the normalised figure
    would overstate the loss by 1/span and disagree with an end-to-end measurement.
    """
    r = st.resolved()
    out, pstats = pack_channel(metal, spec, st)
    n = (1 << bit_depth) - 1
    q = np.rint(np.clip(out, 0.0, 1.0) * n) / n          # what lands in the file

    # Compare against the SAME normalised signals that were packed, so the error
    # measures packing loss only, not the deliberate range remap.
    (m_lo, m_hi), (s_lo, s_hi), s_raw = resolve_ranges(metal, spec, st)
    s_used = _normalize(s_raw, s_lo, s_hi)
    m_used = _normalize(metal, m_lo, m_hi)

    is_metal = metal >= r.metal_threshold
    thr = st.decode_threshold()
    recovered_metal = q >= thr
    misclass = int(np.count_nonzero(recovered_metal != is_metal))

    dec_m = np.clip((q - r.metal_lo) / max(1e-6, r.metal_hi - r.metal_lo), 0.0, 1.0)
    dec_s = np.clip((q - r.spec_lo) / max(1e-6, r.spec_hi - r.spec_lo), 0.0, 1.0)

    def err(decoded, source, mask, span):
        if not np.any(mask):
            return (0.0, 0.0)
        e = np.abs(decoded[mask] - source[mask]) * span * 255.0
        return (float(np.sqrt(np.mean(e ** 2))), float(e.max()))

    m_rmse, m_max = err(dec_m, m_used, is_metal, max(1e-6, m_hi - m_lo))
    s_rmse, s_max = err(dec_s, s_used, ~is_metal, max(1e-6, s_hi - s_lo))
    m_lv, s_lv = st.band_levels(bit_depth)
    return {
        "metal_rmse": m_rmse, "metal_max": m_max, "metal_levels": m_lv,
        "spec_rmse": s_rmse, "spec_max": s_max, "spec_levels": s_lv,
        # band capacity vs what the data actually occupies - a band far larger
        # than its used count is range being donated to the other signal.
        "used_metal": int(pstats.get("levels_metal", 0)),
        "used_spec": int(pstats.get("levels_spec", 0)),
        "misclassified": misclass,
        "misclassified_pct": 100.0 * misclass / metal.size,
        # spec is the continuous signal; weight it higher when scoring a split
        "score": s_rmse * 2.0 + m_rmse,
    }


def verdict_of(r: dict) -> tuple:
    """Single source of truth for grading a roundtrip_error result.

    Judges the *rounded* worst-case error, i.e. the number the UI actually prints.
    Float32 noise once put 2.000000 ('good') next to 2.000015 ('lossy') in the same
    table, which reads as a contradiction. Grading what we display keeps label and
    number consistent forever.
    Returns (text, tag) where tag is one of "ok" | "warn" | "bad".
    """
    if r["misclassified"]:
        return "BROKEN - wrong band", "bad"
    worst = round(max(r["metal_max"], r["spec_max"]), 1)
    # Sub-level error cannot be represented in an 8-bit map at all, so it is
    # invisible by construction. Worth its own tier now that remapping puts most
    # splits down here - otherwise every row reads the same.
    if worst <= 0.5:
        return "transparent (<=0.5 lv)", "ok"
    if worst <= 1.0:
        return "excellent (<=1 lv)", "ok"
    if worst <= 2.0:
        return "good (<=2 lv)", "ok"
    return f"lossy ({worst:.1f} lv)", "warn"


def sweep_split(metal: np.ndarray, spec: np.ndarray, st: PackSettings,
                lo=0.20, hi=0.90, step=0.05, bit_depth: int = 8,
                progress=None) -> list:
    """Try a range of split points and measure each. Returns rows sorted by split."""
    rows = []
    vals = np.arange(lo, hi + 1e-9, step)
    for i, sp in enumerate(vals):
        trial = replace(st, link_split=True, split=float(round(sp, 4)))
        e = roundtrip_error(metal, spec, trial, bit_depth)
        e["split"] = float(round(sp, 4))
        rows.append(e)
        if progress:
            progress(i + 1, len(vals))
    return rows


def source_precision(metal: np.ndarray, spec: np.ndarray) -> dict:
    """How much precision does each source map actually carry? Drives the recommendation."""
    m8 = np.rint(metal * 255).astype(np.uint8)
    s8 = np.rint(spec * 255).astype(np.uint8)
    return {
        "metal_unique": int(np.unique(m8).size),
        "spec_unique": int(np.unique(s8).size),
        "metal_binary_pct": float(100.0 * (np.count_nonzero(metal > 0.99) +
                                           np.count_nonzero(metal < 0.01)) / metal.size),
    }



def zone_debug(metal: np.ndarray, spec: np.ndarray, st: PackSettings) -> np.ndarray:
    """Diagnostic view: metal-branch pixels = red, spec-branch pixels = cyan."""
    st = st.resolved()
    s = (1.0 - spec) if st.invert_spec else spec
    is_metal = metal >= st.metal_threshold
    dbg = np.zeros(metal.shape + (3,), np.float32)
    dbg[..., 0] = np.where(is_metal, 1.0, 0.0)
    dbg[..., 1] = np.where(is_metal, 0.15, s)
    dbg[..., 2] = np.where(is_metal, 0.15, 0.6 + 0.4 * s)
    return dbg


# --------------------------------------------------------------------------- #
#  IO
# --------------------------------------------------------------------------- #
def probe_png_header(path: str) -> Optional[dict]:
    try:
        with open(path, "rb") as f:
            head = f.read(26)
        if head[:8] != b"\x89PNG\r\n\x1a\n":
            return None
        return {
            "w": int.from_bytes(head[16:20], "big"),
            "h": int.from_bytes(head[20:24], "big"),
            "bit": head[24],
            "color": head[25],
        }
    except Exception:
        return None


def _probe_16bit_support() -> bool:
    try:
        tmp = os.path.join(os.environ.get("TEMP", "."), "_mropacker_16bit_probe.png")
        Image.fromarray(np.zeros((2, 2, 3), np.uint16)).save(tmp, "PNG")
        info = probe_png_header(tmp) or {}
        ok = info.get("bit") == 16
        try:
            os.remove(tmp)
        except Exception:
            pass
        return ok
    except Exception:
        return False


SUPPORTS_16BIT = _probe_16bit_support()


def load_map(path: str):
    """-> (float32 HxWxC 0..1, info dict)"""
    im = Image.open(path)
    im.load()
    has_alpha = im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info)
    conv = im.convert("RGBA" if has_alpha else "RGB")
    arr = np.asarray(conv, dtype=np.uint8)
    info = {
        "path": path,
        "size": conv.size,
        "channels": arr.shape[2],
        "has_alpha": has_alpha,
        "orig_mode": im.mode,
        "dpi": im.info.get("dpi"),
    }
    hdr = probe_png_header(path)
    if hdr:
        info["bit"] = hdr["bit"]
        info["truncated"] = hdr["bit"] == 16  # Pillow folds 16-bit to 8-bit
    else:
        info["bit"] = 8
        info["truncated"] = False
    return arr.astype(np.float32) / 255.0, info


def match_size(arr: np.ndarray, shape, resample=None):
    """Resample `arr` to (H, W) if it is not already that size.

    Returns (array, old_size) - old_size is None when nothing changed.

    The MRO is the destination: the packed result is written over it, so its
    resolution is the one that wins and every other map is resampled to match.
    Refusing instead meant a 4096 MRO with a 2048 spec simply could not be
    packed, which is a common and legitimate state - mip-mapped or hand-edited
    maps drift apart all the time.

    Resampling is a real change to the data, so callers must report it. A size
    mismatch can also mean the wrong file got paired, and the user deserves to
    see that it happened.
    """
    h, w = int(shape[0]), int(shape[1])
    if arr.shape[0] == h and arr.shape[1] == w:
        return arr, None
    old = (arr.shape[1], arr.shape[0])          # (W, H), the way sizes are shown
    # BILINEAR, not LANCZOS. These are data maps, not photographs, and Lanczos
    # rings: on a ramp it returned -0.0086 and 1.0086, i.e. values outside the
    # 0..1 the rest of the pipeline assumes, which would then be clipped away
    # silently on write. Bilinear cannot leave the input's value range.
    if resample is None:
        resample = Image.BILINEAR
    chans = arr.shape[2] if arr.ndim == 3 else 1
    out = np.empty((h, w, chans), dtype=np.float32)
    for c in range(chans):
        ch = arr[..., c] if arr.ndim == 3 else arr
        im = Image.fromarray(np.ascontiguousarray(ch), mode="F")
        im = im.resize((w, h), resample=resample)
        out[..., c] = np.asarray(im, dtype=np.float32)
    # Belt and braces: whatever the filter did, a resampled map has no business
    # carrying values the source could not produce.
    np.clip(out, 0.0, 1.0, out=out)
    return (out if arr.ndim == 3 else out[..., 0]), old


def quantize(arr_f32: np.ndarray, bit_depth: int = 8) -> np.ndarray:
    maxv = (1 << bit_depth) - 1
    q = np.clip(np.rint(arr_f32 * maxv), 0, maxv)
    return q.astype(np.uint16 if bit_depth > 8 else np.uint8)


def compose_output(base_f32: np.ndarray, packed: np.ndarray, st: PackSettings, bit_depth: int = 8):
    out = base_f32.copy()
    ch = {"R": 0, "G": 1, "B": 2}[st.out_channel]
    if ch >= out.shape[2]:
        raise ValueError(f"Output channel {st.out_channel} does not exist in this image")
    out[..., ch] = packed
    maxv = (1 << bit_depth) - 1
    arr = np.clip(np.rint(out * maxv), 0, maxv).astype(np.uint16 if bit_depth > 8 else np.uint8)
    return Image.fromarray(arr)


def save_image(img: Image.Image, path: str, dpi=None, ext: Optional[str] = None):
    ext = (ext or os.path.splitext(path)[1] or ".png").lower()
    params = {}
    # format must be explicit: the atomic temp file has a .tmp name
    params["format"] = {".png": "PNG", ".tga": "TGA", ".tif": "TIFF", ".tiff": "TIFF",
                        ".jpg": "JPEG", ".jpeg": "JPEG", ".bmp": "BMP"}.get(ext, "PNG")
    if ext == ".png":
        params["optimize"] = False
        params["compress_level"] = 6
        meta = PngImagePlugin.PngInfo()
        meta.add_text("Software", f"{APP_NAME} {APP_VERSION}")
        meta.add_text("PackedChannels", "metal+spec in R")
        params["pnginfo"] = meta
    if dpi and ext == ".png":
        params["dpi"] = dpi
    if ext in (".tif", ".tiff"):
        # Uncompressed is 12 MB for a 2K RGB map; LZW is lossless and every
        # DCC and UE reads it.
        params["compression"] = "tiff_lzw"
    if ext == ".jpg":
        img = img.convert("RGB")
    img.save(path, **params)


# --------------------------------------------------------------------------- #
#  Backup / atomic write
# --------------------------------------------------------------------------- #
def _log_path(folder: str) -> str:
    return os.path.join(folder, LOG_NAME)


def read_backup_log(folder: str) -> dict:
    p = _log_path(folder)
    if os.path.isfile(p):
        try:
            with open(p, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}


def write_backup_log(folder: str, data: dict):
    try:
        with open(_log_path(folder), "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    except Exception:
        pass


def make_backup(path: str, keep: int = 10) -> Optional[str]:
    folder = os.path.dirname(path) or "."
    stem, ext = os.path.splitext(os.path.basename(path))
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    bak = os.path.join(folder, f"{stem}{BACKUP_SUFFIX}{stamp}{ext}")
    n = 0
    while os.path.exists(bak):
        n += 1
        bak = os.path.join(folder, f"{stem}{BACKUP_SUFFIX}{stamp}-{n}{ext}")
    shutil.copy2(path, bak)
    if not os.path.exists(bak) or os.path.getsize(bak) != os.path.getsize(path):
        raise IOError("Backup copy failed verification")
    # prune our own backups beyond keep
    if keep and keep > 0:
        pat = re.compile(re.escape(f"{stem}{BACKUP_SUFFIX}") + r"\d{8}-\d{6}(-\d+)?" + re.escape(ext) + r"$")
        mine = sorted(
            (os.path.join(folder, f) for f in os.listdir(folder) if pat.match(f)),
            key=os.path.getmtime,
            reverse=True,
        )
        for old in mine[keep:]:
            try:
                os.remove(old)
            except Exception:
                pass
    return bak


def atomic_write(img: Image.Image, path: str, dpi=None) -> str:
    folder = os.path.dirname(path) or "."
    tmp = os.path.join(folder, f".{os.path.basename(path)}.{os.getpid()}.tmp")
    save_image(img, tmp, dpi, ext=os.path.splitext(path)[1] or ".png")
    os.replace(tmp, path)
    if os.path.exists(tmp):
        try:
            os.remove(tmp)
        except Exception:
            pass
    # verify
    with Image.open(path) as chk:
        chk.load()
    return path


def latest_backup(path: str) -> Optional[str]:
    folder = os.path.dirname(path) or "."
    log = read_backup_log(folder)
    rec = log.get(os.path.basename(path))
    if rec:
        b = rec.get("latest_backup")
        if b and os.path.isfile(os.path.join(folder, b)):
            return os.path.join(folder, b)
    stem, ext = os.path.splitext(os.path.basename(path))
    pat = re.compile(re.escape(f"{stem}{BACKUP_SUFFIX}") + r"\d{8}-\d{6}(-\d+)?" + re.escape(ext) + r"$")
    cands = [os.path.join(folder, f) for f in os.listdir(folder) if pat.match(f)] if os.path.isdir(folder) else []
    return max(cands, key=os.path.getmtime) if cands else None


# --------------------------------------------------------------------------- #
#  Batch pairing
# --------------------------------------------------------------------------- #
def find_pairs(folder: str, mro_tok: str = "MRO", spec_tok: str = "Spec"):
    if not os.path.isdir(folder):
        return []
    files = [f for f in os.listdir(folder) if f.lower().endswith(IMG_EXTS) and BACKUP_SUFFIX not in f]
    rx = re.compile(r"(?<![A-Za-z0-9])" + re.escape(mro_tok) + r"(?![A-Za-z0-9])", re.I)
    pairs = []
    for f in sorted(files):
        stem, ext = os.path.splitext(f)
        if not rx.search(stem):
            continue
        spec_stem = rx.sub(spec_tok, stem)
        found = None
        for e in IMG_EXTS:
            for cand in (spec_stem + e, spec_stem + e.upper()):
                if os.path.isfile(os.path.join(folder, cand)):
                    found = cand
                    break
            if found:
                break
        pairs.append((f, found))
    return pairs


# --------------------------------------------------------------------------- #
#  Map-type classification
# --------------------------------------------------------------------------- #
# Filename suffix conventions vary per studio, so classification is token based
# and ordered most-specific-first. Longer, less ambiguous tokens must be tested
# before short ones: "ORM" would otherwise match inside "NORMAL", and
# "D" (diffuse) would match almost anything. Every token here is matched on a
# word boundary against the underscore/dash/space-separated parts of the stem,
# never as a bare substring.
MAP_KINDS = ("mro", "spec", "metal", "basecolor", "normal", "height", "rough", "ao",
             "other")

MAP_TOKENS = {
    # the packed target: MRO / SRO / ORM / RMA style masks
    "mro": ("mro", "sro", "orm", "mra", "rma", "arm", "mask", "packed",
            "metalroughao", "ormmap"),
    "spec": ("spec", "specular", "speculargloss", "specgloss", "s", "refl",
             "reflectance", "f0"),
    "metal": ("metal", "metallic", "metalness", "metalnessmap", "m"),
    "basecolor": ("basecolor", "base", "albedo", "diffuse", "color", "colour",
                  "diff", "alb", "bc", "basemap", "d"),
    # these are never inputs for packing, but naming them stops them being
    # silently misfiled as something they are not
    "normal": ("normal", "norm", "nrm", "n"),
    # Its own kind, not "normal": a height map is greyscale displacement, and
    # filing it under normal let it win the normal slot whenever it sorted
    # first ("..._height" < "..._normal"), so the wrong map got copied as _N.
    "height": ("height", "disp", "displacement", "bump", "heightmap"),
    "rough": ("rough", "roughness", "gloss", "glossiness", "r"),
    "ao": ("ao", "occlusion", "ambientocclusion", "cavity"),
}

# Ambiguous single letters are only trusted as the LAST token of a filename,
# where a suffix convention (T_Foo_A_S.png) makes them meaningful. Anywhere else
# they are far too likely to be a variant letter or an LOD marker.
_WEAK_TOKENS = {"s", "m", "d", "n", "r", "bc", "alb", "diff"}


_CAMEL_RX = re.compile(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+")


def _stem_parts(stem: str):
    """Split a filename stem into comparable lowercase tokens.

    Splits on separators AND on camelCase / ACRONYMBoundaries, so
    "KioskBaseColor" becomes [kiosk, base, color] and "KioskMRO" becomes
    [kiosk, mro]. Without the camel pass those names only matched via the
    substring fallback, which cannot be used for short tokens: "platform",
    "uniform" and "transform" all end in "orm", so a loose test would file
    every platform texture as an MRO mask.
    """
    out = []
    for raw in re.split(r"[_\-\s.]+", stem):
        if not raw:
            continue
        for piece in _CAMEL_RX.findall(raw) or [raw]:
            if piece:
                out.append(piece.lower())
    return out


def _stem_parts_cased(stem: str):
    """_stem_parts, but preserving the original casing for display."""
    out = []
    for raw in re.split(r"[_\-\s.]+", stem):
        if not raw:
            continue
        for piece in _CAMEL_RX.findall(raw) or [raw]:
            if piece:
                out.append(piece)
    return out



_KIND_ORDER = ("mro", "basecolor", "spec", "metal", "normal", "height", "rough", "ao")

# Words that name a map type only as the first half of a phrase. "Base" is a
# basecolor word in "Base_Color" / "BaseColor", but in "Concrete_Base11" or
# "T_Base_A_N" it is part of the name - and as a standalone match it won over
# the real "_N" suffix and filed a normal map as basecolor.
_MODIFIER_TOKENS = {"base": ("color", "colour", "map")}


def _modifier_ok(parts, i):
    nxt = parts[i + 1] if i + 1 < len(parts) else ""
    return nxt in _MODIFIER_TOKENS.get(parts[i], ())


def _kind_of_part(p: str):
    """Strong kind for one part word, ignoring weak single letters."""
    for kind in _KIND_ORDER:
        for tok in MAP_TOKENS[kind]:
            if tok in _WEAK_TOKENS:
                continue
            if p == tok:
                return kind
    return None


# A packed mask is named for the ORDER of its channels: ORM is
# Occlusion/Roughness/Metallic, MRO is Metallic/Roughness/Occlusion. Same three
# channels, different slots - so metal is in B for one and R for the other.
# Reading an ORM as if it were an MRO silently packs occlusion as metal, which
# is why the channel is derived from the name instead of assumed.
_ORM_FAMILY = ("ao", "rough", "metal")
_CHANNELS = ("R", "G", "B")


def _compound_run(parts):
    """Trailing run of 2+ channel-order words, e.g. Occlusion+Roughness+Metallic.

    Returns (start, end, kinds_in_channel_order) or None.

    These are ONE packed map, so they are the packing target. Letting the
    rightmost-word rule file them as 'metal' did two wrong things at once: it
    left the MRO slot empty, and it left 'occlusion_roughness' behind in the
    asset key - so one asset's maps stopped collapsing to one key and the
    scanner reported several assets where there was one.
    """
    end = len(parts)
    start = end
    seq = []
    while start > 0:
        k = _kind_of_part(parts[start - 1])
        if k in _ORM_FAMILY:
            seq.append(k)
            start -= 1
        else:
            break
    if len(seq) < 2:
        return None
    seq.reverse()
    return start, end, seq


def _channel_for(kinds):
    """Channel holding metal, from the acronym order: ORM -> B, MRO -> R."""
    for i, k in enumerate(kinds):
        if k == "metal" and i < len(_CHANNELS):
            return _CHANNELS[i]
    return None


def metal_channel_hint(path: str):
    """Which channel of this packed map holds metal, read from its name.

    Returns "R"/"G"/"B", or None when the name says nothing - in which case
    the caller keeps its existing setting rather than guessing.
    """
    if not path:
        return None
    _kind, _conf, _tok, _s, _e, chan = _classify_span(path)
    if chan:
        return chan
    # Plain acronyms too: orm / mro / rma / arm / sro.
    _LET = {"m": "metal", "r": "rough", "o": "ao", "a": "ao", "s": "spec"}
    stem = os.path.splitext(os.path.basename(path))[0]
    for p in reversed(_stem_parts(stem)):
        if len(p) == 3 and all(c in _LET for c in p):
            return _channel_for([_LET[c] for c in p])
    return None


def classify_map(path: str) -> tuple:
    """Guess what kind of texture `path` is.

    Returns (kind, confidence, matched_token). Confidence is "strong" for an
    unambiguous word like "Spec" or "BaseColor", "weak" for a trailing single
    letter like the "_S" in T_Foo_A_S.png, and "none" when nothing matched.

    The winner is the RIGHTMOST type word in the name, not the first kind in
    some fixed order. That matters as soon as an asset name contains a type
    word of its own: "T_MetalCrate_A_Normal" has both "metal" and "normal" in
    it, and only the trailing one is the map type. Ties at the same position go
    to the longer token, so "specular" is never reported as "spec".
    """
    return _classify_span(path)[:3]


def _classify_span(path: str):
    """classify_map, plus WHERE in the name the type was found.

    The span is what lets the asset key remove the whole type phrase. Key
    building used to re-derive it by searching for the matched token, which
    only ever removed one word - so a three-word type phrase left two words
    behind in the key and one asset split into several.
    Returns (kind, confidence, token, start, end, metal_channel_hint).
    """
    stem = os.path.splitext(os.path.basename(path))[0]
    parts = _stem_parts(stem)
    if not parts:
        return ("other", "none", "", 0, 0, None)

    # Pass 0: a compound channel-order name is one packed map, so it wins over
    # the single-word rule below. Without this, "OcclusionRoughnessMetallic"
    # matched only its rightmost word and was filed as a metallic map.
    run = _compound_run(parts)
    if run is not None:
        start, end, seq = run
        return ("mro", "strong", "_".join(parts[start:end]),
                start, end, _channel_for(seq))

    # Pass 1: strong whole-token matches, rightmost wins.
    best = None                      # (index, len(tok), -kind_rank, kind, tok)
    for rank, kind in enumerate(_KIND_ORDER):
        for tok in MAP_TOKENS[kind]:
            if tok in _WEAK_TOKENS:
                continue
            for i, p in enumerate(parts):
                if p == tok:
                    if tok in _MODIFIER_TOKENS and not _modifier_ok(parts, i):
                        continue
                    cand = (i, len(tok), -rank, kind, tok)
                    if best is None or cand[:3] > best[:3]:
                        best = cand
    if best is not None:
        return (best[3], "strong", best[4], best[0], best[0] + 1, None)

    # Pass 2: names with no separators that camel splitting could not break up,
    # e.g. an all-lowercase "foobasecolor.png". The type is matched only as a
    # SUFFIX of a part, because that is where a texture type actually sits, and
    # only for tokens of 4+ characters: "platform", "uniform" and "transform"
    # all end in "orm", so allowing short tokens here would file every platform
    # texture as an MRO mask.
    best = None
    for rank, kind in enumerate(_KIND_ORDER):
        for tok in MAP_TOKENS[kind]:
            if len(tok) < 4 or tok in _MODIFIER_TOKENS:
                continue
            for i, p in enumerate(parts):
                if p.endswith(tok) and len(p) > len(tok):
                    cand = (i, len(tok), -rank, kind, tok)
                    if best is None or cand[:3] > best[:3]:
                        best = cand
    if best is not None:
        return (best[3], "strong", best[4], best[0], best[0] + 1, None)

    # Pass 3: a trailing weak token only, e.g. "..._A_S.png" -> spec.
    last = parts[-1]
    if last in _WEAK_TOKENS:
        for kind in _KIND_ORDER:
            if last in MAP_TOKENS[kind]:
                return (kind, "weak", last, len(parts) - 1, len(parts), None)
    return ("other", "none", "", 0, 0, None)



def scan_folder(folder: str) -> dict:
    """Classify every image in `folder` (non-recursive, backups excluded).

    Returns {kind: [paths]}. Nothing is chosen here - picking a winner is a
    separate decision so the caller can report what it ignored and why.
    """
    out = {k: [] for k in MAP_KINDS}
    if not os.path.isdir(folder):
        return out
    for f in sorted(os.listdir(folder)):
        if not f.lower().endswith(IMG_EXTS) or BACKUP_SUFFIX in f:
            continue
        p = os.path.join(folder, f)
        if not os.path.isfile(p):
            continue
        kind, conf, tok = classify_map(p)
        out[kind].append(p)
    return out


def _pick(cands: list) -> Optional[str]:
    """Prefer a strongly-named file, then the shortest name (least suffixed)."""
    if not cands:
        return None
    strong = [c for c in cands if classify_map(c)[1] == "strong"]
    pool = strong or cands
    return sorted(pool, key=lambda p: (len(os.path.basename(p)), p))[0]


def _strip_token(path: str) -> tuple:
    """Return (remaining_parts_original_case, kind, confidence, token).

    The remaining parts are the filename stem with the map-type name removed.
    Mirrors classify_map's passes, because the token has to be removed the same
    way it was found.

    A type name can span several parts once camelCase is split apart -
    "BaseColor" becomes [base, color] - so after locating the matched token the
    run is extended left over adjacent words *of the same kind*. Restricting it
    to the same kind is what keeps "T_Door_Metal_MRO" from being stripped down
    to "T_Door": "metal" is a type word, but it belongs to a different kind than
    the "mro" that was matched, so the walk stops there and the variant name
    survives.
    """
    stem = os.path.splitext(os.path.basename(path))[0]
    raw = _stem_parts_cased(stem)
    kind, conf, tok, start, end, chan = _classify_span(path)
    if not raw or kind == "other" or not tok:
        return (raw or [stem], kind, conf, tok)

    low = [p.lower() for p in raw]
    same_kind = set(MAP_TOKENS.get(kind, ()))

    # A compound name (OcclusionRoughnessMetallic) already spans its whole
    # phrase, so every word in it goes - and the walk LEFT stops, because those
    # are channel names, not part of the asset name. Extending over them here
    # would eat a genuine variant word like the "Metal" in T_Door_Metal_ORM.
    if chan is not None:
        rest = [p for p in (raw[:start] + raw[end:]) if p]
        return (rest or raw, kind, conf, tok)

    def _extend(start, end):
        """Grow [start:end] leftwards over adjacent same-kind type words."""
        while start > 0 and low[start - 1] in same_kind:
            start -= 1
        rest = [p for p in (raw[:start] + raw[end:]) if p]
        return (rest or raw, kind, conf, tok)

    # A whole token. Search from the right: the type suffix sits at the end, and
    # a type word may legitimately appear earlier in an asset name.
    for i in range(len(low) - 1, -1, -1):
        if low[i] == tok:
            return _extend(i, i + 1)

    # The token is a suffix of a run-together part that camel splitting did not
    # separate (an all-lowercase name such as "kioskbasecolor").
    for i in range(len(low) - 1, -1, -1):
        if low[i].endswith(tok) and len(low[i]) > len(tok):
            head = raw[i][:-len(tok)]
            rest = [p for p in (raw[:i] + [head] + raw[i + 1:]) if p]
            return (rest or raw, kind, conf, tok)

    return (raw, kind, conf, tok)



def split_asset_name(path: str) -> tuple:
    """Split a texture filename into (asset_key, kind, confidence, token).

    The asset key is the filename with the map-type token removed, so every map
    belonging to one asset collapses to the same key:

        T_Props_Kiosk_A_MRO.png   ->  t_props_kiosk_a
        T_Props_Kiosk_A_Spec.png  ->  t_props_kiosk_a
        KioskBaseColor.png        ->  kiosk

    This is what lets one folder hold twenty assets and still be unpacked into
    twenty correctly-paired jobs.
    """
    rest, kind, conf, tok = _strip_token(path)
    return ("_".join(p.lower() for p in rest), kind, conf, tok)


def asset_label(path: str) -> str:
    """The asset name as a human would write it, original casing preserved."""
    rest, _k, _c, _t = _strip_token(path)
    return "_".join(rest)



@dataclass
class Asset:
    """One packable unit: a group of maps that share an asset name."""
    key: str                      # grouping key, lowercase
    name: str                     # display name
    folder: str
    mro: Optional[str] = None
    spec: Optional[str] = None
    metal: Optional[str] = None
    basecolor: Optional[str] = None
    # Individual channel maps. Only used when there is no packed MRO yet: the
    # tool then ASSEMBLES one (R = metal+spec packed, G = rough, B = AO).
    rough: Optional[str] = None
    ao: Optional[str] = None
    normal: Optional[str] = None
    height: Optional[str] = None
    out_base: str = ""            # UE-style output name, e.g. T_Concrete_Base11
    assembled_out: bool = False   # this MRO was itself assembled by the tool
    extra: int = 0                # how many same-kind files were ignored
    weak: bool = False            # any slot filled by a weak name match
    status: str = ""
    run: bool = True

    @property
    def assemble(self) -> bool:
        """True when this asset is built from separate maps, not packed in place.

        Needs roughness or AO: a metallic map on its own is far more likely to
        be the optional metal source of an MRO that just is not in this folder
        than a request to invent the other two channels.
        """
        return self.mro is None and (self.rough is not None or self.ao is not None)

    @property
    def derived(self) -> bool:
        """True when the spec half would come from the basecolor map."""
        if self.assemble:
            return False
        return self.spec is None and self.basecolor is not None

    @property
    def ready(self) -> bool:
        if self.assemble:
            return True
        if self.assembled_out:
            # R already holds packed metal+spec. Packing it again would encode
            # the encoded value; rebuild from the source maps instead.
            return False
        return bool(self.mro) and (self.spec is not None or self.basecolor is not None)

    def describe(self) -> str:
        if self.assemble:
            plan = assemble_outputs(self)
            if plan and os.path.exists(plan["mro"]):
                return "assemble MRO - output exists"
            return "assemble MRO"
        if not self.mro:
            return "no MRO map"
        if self.assembled_out:
            return "already assembled"
        if self.spec:
            return "ready"
        if self.basecolor:
            return "spec derived from basecolor"
        return "no spec, no basecolor"


def iter_scan_dirs(root: str, recursive: bool, max_dirs: int = 4000):
    """Yield folders to scan. Non-recursive yields just `root`.

    Skips dot-folders and anything that looks like a backup dump, and stops at
    max_dirs so pointing this at a drive root cannot hang the UI thread.
    """
    if not os.path.isdir(root):
        return
    if not recursive:
        yield root
        return
    n = 0
    for folder, subdirs, _files in os.walk(root):
        subdirs[:] = sorted(d for d in subdirs
                            if not d.startswith((".", "_backup"))
                            and d.lower() not in ("backup", "backups", "__pycache__"))
        yield folder
        n += 1
        if n >= max_dirs:
            return


def scan_assets(root: str, recursive: bool = True) -> list:
    """Group every texture under `root` into Asset records.

    Handles both common layouts with the same code path: one folder per asset,
    and one flat folder holding many assets. Assets without an MRO are still
    returned, flagged - a folder that has a Spec but no MRO is something the
    user needs to see, not something to silently drop.
    """
    groups = {}
    order = []
    for folder in iter_scan_dirs(root, recursive):
        try:
            names = sorted(os.listdir(folder))
        except OSError:
            continue
        for f in names:
            if not f.lower().endswith(IMG_EXTS) or BACKUP_SUFFIX in f:
                continue
            p = os.path.join(folder, f)
            if not os.path.isfile(p):
                continue
            key, kind, conf, _tok = split_asset_name(p)
            gk = (folder, key)
            if gk not in groups:
                groups[gk] = {k: [] for k in MAP_KINDS}
                order.append(gk)
            groups[gk][kind].append(p)

    assets = []
    logs = {}
    for folder, key in order:
        found = groups[(folder, key)]
        chosen = {k: _pick(found[k]) for k in
                  ("mro", "spec", "metal", "basecolor", "rough", "ao", "normal", "height")}
        # A group of nothing but normal/height maps is not an asset at all;
        # dropping it keeps the list about things that can be packed. Rough or
        # AO on their own ARE an asset now: they are what an MRO is built from.
        if not any(chosen[k] for k in ("mro", "spec", "metal", "basecolor", "rough", "ao")):
            continue
        extra = sum(max(0, len(found[k]) - 1)
                    for k in ("mro", "spec", "metal", "basecolor", "rough", "ao"))
        weak = any(classify_map(p)[1] == "weak"
                   for p in chosen.values() if p)
        src = (chosen["mro"] or chosen["spec"] or chosen["basecolor"]
               or chosen["rough"] or chosen["ao"])
        name = asset_label(src) if src else key
        a = Asset(key=key, name=name or key, folder=folder, extra=extra, weak=weak,
                  **chosen)
        if a.mro:
            if folder not in logs:
                logs[folder] = read_backup_log(folder)
            a.assembled_out = bool(logs[folder].get(os.path.basename(a.mro), {})
                                   .get("assembled"))
        if a.assemble:
            a.out_base = ue_base_name(a.rough or a.ao)
            # Show the name it will be written under; the camel-split key
            # ("T_Com_Concrete_Base_11_2_x_2_2_K") is for grouping only.
            a.name = a.out_base
        a.status = a.describe()
        a.run = a.ready
        assets.append(a)
    return assets


def asset_report(a: Asset) -> str:
    """The per-asset version of resolve_folder_maps' report."""
    lines = []
    rows = [("MRO/SRO/ORM", a.mro), (t("Specular"), a.spec),
            (t("Metallic"), a.metal), ("BaseColor/Diffuse", a.basecolor)]
    if a.assemble:
        # These are the inputs that matter for a build, and they are invisible
        # otherwise: the MRO row above is empty for such a set by definition.
        # Normal is here too - it is not a channel of the MRO, but it IS what
        # the build copies to _N, so it belongs in the same list as _D.
        rows += [(t("Roughness"), a.rough), ("AO", a.ao), (t("Normal"), a.normal)]
    for label, val in rows:
        if val:
            tag = "" if classify_map(val)[1] == "strong" else "  " + t("[weak name match]")
            lines.append(f"{label:20s} {os.path.basename(val)}{tag}")
        else:
            lines.append(f"{label:20s} -  " + t("not found"))
    return "\n".join(lines)


def process_asset(a: Asset, st: PackSettings, dry: bool = False,
                  auto_percentile: float = 0.0) -> dict:
    """Pack one Asset and overwrite its MRO in place.

    Shared by the GUI worker and the CLI so there is exactly one write path.
    The old batch code had its own copy that never stamped a decode record,
    which left every batch-written texture undecodable once the session ended;
    doing it here means that cannot drift apart again.

    Returns a result dict; raises on anything that makes the asset unpackable.
    """
    if a.assemble:
        # No MRO yet - build one from the separate channel maps.
        return assemble_asset(a, st, dry=dry)
    if not a.mro:
        raise ValueError("no MRO map")
    if not a.spec and not a.basecolor:
        raise ValueError("no spec map and no basecolor to derive one from")

    mro_arr, mro_info = load_map(a.mro)
    derived_note = ""
    # Everything is resampled to the MRO, which is the destination. A spec or
    # basecolor at a different resolution is a normal state, not an error, and
    # refusing made whole sets unpackable. Each resample is recorded so the
    # user can see it happened - a mismatch can also mean a file got paired
    # with the wrong asset.
    resized = []
    if a.spec:
        spec_arr, _ = load_map(a.spec)
        spec_arr, was = match_size(spec_arr, mro_arr.shape)
        if was:
            resized.append(f"spec {was[0]}x{was[1]} -> {mro_arr.shape[1]}x{mro_arr.shape[0]}")
        s = extract_channel(spec_arr, st.spec_channel)
    else:
        bc_arr, _ = load_map(a.basecolor)
        bc_arr, was = match_size(bc_arr, mro_arr.shape)
        if was:
            resized.append(f"basecolor {was[0]}x{was[1]} -> "
                           f"{mro_arr.shape[1]}x{mro_arr.shape[0]}")
        s, derived_note = spec_from_basecolor(bc_arr, auto_percentile)

    metal_src = mro_arr
    if a.metal:
        metal_arr, _ = load_map(a.metal)
        metal_arr, was = match_size(metal_arr, mro_arr.shape)
        if was:
            resized.append(f"metallic {was[0]}x{was[1]} -> "
                           f"{mro_arr.shape[1]}x{mro_arr.shape[0]}")
        metal_src = metal_arr
    m = extract_channel(metal_src, st.metal_channel)

    # --- metal albedo gate --------------------------------------------- #
    # Runs BEFORE any write. The point of the check is to stop a bad texture
    # from shipping, so a failure here must prevent the overwrite rather than
    # merely annotate it afterwards. It needs the metal signal (to know where
    # metal is) plus the basecolor (to know how bright it is); with either
    # missing it reports "not checked", never "passed".
    # The mask is the metal signal the tool is about to pack, which is MRO.R
    # unless a separate metallic map was supplied - the same source the packing
    # itself uses. Requiring a separate file made the check silently inert on
    # the ordinary MRO + Spec + BaseColor layout, which is most assets.
    bc_for_check = None
    if a.basecolor:
        try:
            bc_for_check, _ = load_map(a.basecolor)
            # Match the metal mask, or the check bails with "size mismatch"
            # instead of testing anything.
            bc_for_check, _ = match_size(bc_for_check, m.shape)
        except Exception:
            bc_for_check = None
    if not st.check_albedo:
        # Deliberately no result at all: a missing sidecar key then means
        # "never checked", which is a different claim from "checked and fine".
        albedo = None
    elif not a.metal and previously_packed(a.mro):
        # MRO.R is combined data now, so it cannot act as its own mask.
        albedo = albedo_gate(st, None, bc_for_check, mask_source="")
        albedo["reason"] = ("MRO already packed - pass a separate metallic map "
                            "to re-check")
    else:
        albedo = albedo_gate(
            st, m, bc_for_check,
            mask_source=(os.path.basename(a.metal) if a.metal
                         else f"MRO.{st.metal_channel}"))

    out, stats = pack_channel(m, s, st)
    (m_rng, s_rng, _) = resolve_ranges(m, s, st)
    res = {"stats": stats, "ranges": (m_rng, s_rng), "derived": bool(derived_note),
           "derived_note": derived_note, "backup": None, "path": a.mro,
           "albedo": albedo, "resized": resized}
    if dry:
        res["dry"] = True
        return res

    img = compose_output(mro_arr, out, st, st.bit_depth)
    if st.backup:
        res["backup"] = make_backup(a.mro, st.keep_backups)
    atomic_write(img, a.mro, mro_info.get("dpi"))

    folder = os.path.dirname(a.mro) or "."
    log = read_backup_log(folder)
    rec = log.get(os.path.basename(a.mro), {})
    rec["decode"] = decode_record(st, (m_rng, s_rng))
    rec["written"] = datetime.now().isoformat(timespec="seconds")
    # Stamped even when it passes: "this build was validated" is the useful
    # record months later, and a missing key then means "never checked".
    stamp_albedo(rec, albedo)
    if resized:
        # Recorded because it is a data change, and because a mismatch is also a
        # hint that a file from another asset got paired in.
        rec["resized"] = resized
    else:
        rec.pop("resized", None)
    if derived_note:
        rec["spec_source"] = {
            "derived_from_basecolor": True,
            "file": os.path.basename(a.basecolor or ""),
            "method": derived_note,
            "warning": "Placeholder: basecolor is albedo, not reflectance. "
                       "Replace with an authored specular map.",
        }
    else:
        rec.pop("spec_source", None)
    if res["backup"]:
        rec["latest_backup"] = os.path.basename(res["backup"])
        rec.setdefault("history", []).append({
            "backup": os.path.basename(res["backup"]),
            "time": datetime.now().isoformat(timespec="seconds"),
            "settings": asdict(st),
            "decode": rec["decode"],
        })
        rec["history"] = rec["history"][-50:]
    log[os.path.basename(a.mro)] = rec
    write_backup_log(folder, log)
    return res


# --------------------------------------------------------------------------- #
#  Assemble an MRO from separate channel maps
# --------------------------------------------------------------------------- #
# Downloaded material sets (Textures.com, Quixel, Substance exports...) ship
# one greyscale file per channel: _roughness, _ao, sometimes _metallic. The
# engine wants one packed MRO, named the project way. This builds it:
#
#     R = metal + spec packed into bands (the same encoding as every other MRO
#         this tool writes, so one shader decodes all of them)
#     G = roughness
#     B = ambient occlusion
#
# Missing channels get a stated default, never a silent one.

ASSEMBLE_DEFAULTS = {
    "metal": 0.0,    # no metallic map: a dielectric (concrete, wood, plaster)
    "spec": 0.5,     # UE's default Specular - 4% F0, right for dielectrics
    "rough": 0.5,    # UE's default Roughness
    "ao": 1.0,       # no occlusion
}

# Vendor prefixes that are not part of the asset's name in a project.
_VENDOR_PREFIXES = {"tcom", "tc", "tex", "tx", "texture", "textures",
                    "texturescom"}
# Resolution / tiling suffixes ("2K", "2x2", "4096") describe the download, not
# the asset, and would date the name the moment the map is resized.
_RES_RX = re.compile(r"^(\d+k|\d+x\d+|512|1024|2048|4096|8192|16384)$", re.I)
_WRITABLE_EXTS = (".png", ".tga", ".tif", ".tiff", ".bmp")


def _seg_kinds(seg: str, first: bool):
    """Kinds a filename segment names, or None when it is not a type word.

    A segment can be several camel parts ("BaseColor", or the compound
    "OcclusionRoughnessMetallic"); it only counts when EVERY part is a type
    word, so "Base11" is a name, not the start of "base color".
    """
    parts = _stem_parts(seg)
    ks = [_kind_of_part(p) for p in parts]
    if parts and all(ks):
        return set(ks)
    low = seg.lower()
    if first and low in _WEAK_TOKENS:
        # a trailing single letter suffix: T_Foo_D, T_Foo_N
        return {k for k in _KIND_ORDER if low in MAP_TOKENS[k]}
    return None


def ue_base_name(path: str) -> str:
    """Project-style base name for a texture set: T_<Name>, no type suffix.

        TCom_Concrete_Base11_2x2_2K_albedo.tif  ->  T_Concrete_Base11
        Wall_Plaster_Base_Color.png             ->  T_Wall_Plaster
        T_Props_KWC_Kiosk_A_Roughness.tga       ->  T_Props_KWC_Kiosk_A

    Built from the raw underscore segments rather than from the asset key,
    because the key is camel-split and lowercased ("t_com_concrete_base_11")
    - fine for grouping, wrong as a file name.
    """
    stem = os.path.splitext(os.path.basename(path))[0]
    segs = [s for s in re.split(r"[_\-\s.]+", stem) if s]
    if not segs:
        return "T_" + stem
    # 1. the type suffix. A second segment goes too only when it names the
    #    same kind (Base_Color); "T_Door_Metal_MRO" keeps its "Metal".
    dropped = None
    while len(segs) > 1:
        ks = _seg_kinds(segs[-1], first=dropped is None)
        if ks is None:
            break
        if dropped is None or ks & dropped:
            dropped = (dropped or set()) | ks
            segs.pop()
            continue
        break
    # 2. download metadata: resolution and tiling
    while len(segs) > 1 and _RES_RX.match(segs[-1]):
        segs.pop()
    # 3. vendor prefix -> the project's T_ prefix
    if len(segs) > 1 and segs[0].lower() in _VENDOR_PREFIXES:
        segs.pop(0)
    if segs[0].upper() != "T":
        segs.insert(0, "T")
    else:
        segs[0] = "T"
    return "_".join(segs)


def assemble_outputs(a: Asset) -> Optional[dict]:
    """Where an assembled asset's files go. None when it is not assembling.

    The MRO takes the roughness/AO map's file type (writable formats only);
    the _D and _N copies keep their own, because they are byte copies.
    """
    if not a.assemble:
        return None
    src = a.rough or a.ao
    base = a.out_base or ue_base_name(src)
    ext = os.path.splitext(src)[1].lower()
    if ext not in _WRITABLE_EXTS:
        ext = ".png"
    folder = a.folder or os.path.dirname(src)
    out = {"base": base, "mro": os.path.join(folder, f"{base}_MRO{ext}")}
    if a.basecolor:
        out["d"] = os.path.join(folder, base + "_D" + os.path.splitext(a.basecolor)[1])
    if a.normal:
        out["n"] = os.path.join(folder, base + "_N" + os.path.splitext(a.normal)[1])
    return out


def _grey(path: str):
    """A channel map as HxW float 0..1, plus its size. Data, not colour: no
    sRGB decode. Greyscale files saved as RGB are read from R."""
    arr, info = load_map(path)
    return extract_channel(arr, "R"), info


def build_mro(a: Asset, st: PackSettings):
    """Compose the MRO pixels for an assembling asset. Writes nothing.

    Returns (img, info) where info holds the packed metal/spec signals (for
    the albedo gate), stats, ranges, the settings actually used, resample notes
    and which channels fell back to a default.
    """
    loaded = {}
    for k in ("metal", "spec", "rough", "ao"):
        p = getattr(a, k)
        if p:
            loaded[k] = _grey(p)
    if not loaded:
        raise ValueError("no roughness, AO or metallic map to assemble from")
    # Largest input wins: there is no destination yet, and downsampling the
    # sharper map to match a blurrier one throws detail away for nothing.
    h, w = max((v[0].shape for v in loaded.values()),
               key=lambda s: s[0] * s[1])
    resized, chans, defaults = [], {}, []
    for k in ("metal", "spec", "rough", "ao"):
        if k in loaded:
            arr, was = match_size(loaded[k][0], (h, w))
            if was:
                resized.append(f"{k} {was[0]}x{was[1]} -> {w}x{h}")
            chans[k] = arr
        else:
            chans[k] = np.full((h, w), ASSEMBLE_DEFAULTS[k], np.float32)
            defaults.append(k)

    st = replace(st.resolved(), out_channel="R", link_split=False)
    if "spec" not in loaded:
        # A constant has no range to fit. Auto-range would put it at the band
        # floor and only the stored remap constants would bring it back; with
        # the plain 0..1 range it lands mid-band and decodes without them.
        st = replace(st, spec_auto_range=False, spec_in_lo=0.0, spec_in_hi=1.0)
    if "metal" not in loaded:
        st = replace(st, metal_auto_range=False, metal_in_lo=0.0, metal_in_hi=1.0)

    packed, stats = pack_channel(chans["metal"], chans["spec"], st)
    m_rng, s_rng, _ = resolve_ranges(chans["metal"], chans["spec"], st)
    base = np.zeros((h, w, 3), np.float32)
    base[..., 1] = chans["rough"]
    base[..., 2] = chans["ao"]
    img = compose_output(base, packed, st, st.bit_depth)
    # Every channel is handed back, not just the composed image: the preview
    # shows R / G / B separately so a map filed into the wrong slot is visible
    # before it is written, and "wrong slot" is the one mistake an automatic
    # name match can actually make here.
    return img, {"st": st, "stats": stats, "ranges": (m_rng, s_rng),
                 "metal": chans["metal"], "spec": chans["spec"],
                 "rough": chans["rough"], "ao": chans["ao"],
                 "packed": packed, "size": (w, h),
                 "resized": resized, "defaults": defaults}


# What a named copy did. A closed vocabulary, not free text: these are passed
# through t() as a variable, so they are listed here for the i18n coverage
# check to find (see INDIRECT_COPY in _t_i18n.py).
_COPY_STATES = ("copied", "unchanged", "replaced", "replaced (backed up)",
                "already named")


def _copy_named(src: str, dst: str, st: PackSettings) -> str:
    """Byte-copy a map to its project name. Returns what happened, for the log.

    A copy, not a re-encode: the basecolor may be 16-bit and the normal map
    must not be touched by any colour conversion.
    """
    if os.path.abspath(src) == os.path.abspath(dst):
        return "already named"
    if os.path.exists(dst):
        if (os.path.getsize(dst) == os.path.getsize(src)
                and open(dst, "rb").read() == open(src, "rb").read()):
            return "unchanged"
        if st.backup:
            make_backup(dst, st.keep_backups)
        shutil.copy2(src, dst)
        return "replaced (backed up)" if st.backup else "replaced"
    shutil.copy2(src, dst)
    return "copied"


def assemble_asset(a: Asset, st: PackSettings, dry: bool = False) -> dict:
    """Build T_<Name>_MRO from separate maps, plus _D / _N named copies.

    The source files are never modified. An existing output is backed up
    before it is replaced, and the albedo gate runs before anything is
    written, exactly as on the pack path.
    """
    plan = assemble_outputs(a)
    if plan is None:
        raise ValueError("not an assemble asset")
    img, info = build_mro(a, st)
    used = info["st"]

    # --- metal albedo gate - before any write ------------------------------ #
    bc = None
    if a.basecolor:
        try:
            bc, _ = load_map(a.basecolor)
            bc, _ = match_size(bc, info["metal"].shape)
        except Exception:
            bc = None
    if not st.check_albedo:
        albedo = None
    else:
        # With no metallic map the mask is the constant 0 actually written, so
        # the verdict is an honest NO METAL rather than "no metallic map".
        albedo = albedo_gate(
            st, info["metal"], bc,
            mask_source=(os.path.basename(a.metal) if a.metal
                         else "none (metal = 0)"))

    res = {"stats": info["stats"], "ranges": info["ranges"], "derived": False,
           "derived_note": "", "backup": None, "path": plan["mro"],
           "albedo": albedo, "resized": info["resized"], "assembled": True,
           "defaults": info["defaults"], "outputs": plan, "copies": {},
           "size": info["size"], "st": used}
    if dry:
        res["dry"] = True
        return res

    out = plan["mro"]
    if os.path.exists(out) and st.backup:
        res["backup"] = make_backup(out, st.keep_backups)
    atomic_write(img, out)
    for key, src in (("d", a.basecolor), ("n", a.normal)):
        if key in plan and src:
            res["copies"][os.path.basename(plan[key])] = _copy_named(src, plan[key], st)

    folder = os.path.dirname(out) or "."
    log = read_backup_log(folder)
    rec = log.get(os.path.basename(out), {})
    rec["decode"] = decode_record(used, info["ranges"])
    rec["written"] = datetime.now().isoformat(timespec="seconds")
    rec["assembled"] = {
        "R": "metal+spec packed (see decode)",
        "G": os.path.basename(a.rough) if a.rough else
        f"default {ASSEMBLE_DEFAULTS['rough']}",
        "B": os.path.basename(a.ao) if a.ao else f"default {ASSEMBLE_DEFAULTS['ao']}",
        "metal": os.path.basename(a.metal) if a.metal else
        f"default {ASSEMBLE_DEFAULTS['metal']}",
        "spec": os.path.basename(a.spec) if a.spec else
        f"default {ASSEMBLE_DEFAULTS['spec']}",
        "defaults": info["defaults"],
        "copies": {k: os.path.basename(v) for k, v in
                   (("D", a.basecolor), ("N", a.normal)) if v},
        "unused": [os.path.basename(a.height)] if a.height else [],
    }
    stamp_albedo(rec, albedo)
    if info["resized"]:
        rec["resized"] = info["resized"]
    else:
        rec.pop("resized", None)
    rec.pop("spec_source", None)
    if res["backup"]:
        rec["latest_backup"] = os.path.basename(res["backup"])
    log[os.path.basename(out)] = rec
    write_backup_log(folder, log)
    return res


def assemble_report(a: Asset) -> str:
    """What an assemble will read and write, before it runs."""
    plan = assemble_outputs(a)
    if plan is None:
        return ""
    def src(k):
        p = getattr(a, k)
        return os.path.basename(p) if p else t("default {v}", v=ASSEMBLE_DEFAULTS[k])
    lines = [t("Builds a new MRO from separate maps (sources are not modified):"),
             f"  -> {os.path.basename(plan['mro'])}",
             f"     R  {t('Metallic')}: {src('metal')}   +   "
             f"{t('Specular')}: {src('spec')}",
             f"     G  {t('Roughness')}: {src('rough')}",
             f"     B  AO: {src('ao')}"]
    if "d" in plan:
        lines.append(f"  -> {os.path.basename(plan['d'])}   "
                     + t("(copy of {src})", src=os.path.basename(a.basecolor)))
    if "n" in plan:
        lines.append(f"  -> {os.path.basename(plan['n'])}   "
                     + t("(copy of {src})", src=os.path.basename(a.normal)))
    if a.height:
        lines.append("  " + t("not used: {f}", f=os.path.basename(a.height)))
    if os.path.exists(plan["mro"]):
        lines.append("  " + t("{f} exists - it is backed up before it is replaced.",
                              f=os.path.basename(plan["mro"])))
    return "\n".join(lines)


def resolve_folder_maps(folder: str) -> dict:
    """Decide which file fills each input slot for a dropped folder.

    Returns a dict with mro / spec / metal / basecolor (any may be None), the
    full classification, and a human-readable report. The report matters more
    than the guess: a silent wrong guess here would overwrite the wrong texture.
    """
    found = scan_folder(folder)
    chosen = {k: _pick(found[k]) for k in ("mro", "spec", "metal", "basecolor")}

    lines = []
    for kind, label in (("mro", "MRO/SRO/ORM"), ("spec", "Specular"),
                        ("metal", "Metallic"), ("basecolor", "BaseColor/Diffuse")):
        if chosen[kind]:
            extra = ""
            if len(found[kind]) > 1:
                extra = f"   (+{len(found[kind]) - 1} more ignored)"
            conf = classify_map(chosen[kind])[1]
            tag = "" if conf == "strong" else "  [weak name match]"
            lines.append(f"{label:20s} {os.path.basename(chosen[kind])}{tag}{extra}")
        else:
            lines.append(f"{label:20s} -  not found")
    skipped = sum(len(found[k]) for k in ("normal", "height", "rough", "ao", "other"))
    if skipped:
        lines.append(f"{'ignored':20s} {skipped} other map(s) "
                     f"(normal / height / roughness / AO / unrecognised)")
    return {"chosen": chosen, "found": found, "report": "\n".join(lines)}



# --------------------------------------------------------------------------- #
#  Shader snippet
# --------------------------------------------------------------------------- #
def shader_snippet(st: PackSettings, ranges=None) -> str:
    """`ranges` = ((m_lo, m_hi), (s_lo, s_hi)) as measured from the actual maps.

    When source-range remapping is active the shader MUST undo it, or every
    decoded value comes back wrong. Those constants are baked in here.
    """
    # NB: named `thr`, not `t` - `t` is the translation function and shadowing
    # it here would silently break every translated string in this function.
    thr = st.decode_threshold()
    r = st.resolved()
    ml, sl = st.band_levels(8)
    pm_lo, pm_hi, ps_lo, ps_hi = st.bands_ps()
    if ranges:
        (m_lo, m_hi), (s_lo, s_hi) = ranges
    else:
        m_lo, m_hi, s_lo, s_hi = 0.0, 1.0, 0.0, 1.0
    m_needs = abs(m_lo) > 1e-6 or abs(m_hi - 1.0) > 1e-6
    s_needs = abs(s_lo) > 1e-6 or abs(s_hi - 1.0) > 1e-6

    head = f"""// {APP_NAME} {APP_VERSION} - decode convention
// MRO.{r.out_channel} packs metallic (top band) and specular (bottom band)
// metal band {r.metal_lo:g}..{r.metal_hi:g} ({ml} levels)   spec band {r.spec_lo:g}..{r.spec_hi:g} ({sl} levels)
// in Photoshop 0-255 levels:  metal {pm_lo}-{pm_hi}   spec {ps_lo}-{ps_hi}   threshold {unit_to_ps(thr)}
const float THRESH = {thr:.4f};   // midpoint of the guard gap between the two bands
"""
    if m_needs or s_needs:
        head += f"""
// Source range remap - the packer stretched each signal's real range across its
// band to avoid wasting levels. These constants put the values back.
// MUST match the packer; re-export the snippet if the input maps change.
const float2 METAL_RANGE = float2({m_lo:.5f}, {m_hi:.5f});
const float2 SPEC_RANGE  = float2({s_lo:.5f}, {s_hi:.5f});
"""
    m_line = f"    metallic = saturate((v - {r.metal_lo:.4f}) / {max(1e-6, r.metal_hi - r.metal_lo):.4f});"
    if m_needs:
        m_line += "\n    metallic = lerp(METAL_RANGE.x, METAL_RANGE.y, metallic);   // undo remap"
    s_line = f"    specular = saturate((v - {r.spec_lo:.4f}) / {max(1e-6, r.spec_hi - r.spec_lo):.4f});"
    if s_needs:
        s_line += "\n    specular = lerp(SPEC_RANGE.x, SPEC_RANGE.y, specular);     // undo remap"

    return head + f"""
float v = MRO.{r.out_channel.lower()};
float metallic  = 0.0;
float specular  = 0.0;
if (v >= THRESH)
{{
{m_line}
}}
else
{{
{s_line}
}}
"""


def python_snippet(st: PackSettings, ranges=None) -> str:
    thr = st.decode_threshold()   # `thr` not `t` - see shader_snippet
    r = st.resolved()
    (m_lo, m_hi), (s_lo, s_hi) = ranges if ranges else ((0.0, 1.0), (0.0, 1.0))
    m_extra = (f"\n    metallic = {m_lo:.5f} + metallic * {m_hi - m_lo:.5f}"
               if abs(m_lo) > 1e-6 or abs(m_hi - 1.0) > 1e-6 else "")
    s_extra = (f"\n    specular = {s_lo:.5f} + specular * {s_hi - s_lo:.5f}"
               if abs(s_lo) > 1e-6 or abs(s_hi - 1.0) > 1e-6 else "")
    return f"""v = mro.{r.out_channel.lower()}
if v >= {thr:.4f}:
    metallic = (v - {r.metal_lo:.4f}) / {max(1e-6, r.metal_hi - r.metal_lo):.4f}{m_extra}
else:
    specular = (v - {r.spec_lo:.4f}) / {max(1e-6, r.spec_hi - r.spec_lo):.4f}{s_extra}
"""

def decode_record(st: PackSettings, ranges=None) -> dict:
    """Everything needed to decode a written texture, in one JSON-safe block.

    `asdict(settings)` is NOT sufficient on its own: with auto-fit on, the range
    actually used is measured from the pixels and never written back into the
    settings, so a file logged with settings alone cannot be decoded later.
    """
    r = st.resolved()
    (m_lo, m_hi), (s_lo, s_hi) = ranges if ranges else ((0.0, 1.0), (0.0, 1.0))
    ml, sl = st.band_levels(st.bit_depth)
    return {
        "tool": f"{APP_NAME} {APP_VERSION}",
        "channel": r.out_channel,
        "threshold": round(st.decode_threshold(), 6),
        "mode": r.mode,
        "metal_band": [round(r.metal_lo, 6), round(r.metal_hi, 6)],
        "spec_band": [round(r.spec_lo, 6), round(r.spec_hi, 6)],
        "metal_source_range": [round(m_lo, 6), round(m_hi, 6)],
        "spec_source_range": [round(s_lo, 6), round(s_hi, 6)],
        "invert_spec": bool(r.invert_spec),
        "bit_depth": st.bit_depth,
        "band_levels": [ml, sl],
    }



# --------------------------------------------------------------------------- #
#  Theme
# --------------------------------------------------------------------------- #
# One palette, referenced by name. The previous version scattered raw hex codes
# through the widget code, which is why the greys drifted apart (#555, #666,
# #8a5a00, #a06000 all meant "secondary text" in different places).
THEME = {
    "bg":        "#f4f5f7",   # window background
    "surface":   "#ffffff",   # cards / panels
    "sunken":    "#eceef1",   # inset areas, image wells
    "border":    "#d8dbe0",
    "border_hi": "#b9bec7",
    "text":      "#1b1f24",
    "muted":     "#5d6673",
    "faint":     "#8b93a1",
    "accent":    "#2f6fd0",   # primary action
    "accent_hi": "#245ab0",
    "accent_bg": "#e8f0fc",
    "ok":        "#1a7f4b",
    "ok_bg":     "#e6f4ec",
    "warn":      "#9a6200",
    "warn_bg":   "#fdf3e2",
    "err":       "#b3261e",
    "err_bg":    "#fbeae9",
    "metal":     "#c8442f",   # band bar: metal
    "spec":      "#2f6fd0",   # band bar: spec
}


def setup_styles(root, fs):
    """Configure ttk so the app looks deliberate rather than default-Tk.

    Uses the 'clam' theme as the base because the native Windows theme ignores
    most background/padding configuration - you cannot restyle its buttons or
    give a Treeview alternating rows. Everything here is cosmetic; none of it
    touches packing behaviour.
    """
    st = ttk.Style(root)
    try:
        st.theme_use("clam")
    except tk.TclError:
        pass
    T = THEME
    pad = max(4, fs["base"] - 4)

    root.configure(bg=T["bg"])
    st.configure(".", background=T["bg"], foreground=T["text"],
                 fieldbackground=T["surface"], bordercolor=T["border"],
                 focuscolor=T["accent"])
    st.configure("TFrame", background=T["bg"])
    st.configure("Card.TFrame", background=T["surface"], relief="solid",
                 borderwidth=1)
    st.configure("Sunken.TFrame", background=T["sunken"])
    st.configure("TLabel", background=T["bg"], foreground=T["text"])
    st.configure("Card.TLabel", background=T["surface"], foreground=T["text"])
    st.configure("Muted.TLabel", background=T["bg"], foreground=T["muted"])
    st.configure("CardMuted.TLabel", background=T["surface"], foreground=T["muted"])
    st.configure("Faint.TLabel", background=T["bg"], foreground=T["faint"])
    st.configure("Ok.TLabel", background=T["bg"], foreground=T["ok"])
    st.configure("Warn.TLabel", background=T["bg"], foreground=T["warn"])
    st.configure("Err.TLabel", background=T["bg"], foreground=T["err"])
    st.configure("Step.TLabel", background=T["bg"], foreground=T["text"],
                 font=("Segoe UI", fs["heading"], "bold"))
    st.configure("Title.TLabel", background=T["bg"], foreground=T["text"],
                 font=("Segoe UI", fs["title"], "bold"))

    # Buttons: a flat secondary, and one obvious primary.
    st.configure("TButton", background=T["surface"], foreground=T["text"],
                 bordercolor=T["border_hi"], relief="flat",
                 padding=(pad + 3, pad - 1), anchor="center")
    st.map("TButton",
           background=[("pressed", T["sunken"]), ("active", T["accent_bg"]),
                       ("disabled", T["bg"])],
           foreground=[("disabled", T["faint"])],
           bordercolor=[("active", T["accent"])])
    st.configure("Accent.TButton", background=T["accent"], foreground="#ffffff",
                 bordercolor=T["accent_hi"], relief="flat",
                 padding=(pad + 8, pad + 1))
    st.map("Accent.TButton",
           background=[("pressed", T["accent_hi"]), ("active", T["accent_hi"]),
                       ("disabled", "#b6c6e2")],
           foreground=[("disabled", "#eef2f8")])
    st.configure("Link.TButton", background=T["bg"], foreground=T["accent"],
                 bordercolor=T["bg"], relief="flat", padding=(4, 2))
    st.map("Link.TButton", background=[("active", T["accent_bg"])])

    st.configure("TLabelframe", background=T["bg"], bordercolor=T["border"],
                 relief="solid", borderwidth=1)
    st.configure("TLabelframe.Label", background=T["bg"], foreground=T["muted"])
    st.configure("Card.TLabelframe", background=T["surface"],
                 bordercolor=T["border"], relief="solid", borderwidth=1)
    st.configure("Card.TLabelframe.Label", background=T["surface"],
                 foreground=T["muted"])

    st.configure("TCheckbutton", background=T["bg"], foreground=T["text"])
    st.map("TCheckbutton", background=[("active", T["bg"])])
    st.configure("Card.TCheckbutton", background=T["surface"], foreground=T["text"])
    st.map("Card.TCheckbutton", background=[("active", T["surface"])])
    st.configure("TRadiobutton", background=T["surface"], foreground=T["text"])
    st.map("TRadiobutton", background=[("active", T["surface"])])

    st.configure("TEntry", fieldbackground=T["surface"], bordercolor=T["border_hi"],
                 insertcolor=T["text"], padding=3)
    st.configure("TCombobox", fieldbackground=T["surface"],
                 bordercolor=T["border_hi"], padding=3)
    st.configure("TSeparator", background=T["border"])
    st.configure("Horizontal.TProgressbar", background=T["accent"],
                 troughcolor=T["sunken"], bordercolor=T["border"], thickness=6)
    st.configure("TScale", background=T["bg"], troughcolor=T["sunken"])

    # Treeview: taller rows so text at 16 pt is not clipped, and a header that
    # does not look like a 1997 pushbutton.
    rh = int(fs["base"] * 2.3) + 6
    st.configure("Treeview", background=T["surface"], fieldbackground=T["surface"],
                 foreground=T["text"], bordercolor=T["border"], rowheight=rh,
                 relief="flat")
    st.configure("Treeview.Heading", background=T["sunken"], foreground=T["muted"],
                 relief="flat", padding=(6, max(4, pad - 2)))
    st.map("Treeview.Heading", background=[("active", T["border"])])
    st.map("Treeview",
           background=[("selected", T["accent_bg"])],
           foreground=[("selected", T["text"])])
    return st


# --------------------------------------------------------------------------- #
#  GUI helpers
# --------------------------------------------------------------------------- #
def thumb_from(arr_f32: np.ndarray, size=(250, 250)) -> Image.Image:
    a = np.clip(arr_f32, 0.0, 1.0)
    if a.ndim == 2:
        a = np.repeat(a[..., None], 3, axis=-1)
    elif a.shape[2] == 4:
        a = a[..., :3]
    elif a.shape[2] == 1:
        a = np.repeat(a, 3, axis=-1)
    q = (a * 255.0 + 0.5).astype(np.uint8)
    im = Image.fromarray(q)
    im.thumbnail(size, Image.BOX)
    return im


class DropZone(ttk.Frame):
    """A compact map slot: thumbnail, role, filename, status.

    Laid out horizontally rather than as a big square tile. Three square tiles
    ate a full row across the top of the window and pushed the actual result
    preview below the fold; as rows they stack in the input column and leave
    the width for the previews, which are the thing worth looking at.

    Degrades to click-to-browse when tkinterdnd2 is unavailable.
    """

    def __init__(self, master, title, hint, on_files, thumb_size=(110, 110), fs=None):
        super().__init__(master, style="Card.TFrame", padding=(8, 7))
        self.on_files = on_files
        self.path: Optional[str] = None
        self._thumb_size = thumb_size
        self._photo = None
        self._hint = hint
        self._title = title
        T = THEME
        side = max(38, int((fs or {}).get("base", 11) * 3.6))

        self.thumb = tk.Label(self, bg=T["sunken"], width=side, height=side,
                              cursor="hand2", bd=0, highlightthickness=1,
                              highlightbackground=T["border"])
        self.thumb.configure(width=0, height=0)
        self.thumb.pack(side="left", padx=(0, 9))
        self.thumb.configure(image="", text="+", fg=T["faint"],
                             width=4, height=2)

        txt = ttk.Frame(self, style="Card.TFrame")
        txt.pack(side="left", fill="both", expand=True)
        self.role = ttk.Label(txt, text=title, style="Card.TLabel")
        self.role.pack(anchor="w")
        self.info = ttk.Label(txt, text=hint, style="CardMuted.TLabel",
                              wraplength=260, justify="left")
        self.info.pack(anchor="w", fill="x")

        for w in (self, self.thumb, self.info, self.role, txt):
            w.bind("<Button-1>", lambda e: self._browse())
        if _HAVE_DND:
            for w in (self, self.thumb, self.info, self.role):
                try:
                    w.drop_target_register(DND_FILES)
                    w.dnd_bind("<<Drop>>", self._on_drop)
                except Exception:
                    pass

    def set_wrap(self, px):
        try:
            self.info.configure(wraplength=max(140, px))
        except Exception:
            pass

    def _browse(self):
        p = filedialog.askopenfilename(
            title=self._title,
            filetypes=[(t("Image maps"), "*.png *.tga *.tif *.tiff *.jpg *.jpeg *.bmp"),
                       (t("All files"), "*.*")])
        if p:
            self.on_files([p])

    def _on_drop(self, event):
        try:
            data = self.tk.splitlist(event.data) if hasattr(self, "tk") else str(event.data).split()
        except Exception:
            data = re.findall(r"\{.?\}|[^\s]+", str(event.data))
        files = [str(d).strip("{}") for d in data]
        files = [f for f in files if os.path.isfile(f)]
        if files:
            self.on_files(files)

    def set_preview(self, arr_f32, note=""):
        """Show generated pixels with no file behind them.

        Used for the MRO an assemble would produce: the file does not exist
        yet, so the slot cannot claim a path, but showing the result is the
        whole point of a preview.
        """
        self.path = None
        im = thumb_from(arr_f32, self._thumb_size)
        try:
            from PIL import ImageTk
            self._photo = ImageTk.PhotoImage(im)
            self.thumb.configure(image=self._photo, text="", width=0, height=0)
        except Exception:
            pass
        self.info.configure(text=note, style="CardMuted.TLabel")

    def set_thumb(self, arr_f32):
        """Replace the thumbnail only, leaving the text under it alone.

        The thread that composes a build preview arrives after the slot already
        names its file; overwriting that with "2048x2048" would throw away the
        one thing the slot is for - telling the user WHICH map is in it.
        """
        try:
            from PIL import ImageTk
            self._photo = ImageTk.PhotoImage(thumb_from(arr_f32, self._thumb_size))
            self.thumb.configure(image=self._photo, text="", width=0, height=0)
        except Exception:
            pass

    def set_path_only(self, path: str, note=""):
        """Fill a slot by name, with no pixels behind it.

        Used for the _D / _N copies on the Build page: they are byte copies, so
        decoding them would cost a 4K read and could not change what gets
        written. The name is the whole answer.
        """
        self.set_file(None)
        self.path = path
        self.info.configure(text=f"{os.path.basename(path)}\n{note}".strip(),
                            style="Card.TLabel")

    def set_file(self, path: Optional[str], arr_f32=None, note=""):
        self.path = path
        if path is None:
            self.thumb.configure(image="", text="+", fg=THEME["faint"],
                                 width=4, height=2)
            self.info.configure(text=note or self._hint, style="CardMuted.TLabel")
            self._photo = None
            return
        if arr_f32 is not None:
            im = thumb_from(arr_f32, self._thumb_size)
            from PIL import ImageTk
            self._photo = ImageTk.PhotoImage(im)
            self.thumb.configure(image=self._photo, text="", width=0, height=0)
        name = os.path.basename(path)
        w = h = "?"
        if arr_f32 is not None:
            h, w = arr_f32.shape[:2]
        style = "Card.TLabel"
        if "DERIVED" in (note or "").upper():
            style = "Card.TLabel"
        self.info.configure(text=f"{name}\n{w}x{h}  {note}".strip(), style=style)



class FolderDrop(ttk.Frame):
    """The primary entry point: a drop target that accepts a FOLDER.

    Separate from DropZone on purpose: DropZone filters its payload with
    os.path.isfile, so a dropped directory is silently discarded there. This one
    inverts that test, and also accepts a dropped *file* by using its parent
    directory - dragging one texture out of a folder almost always means "use
    this folder", and failing silently would be the worst outcome.
    """

    # Deliberately methods, not class constants. A class-level string is
    # evaluated once at import, which would freeze the prompt into whatever
    # language was active before the user ever got to pick one.
    @staticmethod
    def prompt():
        return t("Drop a texture folder here      or click to browse")

    @staticmethod
    def hint():
        return t("every asset inside is found and paired automatically")

    def __init__(self, master, on_folder, on_rescan=None, fs=None):
        super().__init__(master, style="Card.TFrame", padding=(10, 9))
        self.on_folder = on_folder
        self.on_rescan = on_rescan or (lambda: None)
        self.folder: Optional[str] = None
        T = THEME
        fs = fs or {"base": 11, "small": 9}

        self.icon = tk.Label(self, text="\U0001f4c1", bg=T["surface"],
                             fg=T["accent"], cursor="hand2",
                             font=("Segoe UI Emoji", fs["base"] + 7))
        self.icon.pack(side="left", padx=(2, 10))

        mid = ttk.Frame(self, style="Card.TFrame")
        mid.pack(side="left", fill="both", expand=True)
        self.lbl = ttk.Label(mid, text=self.prompt(), style="Card.TLabel",
                             cursor="hand2")
        self.lbl.pack(anchor="w")
        self.sub = ttk.Label(mid, text=self.hint(),
                             style="CardMuted.TLabel", cursor="hand2")
        self.sub.pack(anchor="w")

        self.btn = ttk.Button(self, text=t("Re-scan"), command=self._rescan)
        self.btn.pack(side="right", padx=(8, 0))
        self.browse = ttk.Button(self, text=t("Browse..."), command=self._browse)
        self.browse.pack(side="right")

        for w in (self, self.icon, self.lbl, self.sub, mid):
            w.bind("<Button-1>", lambda e: self._browse())
        if _HAVE_DND:
            for w in (self, self.icon, self.lbl, self.sub):
                try:
                    w.drop_target_register(DND_FILES)
                    w.dnd_bind("<<Drop>>", self._on_drop)
                except Exception:
                    pass

    def _browse(self):
        p = filedialog.askdirectory(title=t("Pick a folder of textures"))
        if p:
            self.set_folder(p)
            self.on_folder(p)

    def _rescan(self):
        self.on_rescan()

    def _on_drop(self, event):
        try:
            data = self.tk.splitlist(event.data)
        except Exception:
            data = re.findall(r"\{.*?\}|[^\s]+", str(event.data))
        paths = [str(d).strip("{}") for d in data]
        for p in paths:
            if os.path.isdir(p):
                self.set_folder(p)
                self.on_folder(p)
                return
        # Dropped a file, not a folder: use the folder it lives in.
        for p in paths:
            if os.path.isfile(p):
                d = os.path.dirname(p)
                if os.path.isdir(d):
                    self.set_folder(d)
                    self.on_folder(d)
                    return

    def set_folder(self, folder: Optional[str]):
        self.folder = folder
        if folder:
            self.lbl.configure(text=os.path.basename(folder.rstrip("\\/")) or folder)
            self.sub.configure(text=folder)
        else:
            self.lbl.configure(text=self.prompt())
            self.sub.configure(text=self.hint())

    def set_count(self, total: int, ready: int):
        """Show the scan outcome on the card itself.

        The count belongs here rather than only in the log: this card is where
        the user just dropped something, so it is where they look to find out
        whether anything was actually recognised.
        """
        if not self.folder:
            return
        if total == 0:
            self.sub.configure(
                text=t("{folder}   -   nothing recognised", folder=self.folder))
        else:
            self.sub.configure(
                text=t("{folder}   -   {total} asset(s), {ready} ready",
                       folder=self.folder, total=total, ready=ready))



class Collapsible(ttk.Frame):
    """A titled section that can be folded away.

    Advanced packing controls are hidden by default: with the studio convention
    as the shipped default, the split slider and manual band edges are not just
    unnecessary but actively misleading, because moving them silently leaves the
    studio convention. `body` is the frame to put content in.
    """

    def __init__(self, master, title, open_=False, note="", on_toggle=None):
        super().__init__(master)
        self._open = bool(open_)
        self._title = title
        self._on_toggle = on_toggle
        self.header = ttk.Button(self, text="", command=self.toggle, style="Toolbutton")
        self.header.pack(fill="x")
        self.body = ttk.Frame(self, padding=(8, 4, 2, 2))
        self._note = note
        if note:
            ttk.Label(self.body, text=note, foreground="#8a5a00",
                      wraplength=300, justify="left").pack(anchor="w", pady=(0, 4))
        self._sync()

    def _sync(self):
        self.header.configure(text=("\u25bc  " if self._open else "\u25b6  ") + self._title)
        if self._open:
            self.body.pack(fill="x")
        else:
            self.body.forget()

    def toggle(self):
        self._open = not self._open
        self._sync()
        if self._on_toggle:
            try:
                self._on_toggle(self._open)
            except Exception:
                pass

    def set_open(self, state: bool):
        self._open = bool(state)
        self._sync()

    def is_open(self) -> bool:
        return self._open


class Numeric(ttk.Frame):
    def __init__(self, master, label, value, from_, to, step, callback, width=8):
        super().__init__(master)
        self.callback = callback
        self.var = tk.StringVar(value=str(value))
        ttk.Label(self, text=label, width=13, anchor="w").pack(side="left")
        self.spin = ttk.Spinbox(self, from_=from_, to=to, increment=step, width=width,
                                textvariable=self.var, command=self._fire)
        self.spin.pack(side="left")
        self.spin.bind("<Return>", lambda e: self._fire())
        self.spin.bind("<FocusOut>", lambda e: self._fire())

    def _fire(self):
        try:
            v = float(self.var.get())
        except ValueError:
            return
        self.callback()

    def get(self) -> float:
        try:
            return float(self.var.get())
        except ValueError:
            return 0.0

    def set(self, v):
        self.var.set(f"{v:g}")


class Slider(ttk.Frame):
    """Label + slider + numeric entry, all kept in sync. Fires on drag."""

    def __init__(self, master, label, value, from_, to, callback,
                 step=0.01, fmt="{:.3f}", width=6):
        super().__init__(master)
        self.callback = callback
        self.fmt = fmt
        self._from, self._to, self._step = from_, to, step
        self._guard = False

        ttk.Label(self, text=label, width=11, anchor="w").pack(side="left")
        self.var = tk.DoubleVar(value=value)
        self.scale = ttk.Scale(self, from_=from_, to=to, variable=self.var,
                              orient="horizontal", command=self._on_scale)
        self.scale.pack(side="left", fill="x", expand=True, padx=(0, 4))
        self.entry_var = tk.StringVar(value=fmt.format(value))
        self.entry = ttk.Entry(self, textvariable=self.entry_var, width=width, justify="right")
        self.entry.pack(side="left")
        self.entry.bind("<Return>", self._on_entry)
        self.entry.bind("<FocusOut>", self._on_entry)

    def _snap(self, v):
        if self._step:
            v = round(round(v / self._step) * self._step, 6)
        return min(self._to, max(self._from, v))

    def _on_scale(self, _=None):
        if self._guard:
            return
        v = self._snap(self.var.get())
        self._guard = True
        self.entry_var.set(self.fmt.format(v))
        self._guard = False
        self.callback()

    def _on_entry(self, _=None):
        try:
            v = self._snap(float(self.entry_var.get()))
        except ValueError:
            self.entry_var.set(self.fmt.format(self.get()))
            return
        self._guard = True
        self.var.set(v)
        self.entry_var.set(self.fmt.format(v))
        self._guard = False
        self.callback()

    def get(self) -> float:
        return self._snap(self.var.get())

    def set(self, v, fire=False):
        v = self._snap(v)
        self._guard = True
        self.var.set(v)
        self.entry_var.set(self.fmt.format(v))
        self._guard = False
        if fire:
            self.callback()

    def enable(self, on: bool):
        state = "normal" if on else "disabled"
        self.scale.configure(state=state)
        self.entry.configure(state=state)


class BandBar(tk.Canvas):
    """Horizontal 0..1 bar showing where the metal band, guard gap and spec band sit."""

    def __init__(self, master, height=44, fs=None):
        # Canvas text does not inherit the named ttk fonts, so the sizes have to
        # be passed in explicitly or this widget stays tiny when the user scales
        # the rest of the UI up.
        self.fs = fs or {"small": 8, "canvas": 7}
        height = max(height, int(self.fs["small"] * 7.0))
        super().__init__(master, height=height, bg=THEME["surface"],
                         highlightthickness=1, highlightbackground=THEME["border"])
        self._h = height
        self.bind("<Configure>", lambda e: self.redraw())
        self._st = None
        self._levels = (0, 0)

    def update_settings(self, st: PackSettings, levels):
        self._st = st
        self._levels = levels
        self.redraw()

    def redraw(self):
        self.delete("all")
        if self._st is None:
            return
        r = self._st.resolved()
        w = max(1, self.winfo_width())
        h = self._h
        tick_h = self.fs["canvas"] + 6
        lab_h = self.fs["small"] + 8
        top = lab_h
        bh = max(8, h - lab_h - tick_h - 8)

        def x(v):
            return int(v * (w - 2)) + 1

        # spec band
        self.create_rectangle(x(r.spec_lo), top, x(r.spec_hi), top + bh,
                              fill=THEME["spec"], outline="")
        # guard gap
        if r.metal_lo > r.spec_hi:
            self.create_rectangle(x(r.spec_hi), top, x(r.metal_lo), top + bh,
                                  fill=THEME["sunken"], outline="")
        # metal band
        self.create_rectangle(x(r.metal_lo), top, x(r.metal_hi), top + bh,
                              fill=THEME["metal"], outline="")
        # split marker
        sx = x(self._st.decode_threshold())
        self.create_line(sx, top - 3, sx, top + bh + 3, fill=THEME["text"], width=2)

        ml, sl = self._levels
        # Labels sit ABOVE the bar, not inside it. The studio spec band is only
        # 26 levels wide (10% of the bar), so an inside label either overflows
        # into the neighbouring band or has to shrink until it is unreadable -
        # exactly the problem being fixed here.
        pm_lo, pm_hi, ps_lo, ps_hi = self._st.bands_ps()
        f_band = ("Segoe UI", self.fs["small"], "bold")
        f_tick = ("Segoe UI", self.fs["canvas"])

        def band_label(lo, hi, text, colour):
            cx = (x(lo) + x(hi)) // 2
            half = self.create_text(cx, lab_h // 2, text=text, fill=colour,
                                    font=f_band, anchor="center")
            # keep it inside the canvas
            bx1, _, bx2, _ = self.bbox(half)
            if bx1 < 2:
                self.move(half, 2 - bx1, 0)
            elif bx2 > w - 2:
                self.move(half, (w - 2) - bx2, 0)

        if r.spec_hi - r.spec_lo > 0.005:
            band_label(r.spec_lo, r.spec_hi, f"SPEC {ps_lo}-{ps_hi} ({sl} lv)", THEME["spec"])
        if r.metal_hi - r.metal_lo > 0.005:
            band_label(r.metal_lo, r.metal_hi, f"METAL {pm_lo}-{pm_hi} ({ml} lv)", THEME["metal"])
        for v in (0.0, 0.25, 0.5, 0.75, 1.0):
            self.create_text(min(w - 14, max(14, x(v))), h - tick_h // 2,
                             text=f"{unit_to_ps(v)}", fill=THEME["faint"], font=f_tick)
        self.create_text(sx, h - tick_h // 2,
                         text=t("thr {ps}", ps=unit_to_ps(self._st.decode_threshold())),
                         fill=THEME["text"], font=("Segoe UI", self.fs["canvas"], "bold"))


# --------------------------------------------------------------------------- #
#  App
# --------------------------------------------------------------------------- #
class App:
    def __init__(self, root):
        self.root = root
        self.root.title(f"{APP_NAME} v{APP_VERSION}")

        # Text size is applied BEFORE any widget is built so the initial layout
        # is measured at the real font size; doing it after leaves panes sized
        # for 9 pt text with 16 pt content crammed into them.
        self.ui_prefs = load_ui_prefs()
        self.fs = apply_ui_scale(self.root, self.ui_prefs["scale"])
        # Sized so the fixed-width input column AND a usable 2x2 preview grid
        # both fit without scrolling horizontally. The input column itself
        # grows with the font, so the window has to grow faster than the text.
        grow = max(0, self.fs["base"] - 9) * 62
        self.root.geometry(f"{1320 + grow}x{900 + int(grow * 0.45)}")
        self.root.minsize(1120, 740)

        self.st = load_last_settings() or PackSettings()
        self.mro_arr = None
        self.mro_info = None
        self.spec_arr = None
        self.spec_info = None
        self.metal_arr = None           # optional separate metallic map
        self.basecolor_arr = None       # fallback source when no spec map exists
        self.basecolor_path = None
        self._resized = []              # maps resampled to the MRO, for the log
        self.spec_derived = False       # True when spec came from basecolor
        self.spec_derived_note = ""
        self.result = None              # packed single-channel float32
        self.stats = None
        self.result_st = None           # the settings that produced self.result
        self._photos = []
        self._worker = None
        self._pending = None
        self._busy = False

        # Unified single/batch state: one scan produces `assets`, `current` is
        # whichever one the preview is showing. A single asset is just a batch
        # of one, so there is no separate "single" mode to keep in sync.
        self.assets = []
        self.current = None
        self.scan_root = None
        self._rows = {}
        self._badges = []               # tk.Label step badges, for _set_scale

        self._queue = queue.Queue()
        self._build_ui()
        self._sync_from_settings()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(100, self._poll)

    # ---------------- UI ---------------- #
    def _build_ui(self):
        T = THEME
        setup_styles(self.root, self.fs)

        self._build_header()

        # One page, no Single/Batch tabs. They were the same operation split in
        # two: "Single" was a batch of one that happened to show a preview, and
        # the two halves used different pairing logic, so a folder that worked
        # in one could fail in the other. Now one scan feeds both, and the
        # preview simply follows whichever asset is selected.
        main = ttk.Frame(self.root, padding=(12, 8, 12, 0))
        main.pack(fill="both", expand=True)

        self.col_w = 396 + max(0, self.fs["base"] - 9) * 30
        left = ttk.Frame(main, width=self.col_w)
        left.pack(side="left", fill="y", padx=(0, 12))
        left.pack_propagate(False)

        right = ttk.Frame(main)
        right.pack(side="left", fill="both", expand=True)

        self._build_input_column(left)
        # Actions first: it pins itself to the bottom, so the preview grid gets
        # only the space that is genuinely left over rather than squeezing the
        # button out of the window.
        self._build_actions(right)
        self._build_preview(right)
        self._build_log()
        # Last, because it fills the list and selects an asset, and both need
        # the widgets above to exist. It also restores the page the user was on
        # before a language switch rebuilt the window.
        self._set_page(self.ui_prefs.get("page", "pack"))

    def _build_header(self):
        T = THEME
        bar = ttk.Frame(self.root, padding=(14, 10, 14, 6))
        bar.pack(fill="x")
        self.title_lbl = ttk.Label(bar, text=APP_NAME, style="Title.TLabel")
        self.title_lbl.pack(side="left")
        ttk.Label(bar, text=f"v{APP_VERSION}", style="Faint.TLabel").pack(
            side="left", padx=(8, 0), pady=(4, 0))
        ttk.Label(bar, text=t("metallic + specular packed into one MRO channel"),
                  style="Muted.TLabel").pack(side="left", padx=(14, 0), pady=(4, 0))

        ttk.Button(bar, text=t("Decode snippet"),
                   command=self._show_snippet).pack(side="right")
        ttk.Button(bar, text=t("Load preset"), command=self._load_preset).pack(
            side="right", padx=6)
        ttk.Button(bar, text=t("Save preset"), command=self._save_preset).pack(side="right")

        # Text size lives in the header so it is findable when the UI is too
        # small to read - which is the only time anyone looks for it.
        tsf = ttk.Frame(bar)
        tsf.pack(side="right", padx=(0, 18))
        ttk.Label(tsf, text=t("Text"), style="Muted.TLabel").pack(side="left", padx=(0, 5))
        self.scale_var = tk.StringVar(value=self.ui_prefs["scale"])
        cb = ttk.Combobox(tsf, textvariable=self.scale_var, state="readonly",
                          width=13, values=[t(UI_SCALES[k]["label"])
                                            for k in UI_SCALE_ORDER])
        cb.set(t(UI_SCALES[self.ui_prefs["scale"]]["label"]))
        cb.pack(side="left")
        cb.bind("<<ComboboxSelected>>", self._on_scale_change)
        ttk.Button(tsf, text="A-", width=3,
                   command=lambda: self._bump_scale(-1)).pack(side="left", padx=(5, 0))
        ttk.Button(tsf, text="A+", width=3,
                   command=lambda: self._bump_scale(1)).pack(side="left", padx=2)

        # Language sits next to text size: both are "I cannot read this"
        # controls, so they belong in the same place. The label is the globe
        # glyph rather than the word "Language" precisely because someone who
        # needs this control may not be able to read that word.
        lgf = ttk.Frame(bar)
        lgf.pack(side="right", padx=(0, 16))
        ttk.Label(lgf, text="\U0001f310", style="Muted.TLabel").pack(
            side="left", padx=(0, 5))
        self.lang_var = tk.StringVar()
        self._lang_order = ("auto", "en", "zh")
        lcb = ttk.Combobox(lgf, textvariable=self.lang_var, state="readonly",
                           width=11,
                           values=[LANG_LABELS[k] for k in self._lang_order])
        lcb.set(LANG_LABELS.get(self.ui_prefs.get("lang", "auto"), LANG_LABELS["auto"]))
        lcb.pack(side="left")
        lcb.bind("<<ComboboxSelected>>", self._on_lang_change)
        self.lang_cb = lcb

        sep = ttk.Separator(self.root, orient="horizontal")
        sep.pack(fill="x", padx=14, pady=(2, 0))

    # ---------------- left column: source -> page -> settings ------------- #
    def _build_input_column(self, parent):
        """Everything that is an input, top to bottom in the order it is used."""
        T = THEME
        col_w = self.col_w

        # A single scroll for the whole input column: at 16 pt with the advanced
        # sections open this is far taller than any window.
        canvas = tk.Canvas(parent, highlightthickness=0, bg=T["bg"],
                           width=col_w - 18)
        sb = ttk.Scrollbar(parent, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        inner = ttk.Frame(canvas)
        win = canvas.create_window((0, 0), window=inner, anchor="nw")
        inner.bind("<Configure>",
                   lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(win, width=e.width))

        def _wheel(e):
            canvas.yview_scroll(int(-1 * (e.delta / 120)), "units")
        canvas.bind_all("<MouseWheel>", _wheel, add="+")
        self.wrap = col_w - 60

        # ---- step 1: source (shared by both pages) ---- #
        self._step(inner, "1", t("Source"))
        self.folder_zone = FolderDrop(inner, self._on_folder,
                                      on_rescan=self._rescan, fs=self.fs)
        self.folder_zone.pack(fill="x")

        opt = ttk.Frame(inner)
        opt.pack(fill="x", pady=(5, 0))
        self.recurse_var = tk.BooleanVar(value=bool(self.ui_prefs.get("recursive", True)))
        ttk.Checkbutton(opt, text=t("Include subfolders"), variable=self.recurse_var,
                        command=self._on_recurse_toggle).pack(side="left")
        self.scan_lbl = ttk.Label(opt, text="", style="Muted.TLabel")
        self.scan_lbl.pack(side="right")

        # ---- steps 2 and 3: one page per operation ---- #
        # Packing and building are different jobs with different inputs, so each
        # gets its own list and its own slots. Sharing them meant one list that
        # mixed "has an MRO" with "needs an MRO", and one set of slots that
        # meant something different depending on which row happened to be
        # selected - including an MRO slot that was repurposed as the thumbnail
        # for a file that did not exist yet.
        #
        # The scan itself is shared, so switching pages never costs a re-scan,
        # and so is the packing section below: the band layout it defines is the
        # same one both operations write into R.
        self.nb = ttk.Notebook(inner)
        self.nb.pack(fill="x", pady=(12, 0))
        self.page_pack = ttk.Frame(self.nb, padding=(0, 9, 0, 0))
        self.page_build = ttk.Frame(self.nb, padding=(0, 9, 0, 0))
        self.nb.add(self.page_pack, text=t("Pack"))
        self.nb.add(self.page_build, text=t("Build"))
        self.nb.bind("<<NotebookTabChanged>>", self._on_page_change)
        self._sel_lbls = {}
        self._build_pack_page(self.page_pack)
        self._build_build_page(self.page_build)

        # ---- step 4: packing (shared) ---- #
        self._step(inner, "4", t("Packing"), pady=(14, 4),
                   hint=t("both pages"))
        self._build_settings(inner)

    # ---------------- the two pages ---------------- #
    def _build_pack_page(self, parent):
        """Existing MRO + spec/metal  ->  overwrite the MRO in place."""
        self._step(parent, "2", t("Assets"), pady=(0, 4))
        self.tree_pack = self._build_tree(parent)
        self._build_sel_row(parent, "pack")
        self.folder_note = self._note_label(parent)
        self._step(parent, "3", t("Maps"), pady=(14, 4),
                   hint=t("drop a file on a slot to override"))
        thumb = (120, 120)
        self.dz_mro = DropZone(parent, t("MRO  -  gets overwritten"),
                               t("drop the MRO / SRO / ORM texture here"),
                               self._on_mro, thumb_size=thumb, fs=self.fs)
        self.dz_mro.pack(fill="x", pady=(0, 5))
        self.dz_spec = DropZone(parent, t("Specular"),
                                t("drop a Spec texture, or a BaseColor map to derive one"),
                                self._on_spec, thumb_size=thumb, fs=self.fs)
        self.dz_spec.pack(fill="x", pady=(0, 5))
        self.dz_metal = DropZone(parent, t("Metallic  (optional)"),
                                 t("empty = use MRO.R as the metallic signal"),
                                 self._on_metal, thumb_size=thumb, fs=self.fs)
        self.dz_metal.pack(fill="x")
        for dz in (self.dz_mro, self.dz_spec, self.dz_metal):
            dz.set_wrap(self.wrap - 70)

    def _build_build_page(self, parent):
        """Loose channel maps  ->  a new, correctly named T_*_MRO."""
        v = ASSEMBLE_DEFAULTS
        self._step(parent, "2", t("Assets"), pady=(0, 4))
        self.tree_build = self._build_tree(parent)
        self._build_sel_row(parent, "build")
        self.folder_note_b = self._note_label(parent)
        self._step(parent, "3", t("Channel maps"), pady=(14, 4),
                   hint=t("drop a file on a slot to override"))
        # Smaller thumbnails than the Pack page: six slots instead of three, and
        # what matters here is the file NAME under each slot, not the picture.
        thumb = (76, 76)
        for attr, title, hint in (
                ("dz_rough", t("Roughness"),
                 t("written to G  -  no map here = {v}", v=v["rough"])),
                ("dz_ao", t("AO"),
                 t("written to B  -  no map here = {v}", v=v["ao"])),
                ("dz_bmetal", t("Metallic  (optional)"),
                 t("packed into R  -  no map here = {v}", v=v["metal"])),
                ("dz_bspec", t("Specular  (optional)"),
                 t("packed into R  -  no map here = {v}", v=v["spec"])),
                ("dz_base", t("BaseColor  (optional)"),
                 t("copied to {what}", what="_D")),
                ("dz_norm", t("Normal  (optional)"),
                 t("copied to {what}", what="_N"))):
            kind = {"dz_rough": "rough", "dz_ao": "ao", "dz_bmetal": "metal",
                    "dz_bspec": "spec", "dz_base": "basecolor",
                    "dz_norm": "normal"}[attr]
            dz = DropZone(parent, title, hint,
                          lambda f, k=kind: self._on_chan_map(f, k),
                          thumb_size=thumb, fs=self.fs)
            dz.pack(fill="x", pady=(0, 4))
            dz.set_wrap(self.wrap - 70)
            setattr(self, attr, dz)

        out = ttk.Frame(parent, style="Card.TFrame", padding=(10, 8))
        out.pack(fill="x", pady=(8, 0))
        ttk.Label(out, text=t("Output"), style="Card.TLabel").pack(anchor="w")
        self.build_out_lbl = ttk.Label(out, text=t("nothing loaded"),
                                       style="CardMuted.TLabel",
                                       wraplength=max(140, self.wrap - 20),
                                       justify="left")
        self.build_out_lbl.pack(anchor="w", fill="x", pady=(3, 0))

    def _build_tree(self, parent):
        """One asset list. Two of these exist - see _set_page."""
        T = THEME
        col_w = self.col_w
        wrapf = ttk.Frame(parent, style="Card.TFrame", padding=1)
        wrapf.pack(fill="x")
        cols = ("run", "asset", "status")
        tv = ttk.Treeview(wrapf, columns=cols, show="headings", height=8,
                          selectmode="browse")
        # Status is sized from the font rather than fixed at 128 px: at 16 pt
        # "derived spec" does not fit in 128 and was silently clipped.
        stat_w = int(self.fs["base"] * 10.5)
        # Run gets the same treatment. It holds only "[ ]" / "[x]", but at a
        # hardcoded 44 px that glyph clipped at 13-16 pt and - worse - clicks
        # meant for the checkbox landed past the column edge in Asset, which
        # just selects. The user saw "the checkbox does not work some of the
        # time", because it depended on which text size they were at and where
        # exactly in the box they clicked.
        run_w = max(44, int(self.fs["base"] * 4.2))
        # NB: the heading variable is `head`, not `t` - `t` is the translation
        # function and shadowing it here would silently break every string in
        # this method.
        for c, w, head, anchor in (("run", run_w, t("Run"), "center"),
                                   ("asset", max(150, col_w - 70 - stat_w - run_w + 44), t("Asset"), "w"),
                                   ("status", stat_w, t("Status"), "w")):
            tv.heading(c, text=head)
            tv.column(c, width=w, anchor=anchor,
                      stretch=(c == "asset"),
                      minwidth=(run_w if c == "run" else 90))
        tv.pack(fill="x")
        tv.bind("<Button-1>", self._tree_click)
        tv.bind("<<TreeviewSelect>>", self._on_asset_select)
        for tag, col in (("ready", T["ok"]), ("derived", T["warn"]),
                         ("bad", T["faint"]), ("done", T["accent"]),
                         ("failed", T["err"])):
            tv.tag_configure(tag, foreground=col)
        if _HAVE_DND:
            try:
                tv.drop_target_register(DND_FILES)
                tv.dnd_bind("<<Drop>>", self._tree_drop)
            except Exception:
                pass
        return tv

    def _build_sel_row(self, parent, page):
        selrow = ttk.Frame(parent)
        selrow.pack(fill="x", pady=(5, 0))
        ttk.Button(selrow, text=t("All"), width=5, style="Link.TButton",
                   command=lambda: self._tree_set_all(True)).pack(side="left")
        ttk.Button(selrow, text=t("None"), width=6, style="Link.TButton",
                   command=lambda: self._tree_set_all(False)).pack(side="left", padx=2)
        lab = ttk.Label(selrow, text="", style="Muted.TLabel")
        lab.pack(side="right")
        self._sel_lbls[page] = lab

    def _note_label(self, parent):
        """The per-asset report block. Monospace: it is column-aligned."""
        lab = tk.Label(parent, text="", justify="left", anchor="w",
                       bg=THEME["bg"], fg=THEME["muted"],
                       font=("Consolas", self.fs["small"]))
        lab.pack(fill="x", pady=(6, 0))
        return lab

    # ---------------- page switching ---------------- #
    @staticmethod
    def _page_of(a) -> str:
        """Which page owns an asset.

        A property of the ASSET, not of the current page, so _select_asset can
        be handed a row from either list and land on the right one.
        """
        return "build" if (a.assemble or a.assembled_out) else "pack"

    def _page_assets(self, page=None):
        """The rows a page is responsible for.

        Build owns the sets that have no packed MRO - including the ones the
        tool already built, which are its own output and must not be packed
        again in place.
        """
        build = (page or self.page) == "build"
        return [a for a in getattr(self, "assets", [])
                if (a.assemble or a.assembled_out) == build]

    def _page_note(self):
        return self.folder_note_b if self.page == "build" else self.folder_note

    def _note_for(self, a):
        """Which report block to write into, from the asset rather than the
        page: _select_asset can be handed an asset from the other page."""
        return self.folder_note_b if self._page_of(a) == "build" \
            else self.folder_note

    def _on_page_change(self, _event=None):
        try:
            idx = self.nb.index(self.nb.select())
        except Exception:
            return
        self._set_page("build" if idx == 1 else "pack")

    def _set_page(self, name, select=True):
        """Switch pages and re-point every shared widget at the visible one.

        `self.tree` / `self.sel_lbl` stay names for "the active ones" so the
        rest of the class - row refresh, run worker, tests - does not have to
        know two lists exist.

        `select=False` is for _select_asset, which is already on its way to
        showing a specific asset: letting _apply_page pick one as well would
        put the two in a loop.
        """
        self.page = name
        self.tree = self.tree_build if name == "build" else self.tree_pack
        try:
            want = 1 if name == "build" else 0
            # Selecting the same tab does not fire the event, so this cannot
            # recurse back through _on_page_change.
            if self.nb.index(self.nb.select()) != want:
                self.nb.select(want)
        except Exception:
            pass
        try:
            self.ui_prefs["page"] = name
            save_ui_prefs(self.ui_prefs)
        except Exception:
            pass
        self._apply_page(select=select)

    def _apply_page(self, select=True):
        build = self.page == "build"
        try:
            self.btn_write.configure(
                text=t("Build MRO") if build else t("Pack and overwrite"))
        except Exception:
            pass
        # Save As / Restore only mean anything for a file that already exists.
        # They live in their own frame so hiding them cannot reorder the bar.
        frame = getattr(self, "pack_only", None)
        if frame is not None:
            try:
                if build:
                    frame.pack_forget()
                else:
                    frame.pack(side="left", before=getattr(self, "btn_open", None))
            except Exception:
                pass
        lbl = getattr(self, "_sel_lbls", {}).get(self.page)
        if lbl is not None:
            self.sel_lbl = lbl
        self._set_preview_titles(build)

        self._fill_tree()
        if not select:
            return
        cur = getattr(self, "current", None)
        if cur is not None and self._page_of(cur) == self.page:
            self._select_asset(cur)
            return
        pool = self._page_assets()
        if pool:
            self._select_asset(next((a for a in pool if a.ready), pool[0]))

    def _set_preview_titles(self, build):
        """The four preview cells mean different things on each page.

        On Pack there is a before and after for the same channel; on Build
        there is no before, and the honest comparison is the three source
        channels against the composed result.
        """
        self.pv_titles = {
            "before": t("Roughness  (G)"),
            "after": t("Packed R  (metal+spec)"),
            "packed": t("Result  (RGB)"),
            "zones": t("AO  (B)"),
        } if build else {
            "before": t("MRO.R  (before)"),
            "after": t("Packed channel  (after)"),
            "packed": t("Result  (RGB)"),
            "zones": t("Branch map  (red=metal / cyan=spec)"),
        }
        for key, (_lab, cap) in getattr(self, "pv_labels", {}).items():
            try:
                cap.configure(text=self.pv_titles[key])
            except Exception:
                pass

    def _step(self, parent, num, title, pady=(0, 4), hint=""):
        """A numbered section heading, so the order of operations is visible."""
        f = ttk.Frame(parent)
        f.pack(fill="x", pady=pady)
        badge = tk.Label(f, text=num, bg=THEME["accent"], fg="#ffffff",
                         width=2, font=("Segoe UI", self.fs["small"], "bold"))
        badge.pack(side="left", padx=(0, 7))
        # tk.Label ignores the named Tk fonts, so _set_scale has to retarget
        # each badge by hand; keep the list so it can.
        self._badges.append(badge)
        ttk.Label(f, text=title, style="Step.TLabel").pack(side="left")
        if hint:
            ttk.Label(f, text=hint, style="Faint.TLabel").pack(side="right")
        return f

    def _build_settings(self, inner):
        T = THEME
        cvf = ttk.Frame(inner, style="Card.TFrame", padding=(10, 8))
        cvf.pack(fill="x")
        self.conv_var = tk.StringVar(value="studio")
        for val, label, sub, cmd in (
                ("studio", t("Studio S-channel"),
                 t("metal PS 180-255    spec PS 115-140"),
                 lambda: self._set_convention("studio")),
                ("even", t("Even 50 / 50"),
                 t("metal PS 128-255    spec PS 0-125"),
                 lambda: self._set_convention("even")),
                ("custom", t("Custom"), t("opens the band controls below"),
                 self._on_custom_convention)):
            ttk.Radiobutton(cvf, text=label, value=val, variable=self.conv_var,
                            command=cmd).pack(anchor="w", pady=(0 if val == "studio" else 5, 0))
            ttk.Label(cvf, text=sub, style="CardMuted.TLabel").pack(anchor="w", padx=(24, 0))

        self.bandbar = BandBar(inner, fs=self.fs)
        self.bandbar.pack(fill="x", pady=(8, 4))
        self.conv_note = ttk.Label(inner, text="", style="Warn.TLabel",
                                   wraplength=self.wrap, justify="left")
        self.conv_note.pack(anchor="w")

        adv_open = bool(self.ui_prefs.get("show_advanced"))

        self.sec_bands = Collapsible(
            inner, t("Band edges"), open_=adv_open,
            on_toggle=self._on_advanced_toggle,
            note=t("Changing these leaves the studio convention. The shader "
                   "constants must be updated to match - re-copy the decode snippet."))
        self.sec_bands.pack(fill="x", pady=2)
        sf = self.sec_bands.body

        self.link_var = tk.BooleanVar(value=self.st.link_split)
        ttk.Checkbutton(sf, text=t("Linked split (one slider)"), variable=self.link_var,
                        command=self._on_link_toggle).pack(anchor="w")
        self.s_split = Slider(sf, t("Split"), self.st.split, 0.05, 0.95, self._on_setting, step=0.005)
        self.s_split.pack(fill="x", pady=(4, 1))
        self.s_guard = Slider(sf, t("Guard gap"), self.st.guard, 0.0, 0.05, self._on_setting, step=0.005)
        self.s_guard.pack(fill="x", pady=1)

        qf = ttk.Frame(sf)
        qf.pack(fill="x", pady=(4, 0))
        for lbl, val in (("50 / 50", 0.50), ("25 / 75", 0.25), ("75 / 25", 0.75)):
            ttk.Button(qf, text=lbl, width=8,
                       command=lambda v=val: self._set_split(v)).pack(side="left", padx=1)
        ttk.Button(qf, text=t("Analyze..."), command=self._analyze_split).pack(side="left", padx=(4, 0))

        self.mf_manual = ttk.LabelFrame(sf, text=t("Manual band edges"), padding=6)
        self.mf_manual.pack(fill="x", pady=(6, 0))
        # Step is one 8-bit level, not 0.01. A convention written in Photoshop
        # levels must be exactly representable: PS 180 is 0.705882, which on a
        # 0.01 grid snaps to 0.71 = PS 181 and silently loses a level off the
        # band. Snapping to 1/255 makes every integer PS level exact and makes a
        # drag move the edge by exactly one level.
        _ps_step = 1.0 / 255.0
        self.s_metal_lo = Slider(self.mf_manual, t("Metal lo"), self.st.metal_lo, 0.0, 1.0,
                                 self._on_setting, step=_ps_step)
        self.s_metal_hi = Slider(self.mf_manual, t("Metal hi"), self.st.metal_hi, 0.0, 1.0,
                                 self._on_setting, step=_ps_step)
        self.s_spec_lo = Slider(self.mf_manual, t("Spec lo"), self.st.spec_lo, 0.0, 1.0,
                                self._on_setting, step=_ps_step)
        self.s_spec_hi = Slider(self.mf_manual, t("Spec hi"), self.st.spec_hi, 0.0, 1.0,
                                self._on_setting, step=_ps_step)
        for w in (self.s_metal_lo, self.s_metal_hi, self.s_spec_lo, self.s_spec_hi):
            w.pack(fill="x", pady=1)
        self.n_thresh = Slider(sf, t("Metal thresh"), self.st.metal_threshold, 0.0, 1.0,
                               self._on_setting, step=0.01)
        self.n_thresh.pack(fill="x", pady=(4, 0))

        self.mode_var = tk.StringVar(value=self.st.mode)
        mf = ttk.Frame(sf)
        mf.pack(fill="x", pady=(6, 0))
        ttk.Label(mf, text=t("Mode")).pack(side="left")
        ttk.Radiobutton(mf, text=t("Zone (safe)"), value="zone", variable=self.mode_var,
                        command=self._on_setting).pack(side="left", padx=(6, 0))
        ttk.Radiobutton(mf, text=t("Add (clips)"), value="add", variable=self.mode_var,
                        command=self._on_setting).pack(side="left", padx=(6, 0))

        # ---- source range ---- #
        self.sec_range = Collapsible(inner, t("Source range"), open_=adv_open,
                                     on_toggle=self._on_advanced_toggle,
                                     note=t("Auto-fit is on and should stay on for the "
                                            "studio convention: the 26-level spec band "
                                            "keeps only 14 levels without it."))
        self.sec_range.pack(fill="x", pady=2)
        rf = self.sec_range.body
        self.mauto_var = tk.BooleanVar(value=self.st.metal_auto_range)
        ttk.Checkbutton(rf, text=t("Auto-fit metallic range"), variable=self.mauto_var,
                        command=self._on_range_toggle).pack(anchor="w")
        self.s_min = Slider(rf, t("Metal in lo"), self.st.metal_in_lo, 0.0, 1.0, self._on_setting)
        self.s_max = Slider(rf, t("Metal in hi"), self.st.metal_in_hi, 0.0, 1.0, self._on_setting)
        self.s_min.pack(fill="x", pady=1)
        self.s_max.pack(fill="x", pady=1)
        self.sauto_var = tk.BooleanVar(value=self.st.spec_auto_range)
        ttk.Checkbutton(rf, text=t("Auto-fit specular range"), variable=self.sauto_var,
                        command=self._on_range_toggle).pack(anchor="w", pady=(4, 0))
        self.s_smin = Slider(rf, t("Spec in lo"), self.st.spec_in_lo, 0.0, 1.0, self._on_setting)
        self.s_smax = Slider(rf, t("Spec in hi"), self.st.spec_in_hi, 0.0, 1.0, self._on_setting)
        self.s_smin.pack(fill="x", pady=1)
        self.s_smax.pack(fill="x", pady=1)
        self.n_pct = Numeric(rf, t("Trim pct"), self.st.auto_percentile, 0.0, 5.0, 0.1, self._on_setting)
        self.n_pct.pack(fill="x", pady=(3, 0))
        self.range_note = ttk.Label(inner, text="", style="Ok.TLabel",
                                    wraplength=self.wrap, justify="left")
        self.range_note.pack(anchor="w", pady=(2, 4))

        # ---- channels / grade ---- #
        self.sec_chan = Collapsible(inner, t("Channels & grade"), open_=adv_open,
                                    on_toggle=self._on_advanced_toggle)
        self.sec_chan.pack(fill="x", pady=2)
        chf = self.sec_chan.body
        self.inv_var = tk.BooleanVar(value=self.st.invert_spec)
        ttk.Checkbutton(chf, text=t("Invert specular"), variable=self.inv_var,
                        command=self._on_setting).pack(anchor="w")
        self.remap_var = tk.BooleanVar(value=self.st.metal_remap)
        for label, attr, opts in ((t("Metallic src"), "metal_channel", ("R", "G", "B", "Luma")),
                                  (t("Specular src"), "spec_channel", CHAN_CHOICES),
                                  (t("Write to"), "out_channel", ("R", "G", "B"))):
            row = ttk.Frame(chf)
            row.pack(fill="x", pady=1)
            ttk.Label(row, text=label, width=13, anchor="w").pack(side="left")
            var = tk.StringVar(value=getattr(self.st, attr))
            setattr(self, f"var_{attr}", var)
            cb = ttk.Combobox(row, textvariable=var, values=opts, width=7, state="readonly")
            cb.pack(side="left")
            cb.bind("<<ComboboxSelected>>", lambda e: self._on_setting())
        self.n_mult = Numeric(chf, t("Multiply"), self.st.multiply, 0, 8, 0.05, self._on_setting)
        self.n_off = Numeric(chf, t("Offset"), self.st.offset, -1, 1, 0.01, self._on_setting)
        self.n_gam = Numeric(chf, t("Gamma"), self.st.gamma, 0.1, 4, 0.1, self._on_setting)
        for w in (self.n_mult, self.n_off, self.n_gam):
            w.pack(fill="x", pady=1)

        # ---- output ---- #
        self.sec_out = Collapsible(inner, t("Output & backups"), open_=adv_open,
                                   on_toggle=self._on_advanced_toggle)
        self.sec_out.pack(fill="x", pady=2)
        of = self.sec_out.body
        row = ttk.Frame(of)
        row.pack(fill="x")
        ttk.Label(row, text=t("Bit depth"), width=13, anchor="w").pack(side="left")
        self.bd_var = tk.StringVar(value=str(self.st.bit_depth))
        bd = ttk.Combobox(row, textvariable=self.bd_var, values=("8", "16"), width=6, state="readonly")
        bd.pack(side="left")
        bd.bind("<<ComboboxSelected>>", lambda e: self._on_setting())
        if not SUPPORTS_16BIT:
            bd.configure(state="disabled")
            ttk.Label(of, text=t("(16-bit unavailable in this build)"),
                      style="Warn.TLabel").pack(anchor="w")
        self.bak_var = tk.BooleanVar(value=self.st.backup)
        ttk.Checkbutton(of, text=t("Backup original before overwrite"),
                        variable=self.bak_var, command=self._on_setting).pack(anchor="w")
        self.n_keep = Numeric(of, t("Keep backups"), self.st.keep_backups, 0, 99, 1, self._on_setting)
        self.n_keep.pack(fill="x")

        # ---- metal albedo validation ---- #
        # Lives with output rather than with the band settings because it does
        # not change a single output pixel - it only decides whether the write
        # is allowed to happen at all.
        ttk.Separator(of, orient="horizontal").pack(fill="x", pady=(8, 6))
        self.alb_var = tk.BooleanVar(value=self.st.check_albedo)
        ttk.Checkbutton(of, text=t("Check metal albedo against the chart"),
                        variable=self.alb_var,
                        command=self._on_albedo_toggle).pack(anchor="w")
        ttk.Label(of,
                  text=t("needs a basecolor map; the metal mask comes from the "
                         "metallic map, or from MRO.R if there is none"),
                  style="Muted.TLabel", wraplength=self.col_w - 60,
                  justify="left").pack(anchor="w", padx=(20, 0))
        self.alb_block_var = tk.BooleanVar(value=self.st.albedo_block)
        self.alb_block_cb = ttk.Checkbutton(
            of, text=t("Refuse to pack when it fails"),
            variable=self.alb_block_var, command=self._on_setting)
        self.alb_block_cb.pack(anchor="w", padx=(20, 0))
        self.alb_srgb_var = tk.BooleanVar(value=self.st.albedo_srgb)
        self.alb_srgb_cb = ttk.Checkbutton(
            of, text=t("BaseColor is sRGB (recommended)"),
            variable=self.alb_srgb_var, command=self._on_setting)
        self.alb_srgb_cb.pack(anchor="w", padx=(20, 0))
        self.alb_floor_note = ttk.Label(
            of, style="Muted.TLabel", wraplength=self.col_w - 60, justify="left",
            text=t("Floor: {ref} at {floor:.4f} linear (PS {ps}) - the darkest "
                   "metal on the chart.",
                   ref=DARKEST_METAL[0], floor=MIN_METAL_ALBEDO,
                   ps=linear_to_ps(MIN_METAL_ALBEDO)))
        self.alb_floor_note.pack(anchor="w", padx=(20, 0), pady=(2, 0))
        self._apply_albedo_state()

        ttk.Button(inner, text=t("Reset to defaults"),
                   command=self._reset_defaults).pack(fill="x", pady=(10, 14))

    # ---------------- right column: preview + diagnostics ---------------- #
    def _build_preview(self, parent):
        T = THEME
        pv = ttk.Frame(parent)
        pv.pack(fill="both", expand=True)

        head = ttk.Frame(pv)
        head.pack(fill="x", pady=(0, 6))
        self.pv_title = ttk.Label(head, text=t("Preview"), style="Step.TLabel")
        self.pv_title.pack(side="left")
        self.pv_sub = ttk.Label(head, text=t("nothing loaded"), style="Muted.TLabel")
        self.pv_sub.pack(side="left", padx=(10, 0))

        grid = ttk.Frame(pv)
        grid.pack(fill="both", expand=True)
        self.pv_labels = {}
        self.pv_titles = {"before": t("MRO.R  (before)"),
                          "after": t("Packed channel  (after)"),
                          "packed": t("Result  (RGB)"),
                          "zones": t("Branch map  (red=metal / cyan=spec)")}
        for i, key in enumerate(("before", "after", "packed", "zones")):
            cell = ttk.Frame(grid, style="Card.TFrame", padding=6)
            cell.grid(row=i // 2, column=i % 2, padx=4, pady=4, sticky="nsew")
            grid.rowconfigure(i // 2, weight=1)
            grid.columnconfigure(i % 2, weight=1)
            cap = ttk.Label(cell, text=self.pv_titles[key], style="CardMuted.TLabel")
            cap.pack(anchor="w", pady=(0, 4))
            lab = tk.Label(cell, bg=T["sunken"], bd=0)
            lab.pack(fill="both", expand=True)
            self.pv_labels[key] = (lab, cap)

        self.stats_var = tk.StringVar(value=t("Drop a texture folder to begin."))
        # Diagnostics is packed from the BOTTOM and given a fixed height, and
        # the action bar is packed before it. Packing them top-down let the
        # diagnostics block (which grows to ~14 lines once a preview runs) push
        # the primary "Pack and overwrite" button clean off the window.
        stf = ttk.Frame(parent, style="Card.TFrame", padding=(10, 8))
        stf.pack(fill="x", side="bottom", pady=(10, 0))
        ttk.Label(stf, text=t("Diagnostics"), style="CardMuted.TLabel").pack(anchor="w")
        dwrap = ttk.Frame(stf, style="Card.TFrame")
        dwrap.pack(fill="x", expand=False, pady=(3, 0))
        # Monospace is deliberate (the block is column-aligned), which means it
        # does NOT inherit from the named Tk fonts - _set_scale drives it.
        self.stats_lbl = tk.Text(dwrap, height=7, wrap="none", relief="flat",
                                 bg=T["surface"], fg=T["text"], bd=0,
                                 highlightthickness=0,
                                 font=("Consolas", self.fs["mono"]))
        dsb = ttk.Scrollbar(dwrap, orient="vertical", command=self.stats_lbl.yview)
        self.stats_lbl.configure(yscrollcommand=dsb.set, state="disabled")
        dsb.pack(side="right", fill="y")
        self.stats_lbl.pack(side="left", fill="both", expand=True)

        def _mirror(*_a):
            self.stats_lbl.configure(state="normal")
            self.stats_lbl.delete("1.0", "end")
            self.stats_lbl.insert("1.0", self.stats_var.get())
            self.stats_lbl.configure(state="disabled")
        self.stats_var.trace_add("write", _mirror)
        _mirror()

    def _build_actions(self, parent):
        T = THEME
        # Bottom-anchored and built BEFORE the preview grid claims the space, so
        # the primary button is always on screen no matter how tall the preview
        # or the diagnostics block get.
        bar = ttk.Frame(parent, padding=(0, 10, 0, 0))
        bar.pack(fill="x", side="bottom")

        self.btn_write = ttk.Button(bar, text=t("Pack and overwrite"),
                                    style="Accent.TButton",
                                    command=self._pack_clicked, state="disabled")
        self.btn_write.pack(side="left")

        self.dry_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(bar, text=t("Dry run"), variable=self.dry_var).pack(
            side="left", padx=(10, 0))

        # "Save As" and "Restore" only mean anything for a file that already
        # exists, which is the Pack page's job; the Build page creates files.
        # They get their own frame so hiding it is one pack/forget instead of
        # two, and `before=` puts it back in the same slot on the way back -
        # re-packing a forgotten widget would otherwise append it past "Open
        # folder" and the bar would reorder itself on every page switch.
        self.pack_only = ttk.Frame(bar)
        self.pack_only.pack(side="left")
        self.btn_save_as = ttk.Button(self.pack_only, text=t("Save As..."),
                                      command=self._save_as)
        self.btn_save_as.pack(side="left", padx=(14, 0))
        self.btn_restore = ttk.Button(self.pack_only, text=t("Restore backup"),
                                      command=self._restore)
        self.btn_restore.pack(side="left", padx=6)
        self.btn_open = ttk.Button(bar, text=t("Open folder"),
                                   command=self._open_folder)
        self.btn_open.pack(side="left")

        self.busy_var = tk.StringVar(value="")
        ttk.Label(bar, textvariable=self.busy_var, style="Warn.TLabel").pack(side="right")
        # Lives inside the action bar's own row area so showing it during a run
        # cannot reflow the preview grid above.
        self.prog = ttk.Progressbar(parent, mode="determinate",
                                    style="Horizontal.TProgressbar")
        self._prog_parent = parent

    def _build_log(self):
        T = THEME
        self.log_sec = Collapsible(self.root, t("Log"), open_=bool(self.ui_prefs.get("show_log")),
                                   on_toggle=self._on_log_toggle)
        self.log_sec.pack(fill="x", padx=12, pady=(8, 10))
        f = self.log_sec.body
        self.log = tk.Text(f, height=6, wrap="word", state="disabled",
                           font=("Consolas", self.fs["mono"]), bg=T["surface"],
                           fg=T["text"], relief="flat",
                           highlightthickness=1, highlightbackground=T["border"])
        sb = ttk.Scrollbar(f, command=self.log.yview)
        self.log.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.log.pack(fill="x", expand=True)

    def _on_log_toggle(self, is_open):
        self.ui_prefs["show_log"] = bool(is_open)
        save_ui_prefs(self.ui_prefs)


    def _apply_albedo_state(self):
        """Grey out the sub-options when the check itself is off."""
        state = "normal" if self.alb_var.get() else "disabled"
        for w in (getattr(self, "alb_block_cb", None),
                  getattr(self, "alb_srgb_cb", None)):
            if w is not None:
                try:
                    w.configure(state=state)
                except Exception:
                    pass

    def _on_albedo_toggle(self):
        self._apply_albedo_state()
        self._on_setting()

    # ---------------- text size ---------------- #
    def _scale_from_label(self, label):
        for k in UI_SCALE_ORDER:
            if UI_SCALES[k]["label"] == label:
                return k
        return DEFAULT_UI_SCALE

    def _on_scale_change(self, _=None):
        self._set_scale(self._scale_from_label(self.scale_var.get()))

    def _bump_scale(self, delta):
        cur = self.ui_prefs["scale"]
        i = UI_SCALE_ORDER.index(cur) if cur in UI_SCALE_ORDER else 1
        self._set_scale(UI_SCALE_ORDER[max(0, min(len(UI_SCALE_ORDER) - 1, i + delta))])

    def _set_scale(self, name):
        """Change text size live, and persist it.

        Named-font reconfiguration restyles every ttk widget already on screen,
        but canvas text and the few explicit `font=` labels do not follow, so a
        restart is offered for a fully consistent result rather than pretending
        it was complete.
        """
        if name == self.ui_prefs["scale"]:
            return
        self.ui_prefs["scale"] = name
        save_ui_prefs(self.ui_prefs)
        self.fs = apply_ui_scale(self.root, name)
        try:
            self.scale_var.set(UI_SCALES[name]["label"])
        except Exception:
            pass
        # Rebuild the band bar so its canvas text picks up the new size.
        try:
            self.bandbar.fs = self.fs
            self.bandbar.configure(height=max(44, int(self.fs["small"] * 7.0)))
            self.bandbar._h = max(44, int(self.fs["small"] * 7.0))
            self.bandbar.redraw()
        except Exception:
            pass
        # Styles that carry an explicit font= must be re-declared: unlike plain
        # ttk widgets they do not follow the named Tk fonts either. Missing
        # these left the step headings and the title at the old size.
        try:
            stl = ttk.Style(self.root)
            stl.configure("Step.TLabel",
                          font=("Segoe UI", self.fs["heading"], "bold"))
            stl.configure("Title.TLabel",
                          font=("Segoe UI", self.fs["title"], "bold"))
            stl.configure("Treeview", rowheight=int(self.fs["base"] * 2.3) + 6)
        except Exception:
            pass
        # Widgets with an explicit `font=` do not follow the named Tk fonts, so
        # every one of them has to be retargeted by hand. Keep this list in sync
        # with any new `font=` in _build_*.
        for attr, fam, key in (("stats_lbl", "Consolas", "mono"),
                               ("log", "Consolas", "mono"),
                               ("folder_note", "Consolas", "small"),
                               ("folder_note_b", "Consolas", "small")):
            w = getattr(self, attr, None)
            if w is None:
                continue
            try:
                w.configure(font=(fam, self.fs[key]))
            except Exception:
                pass
        for badge in getattr(self, "_badges", []):
            try:
                badge.configure(font=("Segoe UI", self.fs["small"], "bold"))
            except Exception:
                pass
        try:
            self.folder_zone.icon.configure(
                font=("Segoe UI Emoji", self.fs["base"] + 7))
        except Exception:
            pass
        self._log(t("Text size: {label} (saved; reopen the app for a fully "
                    "consistent layout)", label=t(UI_SCALES[name]["label"])))

    # ---------------- language ---------------- #
    def _lang_from_label(self, label):
        for code, lab in LANG_LABELS.items():
            if lab == label:
                return code
        return "auto"

    def _on_lang_change(self, _=None):
        self._set_lang(self._lang_from_label(self.lang_var.get()))

    def _set_lang(self, pref):
        """Switch language live by rebuilding the window.

        Unlike text size there is no live lever for this: every label was
        handed its text as a plain string when it was constructed, so the only
        honest way to retranslate is to tear the widgets down and build them
        again. The user's actual work - the scanned assets, the selection, the
        settings - is carried across so a language change never costs a scan.
        """
        # Compare the effective language too, not just the stored preference.
        # "auto" and "zh" can both resolve to Chinese, and a pref that already
        # reads "zh" while the active language is still English would otherwise
        # make this a silent no-op - the combobox would move and nothing else.
        if pref == self.ui_prefs.get("lang") and resolve_lang(pref) == get_lang():
            return
        self.ui_prefs["lang"] = pref
        save_ui_prefs(self.ui_prefs)
        set_lang(pref)

        keep_settings = self._collect()
        keep_assets = self.assets
        keep_current = self.current
        keep_root = self.scan_root
        keep_recurse = bool(self.recurse_var.get()) if hasattr(self, "recurse_var") else True
        keep_log = self.log.get("1.0", "end").rstrip("\n") if hasattr(self, "log") else ""

        for child in list(self.root.winfo_children()):
            try:
                child.destroy()
            except Exception:
                pass
        self._rows = {}
        self._badges = []
        self.assets = keep_assets
        self.current = keep_current
        self.scan_root = keep_root

        # The widgets are rebuilt from self.st, so the in-flight settings have
        # to be written back there first - otherwise switching language would
        # quietly revert every slider to whatever was last saved to disk.
        self.st = keep_settings
        self._build_ui()
        try:
            self.recurse_var.set(keep_recurse)
        except Exception:
            pass
        self._sync_from_settings()

        # Restore the transcript rather than starting a blank log - the lines
        # already written stay in their original language, which is correct:
        # they are a record of what happened, not part of the UI chrome.
        if keep_log:
            try:
                self.log.configure(state="normal")
                self.log.insert("end", keep_log + "\n")
                self.log.see("end")
                self.log.configure(state="disabled")
            except Exception:
                pass
        if keep_root:
            try:
                self.folder_zone.set_folder(keep_root)
            except Exception:
                pass
        self._fill_tree()
        if keep_current is not None:
            self._select_asset(keep_current)
        self._log(t("Language: {name}", name=LANG_LABELS.get(pref, pref)))

    # ---------------- logging ---------------- #
    def _log(self, msg, level="info"):
        ts = datetime.now().strftime("%H:%M:%S")
        self.log.configure(state="normal")
        self.log.insert("end", f"[{ts}] {msg}\n")
        if level == "warn":
            self.log.insert("end", "")
        self.log.see("end")
        self.log.configure(state="disabled")
        self.root.update_idletasks()

    def _report_albedo(self, res, where=""):
        """Always say what the metal-albedo check concluded.

        Pass and "not checked" used to print nothing at all, which is why a
        check that never ran looked exactly like one that succeeded. Every
        outcome gets a line now, so the artist can tell the difference between
        "your metal is fine" and "this was never tested".
        """
        if not res:
            return
        verdict = albedo_verdict(res)
        prefix = f"{where}: " if where else ""
        # One formatter for every outcome, shared with the CLI, so the same
        # token means the same thing in both logs. The leading ALBEDO is what
        # build scripts grep for and it is never translated.
        warn = verdict in ("NOT CHECKED", "FAIL")
        for line in albedo_report(res).splitlines():
            self._log(prefix + "ALBEDO " + line, "warn" if warn else "info")

    # ---------------- settings plumbing ---------------- #
    def _collect(self) -> PackSettings:
        return PackSettings(
            mode=self.mode_var.get(),
            link_split=self.link_var.get(),
            split=self.s_split.get(),
            guard=self.s_guard.get(),
            metal_lo=self.s_metal_lo.get(),
            metal_hi=self.s_metal_hi.get(),
            spec_lo=self.s_spec_lo.get(),
            spec_hi=self.s_spec_hi.get(),
            metal_threshold=self.n_thresh.get(),
            metal_remap=self.remap_var.get(),
            metal_auto_range=self.mauto_var.get(),
            metal_in_lo=self.s_min.get(),
            metal_in_hi=self.s_max.get(),
            spec_auto_range=self.sauto_var.get(),
            spec_in_lo=self.s_smin.get(),
            spec_in_hi=self.s_smax.get(),
            auto_percentile=self.n_pct.get(),
            metal_channel=self.var_metal_channel.get(),
            spec_channel=self.var_spec_channel.get(),
            out_channel=self.var_out_channel.get(),
            invert_spec=self.inv_var.get(),
            multiply=self.n_mult.get(),
            offset=self.n_off.get(),
            gamma=self.n_gam.get(),
            clamp=True,
            bit_depth=int(self.bd_var.get()),
            backup=self.bak_var.get(),
            keep_backups=int(self.n_keep.get()),
            check_albedo=self.alb_var.get(),
            albedo_block=self.alb_block_var.get(),
            albedo_srgb=self.alb_srgb_var.get(),
        )

    def _sync_from_settings(self):
        s = self.st
        self.mode_var.set(s.mode)
        self.link_var.set(s.link_split)
        self.s_split.set(s.split)
        self.s_guard.set(s.guard)
        self.s_metal_lo.set(s.metal_lo); self.s_metal_hi.set(s.metal_hi)
        self.s_spec_lo.set(s.spec_lo); self.s_spec_hi.set(s.spec_hi)
        self.n_thresh.set(s.metal_threshold)
        self.remap_var.set(s.metal_remap); self.inv_var.set(s.invert_spec)
        self.mauto_var.set(s.metal_auto_range)
        self.s_min.set(s.metal_in_lo); self.s_max.set(s.metal_in_hi)
        self.sauto_var.set(s.spec_auto_range)
        self.s_smin.set(s.spec_in_lo); self.s_smax.set(s.spec_in_hi)
        self.n_pct.set(s.auto_percentile)
        self.var_metal_channel.set(s.metal_channel)
        self.var_spec_channel.set(s.spec_channel)
        self.var_out_channel.set(s.out_channel)
        self.n_mult.set(s.multiply); self.n_off.set(s.offset); self.n_gam.set(s.gamma)
        self.bd_var.set(str(s.bit_depth))
        self.bak_var.set(s.backup); self.n_keep.set(s.keep_backups)
        self.alb_var.set(s.check_albedo)
        self.alb_block_var.set(s.albedo_block)
        self.alb_srgb_var.set(s.albedo_srgb)
        self._apply_albedo_state()
        self._apply_link_state()
        self._apply_range_state()
        # Keep the Convention radio honest about what the edges actually say.
        try:
            self.conv_var.set(self._detect_convention(s))
        except Exception:
            pass

    def _apply_range_state(self):
        """Auto-fit measures the range from the image, so the manual sliders go dead."""
        for w in (self.s_min, self.s_max):
            w.enable(not self.mauto_var.get())
        for w in (self.s_smin, self.s_smax):
            w.enable(not self.sauto_var.get())

    def _on_range_toggle(self):
        # push the measured range into the manual sliders so turning auto off
        # keeps the current look instead of snapping back to 0..1
        if self.stats:
            if not self.mauto_var.get() and "metal_in" in self.stats:
                lo, hi = self.stats["metal_in"]
                self.s_min.set(lo); self.s_max.set(hi)
            if not self.sauto_var.get() and "spec_in" in self.stats:
                lo, hi = self.stats["spec_in"]
                self.s_smin.set(lo); self.s_smax.set(hi)
        self._apply_range_state()
        self._on_setting()

    def _apply_link_state(self):
        """Linked mode drives the bands from the split slider; unlinked frees the edges."""
        linked = self.link_var.get()
        self.s_split.enable(linked)
        self.s_guard.enable(linked)
        for w in (self.s_metal_lo, self.s_metal_hi, self.s_spec_lo, self.s_spec_hi):
            w.enable(not linked)
        self.mf_manual.configure(text="Manual band edges" + ("  (linked - disabled)" if linked else ""))

    def _on_link_toggle(self):
        # carry the current resolved bands into the manual sliders so nothing jumps
        r = self._collect().resolved()
        if not self.link_var.get():
            self.s_metal_lo.set(r.metal_lo); self.s_metal_hi.set(r.metal_hi)
            self.s_spec_lo.set(r.spec_lo); self.s_spec_hi.set(r.spec_hi)
        self._apply_link_state()
        self._on_setting()

    def _set_split(self, v):
        self.link_var.set(True)
        self._apply_link_state()
        self.s_split.set(v)
        self.conv_note.configure(text="")
        self._on_setting()

    def _set_convention(self, name):
        """Apply a named studio convention as explicit band edges.

        Conventions are stated in Photoshop levels and are absolute, so this
        leaves linked-split mode and drives the four manual edge sliders. Source
        range remapping is forced on: the studio spec band is only 26 levels
        wide, and without the remap the tool throws away half of them.
        """
        st = apply_convention(self._collect(), name)
        r = st.resolved()
        try:
            self.conv_var.set(name)
        except Exception:
            pass
        self.link_var.set(False)
        self._apply_link_state()
        self.s_metal_lo.set(r.metal_lo); self.s_metal_hi.set(r.metal_hi)
        self.s_spec_lo.set(r.spec_lo); self.s_spec_hi.set(r.spec_hi)
        self.mauto_var.set(True)
        self.sauto_var.set(True)
        self._on_range_toggle()

        pm_lo, pm_hi, ps_lo, ps_hi = st.bands_ps()
        ml, sl = st.band_levels(8)
        self.conv_note.configure(
            text=(t(CONVENTIONS[name]["label"]) + "\n" +
                  t("metal PS {pm_lo}-{pm_hi} = {ml} levels, "
                    "spec PS {ps_lo}-{ps_hi} = {sl} levels, "
                    "threshold PS {thr}. ",
                    pm_lo=pm_lo, pm_hi=pm_hi, ml=ml,
                    ps_lo=ps_lo, ps_hi=ps_hi, sl=sl,
                    thr=unit_to_ps(st.decode_threshold())) +
                  t(CONVENTIONS[name]["note"]) + " " +
                  t("Auto-fit was switched on for you.")))
        self._log(t("convention applied: {label}  (metal {ml} lv, spec {sl} lv, "
                    "threshold PS {thr})",
                    label=t(CONVENTIONS[name]["label"]), ml=ml, sl=sl,
                    thr=unit_to_ps(st.decode_threshold())))
        self._on_setting()

    def _on_custom_convention(self):
        """'Custom' is not a value to apply - it reveals the controls that define it."""
        for sec in (self.sec_bands, self.sec_range):
            sec.set_open(True)
        self.ui_prefs["show_advanced"] = True
        save_ui_prefs(self.ui_prefs)
        self.conv_note.configure(
            text=t("Custom bands: the decode snippet is now the only source of "
                   "truth for the shader. Re-copy it after every change - a band "
                   "edge moved here and not mirrored in the shader silently shifts "
                   "every decoded value."))
        self._log(t("Convention: custom (advanced sections opened)"))

    def _on_advanced_toggle(self, is_open):
        """Remember whether the advanced sections were left open.

        Stored in the UI prefs, never in PackSettings: this is a cosmetic choice
        and must not leak into a shared team preset or into the decode record
        stamped next to a written texture.
        """
        if is_open:
            self.ui_prefs["show_advanced"] = True
        else:
            secs = [getattr(self, n, None)
                    for n in ("sec_bands", "sec_range", "sec_chan", "sec_out")]
            self.ui_prefs["show_advanced"] = any(s.is_open() for s in secs if s is not None)
        save_ui_prefs(self.ui_prefs)

    def _detect_convention(self, st) -> str:
        """Which named convention, if any, these settings already are.

        Used after loading a preset or the last-used settings so the radio group
        does not claim 'studio' while the actual edges say something else.
        """
        r = st.resolved()
        # Compare RESOLVED edges, not raw fields: "even" is defined by the linked
        # split rather than by absolute edges, so a field-by-field comparison
        # against a band table cannot recognise it.
        for name in CONVENTIONS:
            try:
                c = apply_convention(st, name).resolved()
            except Exception:
                continue
            if all(abs(getattr(r, k) - getattr(c, k)) < 1e-4
                   for k in ("metal_lo", "metal_hi", "spec_lo", "spec_hi")):
                return name
        return "custom"

    def _on_setting(self):
        self.st = self._collect()
        try:
            self.bandbar.update_settings(self.st, self.st.band_levels(int(self.bd_var.get())))
        except Exception:
            pass
        self._schedule_preview()

    def _reset_defaults(self):
        self.st = PackSettings()
        self._sync_from_settings()
        self._on_setting()

    def _save_preset(self):
        p = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("JSON", "*.json")],
                                         initialfile="mro_packer_preset.json")
        if not p:
            return
        with open(p, "w", encoding="utf-8") as f:
            json.dump(asdict(self._collect()), f, indent=2)
        self._log(f"Preset saved: {p}")

    def _load_preset(self):
        p = filedialog.askopenfilename(filetypes=[("JSON", "*.json"), ("All", "*.*")])
        if not p:
            return
        try:
            with open(p, "r", encoding="utf-8") as f:
                d = json.load(f)
            self.st = PackSettings(**{k: v for k, v in d.items() if k in PackSettings.__dataclass_fields__})
            self._sync_from_settings()
            self._on_setting()
            self._log(f"Preset loaded: {p}")
        except Exception as e:
            messagebox.showerror(t("Preset"), str(e))

    def _analyze_split(self):
        """Sweep the split ratio on the real maps and report measured decode error."""
        if self.mro_arr is None or self.spec_arr is None:
            messagebox.showinfo(t("Analyze"), t("Load an MRO and a Spec map first."))
            return
        st = self._collect()
        metal_src = self.metal_arr if self.metal_arr is not None else self.mro_arr
        m = extract_channel(metal_src, st.metal_channel)
        s = extract_channel(self.spec_arr, st.spec_channel)
        if m.shape != s.shape:
            messagebox.showerror(t("Analyze"), t("Size mismatch."))
            return

        win = tk.Toplevel(self.root)
        win.title(t("Split analysis"))
        win.geometry("760x560")
        ttk.Label(win, text=t("Measured round-trip decode error at each split point"),
                  font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=10, pady=(10, 2))
        info = ttk.Label(win, text=t("working..."), foreground="#666666", justify="left")
        info.pack(anchor="w", padx=10)

        cols = ("split", "mlv", "slv", "used", "merr", "serr", "bad", "verdict")
        tv = ttk.Treeview(win, columns=cols, show="headings", height=17)
        # NB: the heading variable is `head`, not `t` - `t` is the translation
        # function and shadowing it here would silently break this method.
        for c, w, head in (("split", 60, t("Split")), ("mlv", 65, t("Metal lv")), ("slv", 65, t("Spec lv")),
                        ("used", 95, t("Used m/s")),
                        ("merr", 125, t("Metal err (rms/max)")), ("serr", 125, t("Spec err (rms/max)")),
                        ("bad", 80, t("Wrong band")), ("verdict", 160, t("Verdict"))):
            tv.heading(c, text=head)
            tv.column(c, width=w, anchor="w")
        tv.pack(fill="both", expand=True, padx=10, pady=6)

        btns = ttk.Frame(win)
        btns.pack(fill="x", padx=10, pady=(0, 10))
        applied = ttk.Label(btns, text=t("Double-click a row to use that split."),
                            foreground="#666666")
        applied.pack(side="left")

        def on_pick(_=None):
            sel = tv.selection()
            if not sel:
                return
            v = float(tv.item(sel[0], "values")[0])
            self._set_split(v)
            applied.configure(text=t("Applied split {v}", v=f"{v:.3f}"),
                              foreground="#1a1a1a")
        tv.bind("<Double-1>", on_pick)
        ttk.Button(btns, text=t("Use selected"), command=on_pick).pack(side="right")

        prec = source_precision(m, s)

        def work():
            rows = sweep_split(m, s, st, 0.20, 0.90, 0.05, st.bit_depth)
            self._queue.put(("analyze", (win, tv, info, rows, prec)))

        threading.Thread(target=work, daemon=True).start()

    def _analyze_done(self, win, tv, info, rows, prec):
        if not win.winfo_exists():
            return

        clean = [r for r in rows if verdict_of(r)[1] == "ok"]
        best = min(rows, key=lambda r: r["score"])
        balanced = min(rows, key=lambda r: max(r["metal_max"], r["spec_max"]))
        for r in rows:
            v, tag = verdict_of(r)
            if abs(r["split"] - best["split"]) < 1e-6:
                v += "  <- lowest err"
            tv.insert("", "end", values=(
                f"{r['split']:.2f}", r["metal_levels"], r["spec_levels"],
                f"{r['used_metal']} / {r['used_spec']}",
                f"{r['metal_rmse']:.3f} / {r['metal_max']:.1f}",
                f"{r['spec_rmse']:.3f} / {r['spec_max']:.1f}",
                r["misclassified"], v), tags=(tag,))
        tv.tag_configure("ok", foreground="#116611")
        tv.tag_configure("warn", foreground="#a06000")
        tv.tag_configure("bad", foreground="#aa0000")

        if clean:
            lo, hi = clean[0]["split"], clean[-1]["split"]
            fifty = next((r for r in rows if abs(r["split"] - 0.50) < 1e-6), None)
            extra = ""
            if fifty is not None and verdict_of(fifty)[1] == "ok":
                extra = ("\n50/50 is inside the safe range - use it unless you have a reason "
                         "not to; it is the easiest convention to remember and document.")
            # Where the metal band is far bigger than the data it holds, the spare
            # levels can go to specular for free. Raising the split does that.
            need_m = max(r["used_metal"] for r in rows)
            peak_s = max(r["used_spec"] for r in rows)
            sat = next((r for r in clean if r["used_spec"] >= peak_s), None)
            tip = ""
            if sat is not None and need_m and sat["metal_levels"] > need_m:
                tip = (f"\nMetallic only occupies {need_m} distinct levels in its own zone, "
                       f"so its band has room to spare. Specular stops gaining levels at "
                       f"split {sat['split']:.2f}, where metal still has "
                       f"{sat['metal_levels']} levels - a reasonable spec-favoured choice.")
            msg = (f"Source maps: metallic uses {prec['metal_unique']} distinct values "
                   f"({prec['metal_binary_pct']:.1f}% of pixels are pure 0 or 1), "
                   f"specular uses {prec['spec_unique']}.\n"
                   f"Errors are in levels of the ORIGINAL map. Splits {lo:.2f} to {hi:.2f} "
                   f"decode with no misclassified pixels; lowest worst-case is at "
                   f"{balanced['split']:.2f}. Differences inside that range are "
                   f"quantization dither, not real quality." + extra + tip)
        else:
            msg = (f"No split in the swept range is clean. "
                   f"Lowest measured error is at {best['split']:.2f}. "
                   f"Consider a wider guard gap or 16-bit output.")
        info.configure(text=msg, foreground="#1a1a1a")

    def _current_ranges(self, st):
        """Measure the source ranges of the loaded maps for snippet export.

        Recomputed live rather than reused from the last preview: the split or
        the auto-fit toggles may have moved since that ran, and a stale constant
        here silently corrupts every decoded pixel in the shader.
        Returns (ranges_or_None, warning_text).
        """
        if self.mro_arr is None or self.spec_arr is None:
            return None, ("No maps loaded, so the source range could not be measured. "
                          "The code below assumes each signal fills 0..1. If you pack "
                          "with auto-fit on, re-export this snippet afterwards.")
        try:
            metal_src = self.metal_arr if self.metal_arr is not None else self.mro_arr
            m = extract_channel(metal_src, st.metal_channel)
            s = extract_channel(self.spec_arr, st.spec_channel)
            if m.shape != s.shape:
                return None, "MRO and Spec differ in size, so ranges were not measured."
            (m_lo, m_hi), (s_lo, s_hi), _ = resolve_ranges(m, s, st)
            return ((m_lo, m_hi), (s_lo, s_hi)), ""
        except Exception as e:
            return None, f"Could not measure the source range ({e})."

    def _show_snippet(self):
        st = self._collect()
        ranges, warn = self._current_ranges(st)
        # Freeze the text now so the Copy buttons hand over exactly what is shown.
        hlsl, py = shader_snippet(st, ranges), python_snippet(st, ranges)

        win = tk.Toplevel(self.root)
        win.title(t("Decode convention"))
        win.geometry("680x580")

        if ranges:
            (m_lo, m_hi), (s_lo, s_hi) = ranges
            hdr = t("Measured from the loaded maps:  metal {m_lo}..{m_hi}   "
                    "spec {s_lo}..{s_hi}\nThese constants are part of the "
                    "convention. Re-export if the input maps change.",
                    m_lo=f"{m_lo:.4f}", m_hi=f"{m_hi:.4f}",
                    s_lo=f"{s_lo:.4f}", s_hi=f"{s_hi:.4f}")
            col = "#0a6b0a"
        else:
            hdr, col = warn, "#8a6000"
        tk.Label(win, text=hdr, anchor="w", justify="left", wraplength=650,
                 foreground=col).pack(fill="x", padx=8, pady=(8, 4))

        body = ttk.Frame(win)
        body.pack(fill="both", expand=True, padx=8, pady=(0, 6))
        txt = tk.Text(body, wrap="none", font=("Consolas", 10))
        sb = ttk.Scrollbar(body, orient="vertical", command=txt.yview)
        txt.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        txt.pack(side="left", fill="both", expand=True)
        txt.insert("end", "HLSL / GLSL\n" + "=" * 60 + "\n\n" + hlsl)
        txt.insert("end", "\nPython\n" + "=" * 60 + "\n\n" + py)
        txt.configure(state="disabled")

        row = ttk.Frame(win)
        row.pack(fill="x", padx=8, pady=(0, 8))
        ttk.Button(row, text=t("Copy HLSL"), command=lambda: self._copy(hlsl)).pack(side="left")
        ttk.Button(row, text=t("Copy Python"), command=lambda: self._copy(py)).pack(side="left", padx=6)
        ttk.Button(row, text=t("Close"), command=win.destroy).pack(side="right")

    def _copy(self, text):
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self._log(t("Snippet copied to clipboard"))

    # ---------------- file intake ---------------- #
    def _on_mro(self, files):
        self._load_into(files[0], "mro")

    def _on_spec(self, files):
        self._load_into(files[0], "spec")

    def _on_metal(self, files):
        self._load_into(files[0], "metal")

    def _on_folder(self, folder):
        """Scan a dropped folder into assets and select the first usable one."""
        self.scan_root = folder
        self.folder_zone.set_folder(folder)
        self._rescan()

    def _rescan(self):
        """Re-run the scan over the current root. Safe to call repeatedly."""
        folder = getattr(self, "scan_root", None)
        if not folder or not os.path.isdir(folder):
            return
        recursive = bool(self.recurse_var.get())
        self.busy_var.set(t("scanning..."))
        self.root.update_idletasks()
        try:
            assets = scan_assets(folder, recursive)
        except Exception as e:
            self.busy_var.set("")
            messagebox.showerror(t("Folder scan failed"), f"{folder}\n{e}")
            return
        self.busy_var.set("")
        self.assets = assets
        self._fill_tree()

        n_ready = sum(1 for a in assets if a.ready)
        n_der = sum(1 for a in assets if a.ready and a.derived)
        n_bad = len(assets) - n_ready
        folders = len({a.folder for a in assets})
        self.scan_lbl.configure(
            text=t("{n} asset(s) in {f} folder(s)", n=len(assets), f=folders))
        try:
            self.folder_zone.set_count(len(assets), n_ready)
        except Exception:
            pass

        bits = [t("{n} ready", n=n_ready)]
        if n_der:
            bits.append(t("{n} with DERIVED spec", n=n_der))
        if n_bad:
            bits.append(t("{n} not packable", n=n_bad))
        self._log(t("Scanned {folder} ({depth}): {bits}", folder=folder,
                    depth=(t("recursive") if recursive else t("top level only")),
                    bits=", ".join(bits)))
        if not assets:
            # Both pages: whichever one the user is looking at is the one that
            # has to say why it is empty.
            empty = (t("Nothing recognisable here.\n"
                       "Expected names like T_Asset_A_MRO.png next to "
                       "T_Asset_A_Spec.png, or separate Roughness / AO maps.")
                     + ("" if recursive else "\n" + t("Try turning on 'Include subfolders'.")))
            for lab in (getattr(self, "folder_note", None),
                        getattr(self, "folder_note_b", None)):
                if lab is not None:
                    lab.configure(text=empty)
            return

        # Select the first ready asset on the CURRENT page so the preview is
        # populated without a second click. A folder usually holds one kind or
        # the other, so if this page has nothing ready, follow the assets to
        # the page that does rather than leaving the user staring at an empty
        # list wondering why their folder "did not work".
        on_page = [a for a in self._page_assets() if a.ready]
        first = on_page[0] if on_page else next(
            (a for a in assets if a.ready), assets[0])
        self._select_asset(first)

    def _on_recurse_toggle(self):
        self.ui_prefs["recursive"] = bool(self.recurse_var.get())
        save_ui_prefs(self.ui_prefs)
        self._rescan()

    # ---------------- asset list ---------------- #
    def _fill_tree(self, page=None):
        """Fill one page's list, or both when `page` is None (a fresh scan).

        Row ids are prefixed with the page. Two Treeviews both hand out "I001"
        for their first row, so an unprefixed id is ambiguous the moment a
        refresh asks "does this row exist?" - and it would happily update the
        OTHER page's row with this page's values.
        """
        self._rows = {}
        for pg in (("pack", "build") if page is None else (page,)):
            tree = self.tree_build if pg == "build" else self.tree_pack
            tree.delete(*tree.get_children())
            for i, a in enumerate(self._page_assets(pg)):
                rid = tree.insert("", "end", iid=f"{pg[0]}{i}",
                                  values=self._row_values(a),
                                  tags=(self._row_tag(a),))
                self._rows[rid] = a
                a.row = rid

    def _row_values(self, a):
        """Asset name FIRST, then the LEAF folder in parentheses - if it helps.

        Three deliberate decisions here, all of them from looking at the real
        window rather than from an assertion:

        1. Name first. The column truncates on the right, and the asset name is
           the identifying part. With the folder as a prefix every row
           truncated to an identical 'Props\\Counter...' and the list was
           unreadable.
        2. Leaf only, not the relative path. 'Props\\CounterKiosk' still got
           clipped to '(Props\\C' - which is all cost and no information. The
           leaf is the specific half, so it is the half worth keeping.
        3. Dropped entirely when it is redundant. In the one-folder-per-asset
           layout the folder just repeats the asset name, so it would be pure
           noise. The full path is always in the report under the list and in
           the preview subtitle.
        """
        label = a.name
        leaf = self._row_folder_hint(a)
        if leaf:
            label = f"{a.name}   ({leaf})"
        return ("[x]" if a.run else "[ ]", label, self._short_status(a))

    def _row_folder_hint(self, a):
        """Leaf folder name, or '' when it would tell the user nothing new."""
        root = getattr(self, "scan_root", None)
        if not root or a.folder == root:
            return ""
        leaf = os.path.basename(a.folder.rstrip("\\/"))
        if not leaf:
            return ""
        squash = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
        if squash(leaf) and squash(leaf) in squash(a.name):
            return ""
        return leaf

    @staticmethod
    def _short_status(a):
        """Status text short enough to survive the column width.

        `a.status` is always an ENGLISH key set by describe()/the pack worker;
        this is the one place it becomes display text, so the tag matching in
        _row_tag keeps working in every language.
        """
        s = a.status or ""
        if s.startswith("BLOCKED"):
            return t("BLOCKED: metal too dark")
        if s.startswith(("done", "dry ok")):
            # "done - clipped 0.12%" -> keep the number, translate the words.
            # The percentage is spliced in as pre-formatted text so the
            # translation does not have to carry a format spec it could typo.
            head, _, rest = s.partition(" - ")
            label = t("done") if head.startswith("done") else t("dry ok")
            if rest.startswith("clipped "):
                rest = t("clipped {pct}", pct=rest[len("clipped "):])
            return f"{label} - {rest}" if rest else label
        if s.startswith("FAILED"):
            return t("FAILED: {err}", err=s.split(":", 1)[1].strip() if ":" in s else "")
        if s in ("working...", "waiting"):
            return t(s)
        if s == "spec derived from basecolor":
            return t("derived spec")
        if s == "no spec, no basecolor":
            return t("no spec")
        if s == "assemble MRO" or s.startswith("assemble MRO"):
            return t("assemble MRO") + (" - " + t("output exists")
                                        if s.endswith("output exists") else "")
        if s == "already assembled":
            return t("already assembled")
        if s in ("ready", "no MRO map"):
            return t(s)
        return s

    def _row_tag(self, a):
        if a.status.startswith("done"):
            return "done"
        if a.status.startswith("FAILED"):
            return "failed"
        if not a.ready:
            return "bad"
        return "derived" if a.derived else "ready"

    def _refresh_row(self, a):
        # Both trees are asked, not just the visible one: a row can be updated
        # from the worker while the user is looking at the other page, and the
        # page-prefixed id makes `exists` answer False for the tree that does
        # not own it.
        rid = getattr(a, "row", None)
        if rid:
            for tv in (getattr(self, "tree_pack", None),
                       getattr(self, "tree_build", None)):
                if tv is not None and tv.exists(rid):
                    tv.item(rid, values=self._row_values(a),
                            tags=(self._row_tag(a),))
        self._update_sel_label()

    def _update_sel_label(self):
        # Per page: "3 checked" next to the Pack list has to mean three of THESE
        # rows, not three of everything the scan found.
        for pg, lab in getattr(self, "_sel_lbls", {}).items():
            n = sum(1 for a in self._page_assets(pg) if a.run)
            try:
                lab.configure(text=t("{n} checked", n=n))
            except Exception:
                pass

    def _tree_click(self, event):
        """Click the Run column to toggle; anywhere else selects."""
        if self.tree.identify_region(event.x, event.y) != "cell":
            return
        if self.tree.identify_column(event.x) != "#1":
            return
        rid = self.tree.identify_row(event.y)
        a = self._rows.get(rid)
        if a is None:
            return
        if not a.ready:
            self._log(t("{name} cannot be packed: {why}",
                        name=a.name, why=self._short_status(a)), "warn")
            return
        a.run = not a.run
        self._refresh_row(a)
        return "break"

    def _on_asset_select(self, _event=None):
        sel = self.tree.selection()
        if not sel:
            return
        a = self._rows.get(sel[0])
        if a is not None and a is not getattr(self, "current", None):
            self._select_asset(a, focus_row=False)

    def _clear_slots(self):
        """Empty every slot and every piece of state that feeds a write.

        All nine, not just the three on the visible page: a map left in a slot
        from the previous asset is the one failure that produces a silently
        wrong texture instead of an error.
        """
        self.mro_arr = self.mro_info = None
        self.spec_arr = self.spec_info = None
        self.metal_arr = None
        self.basecolor_arr = self.basecolor_path = None
        self.metal_path = None
        self.spec_derived = False
        self.spec_derived_note = ""
        self.result = None
        for attr in ("dz_mro", "dz_spec", "dz_metal", "dz_rough", "dz_ao",
                     "dz_bmetal", "dz_bspec", "dz_base", "dz_norm"):
            dz = getattr(self, attr, None)
            if dz is not None:
                dz.set_file(None)

    def _select_asset(self, a, focus_row=True):
        """Load one asset into its page's slots and drive the preview."""
        # The asset decides the page, and the page has to be switched first:
        # everything below writes into self.tree and the visible slots, which
        # _set_page is what re-points. select=False stops _apply_page from
        # picking an asset of its own on the way in.
        page = self._page_of(a)
        if page != getattr(self, "page", None):
            self._set_page(page, select=False)
        self.current = a
        if focus_row and getattr(a, "row", None) and self.tree.exists(a.row):
            self.tree.selection_set(a.row)
            self.tree.see(a.row)

        self._clear_slots()

        self.pv_title.configure(text=a.name)
        self.pv_sub.configure(text=os.path.basename(a.folder))

        lines = [asset_report(a)]
        if a.extra:
            lines.append("")
            lines.append(f"!  {a.extra} other file(s) of the same kind were ignored.")
        if a.weak:
            lines.append("")
            lines.append("!  A slot was filled by a weak name match - check it.")

        if page == "build":
            # No MRO yet. Show what would be built and render it, so a wrong
            # guess about which file is which channel is visible before writing.
            lines.append("")
            lines.append(assemble_report(a))
            self._page_note().configure(text="\n".join(lines))
            self._fill_build_slots(a)
            self._update_sel_label()
            self._preview_assemble(a)
            return

        if a.mro:
            self._load_into(a.mro, "mro")
            # ORM and MRO hold the same three channels in a different order, so
            # metal is in B for one and R for the other. Guessing wrong packs
            # the occlusion map as metal and looks plausible until it is in
            # engine, so the order is read off the name and the slot is set to
            # match - loudly, because the user can still override it.
            hint = metal_channel_hint(a.mro)
            if hint and hint != self.var_metal_channel.get():
                self.var_metal_channel.set(hint)
                self._log(t("{name}: channel order read from the file name - "
                            "metallic source set to {ch}.",
                            name=os.path.basename(a.mro), ch=hint), "warn")
                lines.append("")
                lines.append("!  " + t("Metallic source set to {ch} (read from "
                                       "the file name).", ch=hint))
        else:
            lines.append("")
            lines.append("!! No MRO / SRO / ORM map - drop one into the MRO slot.")
        if a.metal:
            self._load_into(a.metal, "metal")
        if a.basecolor:
            try:
                bc, _ = load_map(a.basecolor)
                self.basecolor_arr = bc
                self.basecolor_path = a.basecolor
            except Exception as e:
                self._log(f"BaseColor load failed: {e}", "warn")
        if a.spec:
            self._load_into(a.spec, "spec")
        elif self.basecolor_arr is not None:
            self._derive_spec(self.basecolor_path, self.basecolor_arr)
            lines.append("")
            lines.append("!  No specular map here - one was DERIVED from the basecolor")
            lines.append("   luminance. This is a placeholder, not authored reflectance.")
        else:
            lines.append("")
            lines.append("!! No specular map, and no basecolor to derive one from.")

        self._page_note().configure(text="\n".join(lines))
        self._update_sel_label()

    # ---------------- build page ---------------- #
    def _fill_build_slots(self, a):
        """Name the six channel slots after the maps the build will use.

        Names only - no pixels. Four 2K reads on the click is long enough to
        look hung, and the preview thread is about to decode the same files
        anyway; asking it to fill the thumbnails means one decode, off-thread.
        """
        v = ASSEMBLE_DEFAULTS
        for attr, kind in (("dz_rough", "rough"), ("dz_ao", "ao"),
                           ("dz_bmetal", "metal"), ("dz_bspec", "spec")):
            p = getattr(a, kind)
            dz = getattr(self, attr)
            if p:
                dz.set_path_only(p, t("source"))
            else:
                dz.set_file(None, note=t("no map  -  using {v}", v=v[kind]))
        # The two copies: named, never re-encoded, so there is nothing to show
        # but the name.
        for attr, kind, what in (("dz_base", "basecolor", "_D"),
                                 ("dz_norm", "normal", "_N")):
            p = getattr(a, kind)
            dz = getattr(self, attr)
            if p:
                dz.set_path_only(p, t("copied to {what}", what=what))
            else:
                dz.set_file(None, note=t("none  -  no {what} is written",
                                         what=what))

        plan = assemble_outputs(a)
        if plan:
            names = [os.path.basename(plan["mro"])]
            for k in ("d", "n"):
                if k in plan:
                    names.append(os.path.basename(plan[k]))
            self.build_out_lbl.configure(text="\n".join(names))
        else:
            self.build_out_lbl.configure(text=t("nothing loaded"))

    def _on_chan_map(self, files, kind):
        """A file dropped on a Build slot overrides that channel.

        The only real failure mode of an automatic name match is "right folder,
        wrong map in the slot", and the slot is where the user can see it - so
        this has to be a one-gesture fix rather than a re-scan.
        """
        path = files[0] if files else None
        if not path:
            return
        a = getattr(self, "current", None)
        if a is None or self._page_of(a) != "build":
            # Nothing to attach it to: the drop means "work on this folder".
            self._on_folder(os.path.dirname(path) or path)
            return
        if not path.lower().endswith(IMG_EXTS):
            self._log(f"Unsupported file type: {path}", "warn")
            return
        setattr(a, kind, path)
        if kind in ("rough", "ao"):
            # The output name comes from whichever of the two exists, so
            # swapping one in re-names the whole set.
            a.out_base = ue_base_name(a.rough or a.ao)
            a.name = a.out_base
        a.status = a.describe()
        a.run = a.ready
        self._fill_tree()
        self._refresh_row(a)
        self._select_asset(a)
        self._log(t("{kind} set to {name}", kind=kind,
                    name=os.path.basename(path)))

    def _preview_assemble(self, a):
        """Render the MRO an assemble would write. Nothing is written here.

        Off the UI thread: this reads three 2K maps, which is long enough to
        make the window look hung if it ran on the click.
        """
        tok = getattr(self, "_asm_tok", 0) + 1
        self._asm_tok = tok
        st = self._collect()
        self.busy_var.set(t("computing..."))
        # A build needs no "before", so the write button does not wait on the
        # preview to come back before it is clickable the way the pack path
        # does - it is enabled here and stays enabled.
        try:
            self.btn_write.configure(state="normal")
        except Exception:
            pass

        def work():
            try:
                img, info = build_mro(a, st)
                arr = np.asarray(img, dtype=np.float32) / 255.0
                self._queue.put(("assemble_preview",
                                 (tok, arr, f"{info['size'][0]}x{info['size'][1]}  "
                                  + t("preview"), info)))
            except Exception as e:
                self._queue.put(("assemble_failed", (tok, f"{a.name}: {e}")))

        threading.Thread(target=work, daemon=True).start()

    def _show_assemble_preview(self, arr, note, info):
        """Fill the four preview cells and the four channel thumbnails."""
        self.busy_var.set("")
        try:
            from PIL import ImageTk
            views = {"before": info["rough"], "after": info["packed"],
                     "packed": arr, "zones": info["ao"]}
            self._photos = []
            for key, (lab, cap) in self.pv_labels.items():
                ph = ImageTk.PhotoImage(thumb_from(views[key], (300, 300)))
                self._photos.append(ph)
                lab.configure(image=ph)
                cap.configure(text=self.pv_titles[key])
        except Exception as e:
            self._log(f"Preview render failed: {e}", "warn")
        # Thumbnails only - set_thumb leaves the file NAME under each slot
        # alone, and the name is what the user is checking.
        for attr, key in (("dz_rough", "rough"), ("dz_ao", "ao"),
                          ("dz_bmetal", "metal"), ("dz_bspec", "spec")):
            dz = getattr(self, attr, None)
            if dz is not None and key in info:
                dz.set_thumb(info[key])
        self._show_assemble_stats(arr, info, note)

    def _show_assemble_stats(self, arr, info, note):
        """The diagnostics block for a build.

        Says which channels came from a file and which fell back to a default,
        because a default is a guess the tool made and the user did not ask for.
        """
        st = info["st"]
        # The ranges come from `ranges`, not from the settings: with auto-range
        # on, the settings do not know the numbers until pack_channel resolves
        # them, and echoing the sliders here would report the PREVIOUS asset's
        # maps as if they were this build's.
        m_rng, s_rng = info["ranges"]
        ml, sl = st.band_levels(st.bit_depth)
        lines = [
            # `note` already carries "WxH  preview"; printing the size again
            # would read "64x64  64x64  preview".
            tpad("build") + note,
            tpad("bands") + f"metal {m_rng[0]:.3f}-{m_rng[1]:.3f}   "
                            f"spec {s_rng[0]:.3f}-{s_rng[1]:.3f}   "
                            f"({ml} / {sl} lv)",
        ]
        cur = getattr(self, "current", None)
        src = {k: (os.path.basename(getattr(cur, k)) if getattr(cur, k, None)
                   else None) for k in ("metal", "spec", "rough", "ao")}
        # R is two sources, not one: it is the packed metal+spec band, so
        # naming only one of them would misreport what is in the channel.
        for ch, keys in (("R", ("metal", "spec")), ("G", ("rough",)),
                         ("B", ("ao",))):
            lines.append(tpad(f"{ch} ") + " + ".join(
                src[k] or t("default {v}", v=ASSEMBLE_DEFAULTS[k])
                for k in keys))
        if info["resized"]:
            lines.append(tpad("resized") + "; ".join(info["resized"]))
        if info["defaults"]:
            lines.append(tpad("defaults") + t(
                "no source map for {ch} - the default was used",
                ch=", ".join(info["defaults"])))
        lines.append(tpad("note") + t("the source maps are not modified"))
        self.stats_var.set("\n".join(lines))

    def _tree_drop(self, event):
        """A folder dropped on the list re-roots the scan."""
        try:
            data = self.tree.tk.splitlist(event.data)
        except Exception:
            data = [event.data]
        for d in data:
            p = str(d).strip("{}")
            if os.path.isdir(p):
                self._on_folder(p)
                return
            if os.path.isfile(p):
                self._on_folder(os.path.dirname(p))
                return

    def _tree_set_all(self, on):
        # The visible page only. All/None sits directly under one list, so it
        # has to mean all of THAT list - ticking rows the user cannot see is
        # how a batch run ends up touching things it should not.
        for a in self._page_assets():
            if on and not a.ready:
                continue
            a.run = bool(on)
            self._refresh_row(a)

    def _derive_spec(self, path, arr):
        """Fill the spec slot from a basecolor / diffuse map.

        Labelled 'derived' in every place it surfaces - the spec slot, the
        diagnostics block, the log and the sidecar record - because it is a
        physically wrong stand-in that is very easy to forget about once the
        preview looks plausible.
        """
        try:
            derived, note = spec_from_basecolor(arr, self.n_pct.get())
        except Exception as e:
            self._log(f"Could not derive spec from basecolor: {e}", "warn")
            return
        self.spec_arr = derived
        self.spec_info = {"path": path, "channels": 1, "derived": True,
                          "size": (derived.shape[1], derived.shape[0])}
        self.spec_derived = True
        self.spec_derived_note = note
        self.dz_spec.set_file(path, derived, "DERIVED from basecolor")
        self._log(f"Spec DERIVED from basecolor: {os.path.basename(path)}  ({note})",
                  "warn")
        self._schedule_preview()

    def _load_into(self, path, which):
        if not path.lower().endswith(IMG_EXTS):
            self._log(f"Unsupported file type: {path}", "warn")
            return
        try:
            arr, info = load_map(path)
        except Exception as e:
            messagebox.showerror(t("Load failed"), f"{path}\n{e}")
            return
        note = f"{info['channels']}ch"
        if info.get("truncated"):
            note += "  16-bit src (read as 8-bit)"
        if which == "mro":
            self.mro_arr, self.mro_info = arr, info
            self.dz_mro.set_file(path, arr, note)
        elif which == "spec":
            # A basecolor / diffuse map dropped into the spec slot is taken as a
            # request to derive one, which is what the slot hint promises.
            if classify_map(path)[0] == "basecolor":
                self.basecolor_arr, self.basecolor_path = arr, path
                self._derive_spec(path, arr)
                return
            self.spec_arr, self.spec_info = arr, info
            self.spec_derived = False
            self.spec_derived_note = ""
            self.dz_spec.set_file(path, arr, note)
        else:
            self.metal_arr = arr
            self.metal_path = path
            self.dz_metal.set_file(path, arr, note)
        self._log(f"Loaded {which.upper()}: {os.path.basename(path)}  {info['size'][0]}x{info['size'][1]}  {note}")
        self._schedule_preview()

    # ---------------- preview ---------------- #
    def _schedule_preview(self):
        if self._pending:
            self.root.after_cancel(self._pending)
        self._pending = self.root.after(220, self._run_preview)

    def _run_preview(self):
        self._pending = None
        if self.mro_arr is None or self.spec_arr is None:
            self.btn_write.configure(state="disabled")
            return
        st = self._collect()
        err = self._validate(st)
        if err:
            self.stats_var.set(err)
            self.btn_write.configure(state="disabled")
            return
        if self._busy:
            self.root.after(120, self._run_preview)
            return
        self._busy = True
        self.busy_var.set(t("computing..."))
        mro, spec = self.mro_arr, self.spec_arr
        metal_src = self.metal_arr if self.metal_arr is not None else mro
        # Reset per preview: this is what the next write will report, so it must
        # describe the asset being previewed, not every one seen this session.
        self._resized = []

        def work():
            try:
                # The MRO is the destination - the result is written over it -
                # so every other map is matched to IT rather than to each other.
                # Matching them to each other would produce a packed map that
                # no longer fits the file it is about to replace.
                def _fit(arr, label):
                    fitted, was = match_size(arr, mro.shape)
                    if was:
                        note = f"{label} {was[0]}x{was[1]} -> " \
                               f"{mro.shape[1]}x{mro.shape[0]}"
                        self._resized.append(note)
                        self._queue.put(("log", (t(
                            "SIZE {name}: resampled {w}x{h} -> {tw}x{th} to "
                            "match the MRO.", name=label, w=was[0], h=was[1],
                            tw=mro.shape[1], th=mro.shape[0]),)))
                    return fitted

                m_src = _fit(metal_src, os.path.basename(self.metal_path)
                             if getattr(self, "metal_path", None) else "metallic")
                s_src = _fit(spec, os.path.basename(
                    (self.spec_info or {}).get("path", "spec")
                    if isinstance(self.spec_info, dict) else "spec"))
                if m_src.shape[:2] != mro.shape[:2] or s_src.shape[:2] != mro.shape[:2]:
                    # Only possible if match_size did nothing, which would mean
                    # a channel count disagreement rather than a size one.
                    raise ValueError(t("could not match map sizes to the MRO"))
                m = extract_channel(m_src, st.metal_channel)
                s = extract_channel(s_src, st.spec_channel)
                out, stats = pack_channel(m, s, st)
                dbg = zone_debug(m, s, st)
                rt = roundtrip_error(m, s, st, st.bit_depth)
                stats.update(rt)
                self._queue.put(("done", (out, dbg, stats, st)))
            except Exception as e:
                self._queue.put(("fail", (str(e),)))

        threading.Thread(target=work, daemon=True).start()

    def _poll(self):
        """Main-thread drain of worker results - Tk is not thread-safe.

        One bad payload must not stop the drain. An exception raised here
        propagates out of the `after` callback, so the re-arm on the last line
        never runs and the queue is never drained again: the window keeps
        working but silently stops showing progress, results and log lines for
        the rest of the session. That is a far worse failure than the bug that
        caused it, so each message is handled on its own.
        """
        try:
            while True:
                kind, payload = self._queue.get_nowait()
                try:
                    self._handle(kind, payload)
                except Exception as e:
                    # Surfaced in the log, not swallowed: the user still sees
                    # that something went wrong, and the loop keeps running.
                    self._log(f"[poll {kind}] {e}", "warn")
        except queue.Empty:
            pass
        self.root.after(100, self._poll)

    def _handle(self, kind, payload):
        """Apply one queued message. Split out of _poll so it can fail alone."""
        if kind == "done":
            self._preview_done(*payload)
        elif kind == "fail":
            self._preview_failed(payload[0])
        elif kind == "tree":
            row, values = payload
            if self.tree.exists(row):
                self.tree.item(row, values=values)
        elif kind == "asset":
            a, status = payload
            a.status = status
            self._refresh_row(a)
        elif kind == "prog":
            i, n = payload
            self.prog.configure(value=i)
            self.busy_var.set(t("packing {i}/{n}...", i=i, n=n))
        elif kind == "packdone":
            self._pack_finished(*payload)
        elif kind == "log":
            self._log(payload[0])
        elif kind == "warn":
            self._log(payload[0], "warn")
        elif kind == "albedo":
            self._report_albedo(payload[1], where=payload[0])
        elif kind == "assemble_preview":
            tok, arr, note, info = payload
            # Drop the result if the user moved on while it built.
            if tok == getattr(self, "_asm_tok", None):
                self._show_assemble_preview(arr, note, info)
        elif kind == "assemble_failed":
            tok, msg = payload
            if tok == getattr(self, "_asm_tok", None):
                self.busy_var.set("")
                self.stats_var.set(t("Error: {err}", err=msg))
                self.btn_write.configure(state="disabled")
        elif kind == "built":
            self._built = bool(payload[0])
        elif kind == "analyze":
            self._analyze_done(*payload)

    def _preview_failed(self, e):
        self._busy = False
        self.busy_var.set("")
        self.stats_var.set(t("Error: {err}", err=e))
        self.btn_write.configure(state="disabled")

    def _preview_done(self, out, dbg, stats, st):
        self._busy = False
        self.busy_var.set("")
        self.result, self.stats, self.result_st = out, stats, st
        try:
            from PIL import ImageTk
            base = self.mro_arr
            ch = {"R": 0, "G": 1, "B": 2}[st.out_channel]
            before = base[..., ch]
            packed_rgb = base.copy()
            packed_rgb[..., ch] = out
            views = {"before": before, "after": out, "packed": packed_rgb, "zones": dbg}
            self._photos = []
            for key, (lab, cap) in self.pv_labels.items():
                im = thumb_from(views[key], (300, 300))
                ph = ImageTk.PhotoImage(im)
                self._photos.append(ph)
                lab.configure(image=ph)
                cap.configure(text=self.pv_titles[key])
        except Exception as e:
            self._log(f"Preview render failed: {e}", "warn")

        bits = "8-bit"
        if st.bit_depth == 16:
            bits = "16-bit"
        r = st.resolved()
        ml, sl = st.band_levels(st.bit_depth)
        mi = stats.get("metal_in", (0.0, 1.0))
        si = stats.get("spec_in", (0.0, 1.0))
        pm_lo, pm_hi, ps_lo, ps_hi = st.bands_ps()
        lines = [
            tpad("bands") +
            f"metal {r.metal_lo:.3f}-{r.metal_hi:.3f} ({ml} lv)   "
            f"spec {r.spec_lo:.3f}-{r.spec_hi:.3f} ({sl} lv)",
            tpad("PS levels") +
            f"metal {pm_lo}-{pm_hi}   spec {ps_lo}-{ps_hi}   "
            f"thr {unit_to_ps(st.decode_threshold())}",
            tpad("src range") +
            f"metal {mi[0]:.3f}-{mi[1]:.3f}{'  auto' if st.metal_auto_range else ''}   "
            f"spec {si[0]:.3f}-{si[1]:.3f}{'  auto' if st.spec_auto_range else ''}",
            tpad("levels kept") +
            f"metal {stats.get('levels_metal', 0)}   "
            f"spec {stats.get('levels_spec', 0)}   "
            + t("(total {n}, {bits} out)", n=stats["levels_8bit"], bits=bits),
            tpad("range") +
            f"{stats['min']:.4f} .. {stats['max']:.4f}   "
            + t("mean {v}", v=f"{stats['mean']:.4f}"),
            tpad("split") +
            f"metal {stats['metal_pct']:.1f}%   spec {stats['spec_pct']:.1f}%",
            tpad("clipped") +
            f"{stats['clipped_pct']:.2f}%  ({stats['clipped_px']} px)",
            tpad("decode thr") + f"{st.decode_threshold():.4f}",
        ]
        if "metal_rmse" in stats:
            lines.append(
                tpad("decode err") +
                f"metal {stats['metal_rmse']:.3f} rms / {stats['metal_max']:.1f} max lv   "
                f"spec {stats['spec_rmse']:.3f} rms / {stats['spec_max']:.1f} max lv")
            if stats["misclassified"]:
                lines.append(t("!! {n} px ({pct}%) decode to the WRONG band",
                               n=stats["misclassified"],
                               pct=f"{stats['misclassified_pct']:.3f}"))
            else:
                lines.append(tpad("branch")
                             + t("100% recoverable (0 px misclassified)"))
        if stats["clipped_pct"] > 0.01:
            lines.append(t("!! clipping - use Zone mode or narrow the bands"))
        if r.metal_lo <= r.spec_hi:
            lines.append(t("!! bands overlap - decoder cannot separate them"))
        if stats["levels_8bit"] < 32:
            lines.append(t("!! very few levels - expect banding"))
        # A band narrower than the number of distinct source values it has to
        # hold is lossy no matter how good the remap is. Say so in source units.
        for tag, cap, used in (("metal", ml, stats.get("src_levels_metal")),
                               ("spec", sl, stats.get("src_levels_spec"))):
            if used and cap and used > cap:
                lines.append(t("!  {tag} band holds {cap} levels but the source has "
                               "{used} distinct values ({ratio}x compression)",
                               tag=tag, cap=cap, used=used,
                               ratio=f"{used / cap:.1f}"))
        # Provenance, last so it is the line nearest the buttons: nobody should
        # ship a derived spec map without having been told twice.
        if self.spec_derived:
            lines.append(t("!  spec is DERIVED from basecolor, not authored ({note})",
                           note=self.spec_derived_note))
        self.stats_var.set("\n".join(lines))

        # How much the remap actually bought, in the unit that matters.
        try:
            note = []
            for tag, (lo, hi), auto in (("metal", mi, st.metal_auto_range),
                                        ("spec", si, st.spec_auto_range)):
                span = max(1e-6, hi - lo)
                if auto and span < 0.999:
                    note.append(f"{tag} x{1.0 / span:.2f}")
            if note:
                self.range_note.configure(
                    text=t("Remap gain: {gains} more levels than a nominal 0-1 fit. "
                           "Shader must undo this - re-copy the decode snippet.",
                           gains=", ".join(note)),
                    foreground="#0a6b0a")
            else:
                self.range_note.configure(
                    text=t("Nominal 0-1 range - no remap gain. Turn auto-fit on to "
                           "reclaim unused levels."), foreground="#8a6000")
        except Exception:
            pass
        self.btn_write.configure(state="normal")

    def _validate(self, st):
        if self.mro_arr is None or self.spec_arr is None:
            return "Load an MRO and a Spec map to begin."
        if self.mro_info["path"] == self.spec_info["path"]:
            return "MRO and Spec are the same file."
        # No size check here any more. A spec at a different resolution was a
        # hard stop, which made ordinary sets unpackable; the preview resamples
        # to the MRO and says so in the log. (This was the gate the GUI actually
        # surfaced - the later "size mismatch" in the worker never got reached.)
        ch = {"R": 0, "G": 1, "B": 2}[st.out_channel]
        if ch >= self.mro_arr.shape[2]:
            return f"MRO has no {st.out_channel} channel."
        return ""

    # ---------------- write ---------------- #
    def _write_over_original(self):
        if self.result is None or self.mro_info is None:
            return
        path = self.mro_info["path"]
        st = self._collect()
        if os.path.splitext(path)[1].lower() not in (".png", ".tga", ".tif", ".tiff", ".bmp"):
            if not messagebox.askyesno(t("Confirm"), t(
                    "{name} is lossy (jpg/webp).\nOverwrite anyway?",
                    name=os.path.basename(path))):
                return
        if BACKUP_SUFFIX in os.path.basename(path):
            messagebox.showerror(t("Refusing"),
                                 t("That file looks like a backup. Pick the original MRO."))
            return
        bak = t("backed up first") if st.backup else t("NO BACKUP")
        extra = ""
        if self.spec_derived:
            extra = "\n\n" + t("NOTE: the specular half was DERIVED from the "
                               "basecolor map, not authored. It is a placeholder.")
        if not messagebox.askyesno(
                t("Overwrite original?"),
                t("{path}\n\nwill be REPLACED with the packed version.\n"
                  "Original: {bak}{extra}\n\nProceed?",
                  path=path, bak=bak, extra=extra)):
            return
        self._do_write(path, backup=st.backup)

    def _save_as(self):
        if self.result is None:
            return
        p = filedialog.asksaveasfilename(defaultextension=".png", initialfile="MRO_packed.png",
                                         filetypes=[("PNG", "*.png"), ("TGA", "*.tga"), ("TIFF", "*.tif")])
        if p:
            self._do_write(p, backup=False)

    def _do_write(self, out_path, backup: bool):
        # Use the settings that actually produced self.result, not a fresh read of
        # the widgets. If a slider moved after the preview finished, the freshly
        # collected values would describe pixels that were never written.
        st = self.result_st or self._collect()
        ranges, _ = self._current_ranges(st)
        override = False            # set when the user overrides a failed check
        alb = None                  # gate result, kept for the sidecar record
        try:
            # --- metal albedo gate ------------------------------------- #
            # This is the single-asset path, which is how most assets get
            # packed: drop a folder, press the button. For a while it had no
            # gate at all, so the feature was silently dead here while working
            # everywhere else. `albedo_gate` is shared with the batch path so
            # the two cannot drift apart again.
            metal_src = self.metal_arr if self.metal_arr is not None else self.mro_arr
            if metal_src is not None and self.mro_arr is not None:
                metal_src, _ = match_size(metal_src, self.mro_arr.shape)
            mask = extract_channel(metal_src, st.metal_channel) \
                if metal_src is not None else None
            # Basecolor has to match the mask too, or the check reports a size
            # mismatch and tests nothing.
            if self.basecolor_arr is not None and mask is not None:
                self.basecolor_arr, _ = match_size(self.basecolor_arr, mask.shape)
            if st.check_albedo and not self.metal_arr and previously_packed(out_path):
                alb = albedo_gate(st, None, self.basecolor_arr, mask_source="")
                alb["reason"] = ("MRO already packed - pass a separate metallic "
                                 "map to re-check")
            else:
                alb = albedo_gate(
                    st, mask, self.basecolor_arr,
                    mask_source=(os.path.basename(self.metal_path)
                                 if getattr(self, "metal_path", None)
                                 else f"MRO.{st.metal_channel}"))
            self._report_albedo(alb, where=os.path.basename(out_path))
            if not alb["ok"] and st.albedo_block:
                # albedo_gate raises in this case; reaching here means a
                # non-raising caller, so refuse explicitly rather than write.
                raise AlbedoError(alb)
        except AlbedoError as e:
            # A content problem, not a tool problem, so it gets its own dialog:
            # buried in the log it would read as "the tool broke".
            self._log(str(e), "warn")
            # Refusing outright is right by default, but it has to be
            # refusable. Sometimes the dark patch is a decal, an under-construction
            # area, or simply not this week's problem, and a tool that can only
            # say no gets switched off. So: ask, and record the answer.
            if not messagebox.askyesno(
                    t("Metal albedo check failed"),
                    t("{path}\n\n{err}\n\nWrite it anyway?\n\n"
                      "The metal will read as too dark in engine. Answer No to go "
                      "back and brighten the basecolor.",
                      path=os.path.basename(out_path), err=e)):
                self._log(t("ALBEDO OVERRIDE declined - nothing was written."),
                          "warn")
                return
            self._log(t("ALBEDO OVERRIDE - writing anyway at your request. This "
                        "is recorded in {log}.", log=LOG_NAME), "warn")
            override = True
            alb = e.res
        try:
            self.busy_var.set(t("writing..."))
            self.root.update_idletasks()
            img = compose_output(self.mro_arr, self.result, st, st.bit_depth)

            bak_path = None
            if backup and os.path.exists(out_path):
                bak_path = make_backup(out_path, st.keep_backups)
                self._log(f"Backup: {os.path.basename(bak_path)}")

            atomic_write(img, out_path, self.mro_info.get("dpi"))

            # verify
            chk, _ = load_map(out_path)
            expect = np.rint(self.result * 255).astype(np.uint8)
            ch = {"R": 0, "G": 1, "B": 2}[st.out_channel]
            got = np.rint(chk[..., ch] * 255).astype(np.uint8)
            if st.bit_depth == 8 and not np.array_equal(got, expect):
                self._log("WARNING: written file does not match computed result", "warn")

            folder = os.path.dirname(out_path) or "."
            log = read_backup_log(folder)
            rec = log.get(os.path.basename(out_path), {})
            # Always stamp the decode constants, backup or not: without these the
            # packed file is undecodable once the session is gone.
            rec["decode"] = decode_record(st, ranges)
            rec["written"] = datetime.now().isoformat(timespec="seconds")
            stamp_albedo(rec, alb)
            if self._resized:
                rec["resized"] = list(self._resized)
            else:
                rec.pop("resized", None)
            # Provenance travels with the file. Six months from now the only way
            # to know the spec half was a basecolor guess is this record.
            if self.spec_derived:
                rec["spec_source"] = {
                    "derived_from_basecolor": True,
                    "file": os.path.basename(self.basecolor_path or ""),
                    "method": self.spec_derived_note,
                    "warning": "Placeholder: basecolor is albedo, not reflectance. "
                               "Replace with an authored specular map.",
                }
            else:
                rec.pop("spec_source", None)
            if bak_path:
                rec["latest_backup"] = os.path.basename(bak_path)
                rec.setdefault("history", []).append({
                    "backup": os.path.basename(bak_path),
                    "time": datetime.now().isoformat(timespec="seconds"),
                    "settings": asdict(st),
                    "decode": rec["decode"],
                })
                rec["history"] = rec["history"][-50:]
            log[os.path.basename(out_path)] = rec
            write_backup_log(folder, log)

            self._log(f"WROTE {out_path}  ({img.size[0]}x{img.size[1]}, {st.bit_depth}-bit, "
                      f"{st.out_channel} packed)")
            if ranges:
                (m_lo, m_hi), (s_lo, s_hi) = ranges
                if abs(m_lo) > 1e-6 or abs(m_hi - 1.0) > 1e-6 or \
                   abs(s_lo) > 1e-6 or abs(s_hi - 1.0) > 1e-6:
                    self._log(f"  decode needs: metal range {m_lo:.4f}-{m_hi:.4f}, "
                              f"spec range {s_lo:.4f}-{s_hi:.4f}  (logged in "
                              f"{LOG_NAME})", "warn")
        except Exception as e:
            self._log(f"WRITE FAILED: {e}", "warn")
            messagebox.showerror(t("Write failed"), str(e))
        finally:
            self.busy_var.set("")

    def _restore(self):
        if self.mro_info is None:
            return
        path = self.mro_info["path"]
        bak = latest_backup(path)
        if not bak:
            messagebox.showinfo(t("Restore"), t("No backup found for this file."))
            return
        if messagebox.askyesno(t("Restore"),
                               t("Restore {path}\nfrom\n{bak} ?", path=path, bak=bak)):
            shutil.copy2(bak, path)
            self._log(f"Restored {os.path.basename(path)} from {os.path.basename(bak)}")
            self._load_into(path, "mro")

    def _open_folder(self):
        if self.mro_info:
            try:
                os.startfile(os.path.dirname(self.mro_info["path"]) or ".")
            except Exception as e:
                self._log(str(e))

    # ---------------- unified pack ---------------- #
    def _pack_clicked(self):
        """One button for both cases.

        The old UI made the user decide up front whether they were doing a
        "single" or a "batch". They are the same operation, so the decision is
        made from the checked count instead: one checked asset takes the
        confirm-and-write path with its live preview, several take the worker.

        It is also scoped to the visible page. Pressing "Build MRO" must not
        reach into the Pack list and repack something in place.
        """
        pool = [a for a in getattr(self, "assets", [])
                if self._page_of(a) == self.page]
        checked = [a for a in pool if a.run and a.ready]

        # No scan at all: the maps were dropped straight onto the slots.
        if not getattr(self, "assets", None):
            if self.result is not None:
                self._write_over_original()
            else:
                messagebox.showinfo(t("Nothing to pack"),
                                    t("Drop a texture folder, or drop maps onto the slots."))
            return

        if not checked:
            # A dead end that just says "click the box again" is how a small
            # annoyance becomes "this tool hates me". Ready assets exist in the
            # list, so offer to tick them; that is almost always what the user
            # wanted when they pressed Pack with nothing checked.
            ready = [a for a in pool if a.ready]
            if not ready:
                messagebox.showinfo(
                    t("Nothing to pack"),
                    t("Nothing to build on this page. A build needs a "
                      "roughness or an AO map - the Pack page is the one that "
                      "needs an MRO map, a spec and a metallic.")
                    if self.page == "build" else
                    t("No packable asset in the list. Each row needs an MRO map "
                      "plus a spec or a basecolor - the Status column says what "
                      "each one is missing."))
                return
            if not messagebox.askyesno(
                    t("Nothing to pack"),
                    t("No asset is checked.\n\nCheck all {n} ready asset(s) and "
                      "pack them?", n=len(ready))):
                return
            self._tree_set_all(True)
            checked = [a for a in pool if a.run and a.ready]

        # A single checked asset that is already previewed is written through the
        # preview path, so what gets written is exactly the pixels on screen.
        if len(checked) == 1 and checked[0] is getattr(self, "current", None) \
                and self.result is not None:
            self._write_over_original()
            return

        self._run_assets(checked)

    def _run_assets(self, assets, override_blocked=False):
        st = self._collect()
        if override_blocked:
            # The user already saw the failure and asked for these to ship.
            # Warn-only for this pass, and the override is stamped per asset.
            st.albedo_block = False
        dry = bool(self.dry_var.get())
        n_der = sum(1 for a in assets if a.derived)
        extra = ""
        if n_der:
            extra = "\n\n" + t(
                "NOTE: {n} of them have NO specular map. Their specular half "
                "will be DERIVED from the basecolor - a placeholder, not "
                "authored reflectance.", n=n_der)
        # An override pass was already confirmed - that is what the override
        # dialog is - so asking again would just train people to click Yes.
        n_build = sum(1 for a in assets if a.assemble)
        n_pack = len(assets) - n_build
        backup_txt = t("backed up first") if st.backup else t("NO BACKUP")
        if n_build and not n_pack:
            ask = t("{n} new MRO map(s) will be BUILT from the separate channel "
                    "maps. Existing outputs are {backup}. The source files are "
                    "not modified.{extra}\n\nProceed?",
                    n=n_build, backup=backup_txt, extra=extra)
        elif n_build:
            ask = t("{b} new MRO map(s) built and {p} existing MRO map(s) "
                    "REPLACED in place. Existing outputs are {backup}.{extra}"
                    "\n\nProceed?",
                    b=n_build, p=n_pack, backup=backup_txt, extra=extra)
        else:
            ask = t("{n} asset(s) will have their MRO map REPLACED in place.\n"
                    "Original: {backup}.{extra}\n\nProceed?",
                    n=len(assets), backup=backup_txt, extra=extra)
        if not dry and not override_blocked and not messagebox.askyesno(
                t("Pack and overwrite?"), ask):
            return

        pct = self.n_pct.get()
        for a in assets:
            a.status = "waiting"
            self._refresh_row(a)
        self.btn_write.configure(state="disabled")
        self.prog.pack(fill="x", side="bottom", pady=(6, 0))
        self.prog.configure(maximum=len(assets), value=0)
        self.busy_var.set(t("packing {i}/{n}...", i=0, n=len(assets)))

        def work():
            ok = fail = blocked = 0
            blocked_assets = []
            built = False
            for i, a in enumerate(assets, 1):
                # NB: status strings stay ENGLISH here. They are machine keys -
                # _row_tag prefix-matches them to pick the row colour, and
                # _short_status translates them for display. Putting translated
                # text in here mis-colours every row in any other language.
                self._queue.put(("asset", (a, "working...")))
                try:
                    res = process_asset(a, st, dry=dry, auto_percentile=pct)
                    clipped = res["stats"]["clipped_pct"]
                    tag = "dry ok" if dry else "done"
                    self._queue.put(("asset", (a, f"{tag} - clipped {clipped:.2f}%")))
                    if dry:
                        msg = t("DRY {name}", name=os.path.basename(
                            res["path"] if res.get("assembled") else a.mro))
                    elif res.get("assembled"):
                        msg = t("BUILT {name}", name=os.path.basename(res["path"]))
                        built = True
                    else:
                        msg = t("WROTE {name}", name=os.path.basename(a.mro))
                    if res["derived"]:
                        msg += "  " + t("[spec DERIVED from basecolor]")
                    self._queue.put(("log", (msg,)))
                    for nm, what in (res.get("copies") or {}).items():
                        self._queue.put(("log", (t("  COPY {name} - {what}",
                                                   name=nm, what=t(what)),)))
                    if res.get("defaults"):
                        self._queue.put(("log", (
                            t("  no source map for {ch} - used the default",
                              ch=", ".join(res["defaults"])),)))
                    alb = res.get("albedo")
                    if alb:
                        # Reported in every outcome, including PASS. A check
                        # that only speaks up on failure is indistinguishable
                        # from one that never ran.
                        self._queue.put(("albedo", (a.name, alb)))
                    ok += 1
                except AlbedoError as e:
                    # Reported apart from ordinary failures: nothing is broken,
                    # the texture is simply not allowed through yet.
                    self._queue.put(("asset", (a, "BLOCKED: metal too dark")))
                    self._queue.put(("warn", (f"{a.name}: {e}",)))
                    blocked += 1
                    fail += 1
                    blocked_assets.append(a)
                except Exception as e:
                    self._queue.put(("asset", (a, f"FAILED: {e}")))
                    self._queue.put(("warn", (t("FAILED {name}: {err}", name=a.name, err=e),)))
                    fail += 1
                self._queue.put(("prog", (i, len(assets))))
            self._queue.put(("built", (built,)))
            self._queue.put(("packdone", (ok, fail, dry, blocked, blocked_assets)))

        threading.Thread(target=work, daemon=True).start()

    def _pack_finished(self, ok, fail, dry, blocked=0, blocked_assets=None):
        self.busy_var.set("")
        try:
            self.prog.pack_forget()
        except Exception:
            pass
        if self.result is not None:
            self.btn_write.configure(state="normal")
        self._log(t("Complete: {ok} ok, {fail} failed", ok=ok, fail=fail)
                  + (("  " + t("(dry run)")) if dry else ""),
                  "warn" if fail else "info")
        # A blocked asset is a content problem, not a tool problem, so it gets
        # its own dialog: buried in the log it would read as "the tool broke".
        # It also offers the way out. "No" cannot be the only answer a tool has
        # - sometimes the dark patch is a decal or simply not this week's
        # problem, and a checker with no override gets switched off entirely.
        if blocked and not dry:
            if messagebox.askyesno(
                    t("Metal albedo check failed"),
                    t("{n} asset(s) were NOT packed because metal areas of their "
                      "basecolor are darker than the darkest metal on the "
                      "reference chart ({ref}, {floor:.4f} linear / PS {ps}).\n\n"
                      "Write them anyway?\n\n"
                      "They will read as too dark in engine. Answer No to go back "
                      "and fix the basecolor or the metallic mask; the per-asset "
                      "numbers are in the log.",
                      n=blocked, ref=DARKEST_METAL[0], floor=MIN_METAL_ALBEDO,
                      ps=linear_to_ps(MIN_METAL_ALBEDO))):
                self._log(t("ALBEDO OVERRIDE - {n} blocked asset(s) re-running "
                            "with the check in warn-only mode.", n=blocked),
                          "warn")
                self._run_assets(list(blocked_assets or []), override_blocked=True)
                return
        elif blocked and dry:
            messagebox.showinfo(
                t("Metal albedo check failed"),
                t("{n} asset(s) would be blocked: metal areas of their basecolor "
                  "are darker than the darkest metal on the reference chart "
                  "({ref}, {floor:.4f} linear / PS {ps}). Nothing was written "
                  "(dry run).",
                  n=blocked, ref=DARKEST_METAL[0], floor=MIN_METAL_ALBEDO,
                  ps=linear_to_ps(MIN_METAL_ALBEDO)))
        # A build creates files that were not in the list, so the list is stale
        # the moment it finishes: rescan, and the new T_*_MRO shows up (and
        # reads "already assembled", which is why it is not offered for packing
        # again).
        if not dry and getattr(self, "_built", False):
            self._built = False
            self._rescan()
            return
        # Reload the current asset so the preview reflects what is now on disk.
        if not dry and ok and getattr(self, "current", None) is not None:
            if self.current.mro and os.path.exists(self.current.mro):
                self._load_into(self.current.mro, "mro")

    # ---------------- misc ---------------- #
    def _on_close(self):
        save_last_settings(self._collect())
        self.root.destroy()


# --------------------------------------------------------------------------- #
#  UI preferences (text size, disclosure state)
# --------------------------------------------------------------------------- #
# Deliberately NOT part of PackSettings: nothing here affects a single output
# pixel, and mixing it in would put cosmetic keys into shared team presets and
# into the decode record stamped next to written textures.
UI_SCALES = {
    "Normal":     {"base": 9,  "label": "Normal  (9 pt)"},
    "Large":      {"base": 11, "label": "Large  (11 pt)"},
    "Larger":     {"base": 13, "label": "Larger  (13 pt)"},
    "Largest":    {"base": 16, "label": "Largest  (16 pt)"},
}
UI_SCALE_ORDER = ("Normal", "Large", "Larger", "Largest")
DEFAULT_UI_SCALE = "Large"          # the old hardcoded 9 pt was too small to read


def _ui_prefs_file() -> str:
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    d = os.path.join(base, "MROPacker")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "ui_prefs.json")


def load_ui_prefs() -> dict:
    prefs = {"scale": DEFAULT_UI_SCALE, "show_advanced": False, "lang": "auto"}
    try:
        with open(_ui_prefs_file(), "r", encoding="utf-8") as f:
            d = json.load(f)
        if d.get("scale") in UI_SCALES:
            prefs["scale"] = d["scale"]
        prefs["show_advanced"] = bool(d.get("show_advanced", False))
        # "auto" is a real, distinct choice, not a missing value: it means
        # "keep following the OS", so it has to survive a round trip rather
        # than being normalised into whatever language it resolved to today.
        if d.get("lang") in LANGS or d.get("lang") == "auto":
            prefs["lang"] = d["lang"]
    except Exception:
        pass
    return prefs


def save_ui_prefs(prefs: dict):
    try:
        with open(_ui_prefs_file(), "w", encoding="utf-8") as f:
            json.dump(prefs, f, indent=2)
    except Exception:
        pass


def apply_ui_scale(root, scale_name: str) -> dict:
    """Resize every ttk/tk font in one shot and return the pt sizes in use.

    Named fonts are the single lever that actually works here: ttk themes derive
    widget fonts from TkDefaultFont etc., so reconfiguring those restyles the
    whole app including widgets already built. Per-widget `font=` overrides do
    NOT follow, which is why the few hardcoded ones are driven from the returned
    sizes instead.
    """
    import tkinter.font as tkfont
    base = UI_SCALES.get(scale_name, UI_SCALES[DEFAULT_UI_SCALE])["base"]
    sizes = {
        "base": base,
        "small": max(7, base - 2),
        "mono": base,
        "title": base + 5,
        "heading": base + 1,
        "canvas": max(7, base - 1),
    }
    for name, size in (("TkDefaultFont", base), ("TkTextFont", base),
                       ("TkMenuFont", base), ("TkHeadingFont", base),
                       ("TkTooltipFont", sizes["small"]),
                       ("TkIconFont", base), ("TkSmallCaptionFont", sizes["small"]),
                       ("TkCaptionFont", base)):
        try:
            tkfont.nametofont(name).configure(size=size)
        except Exception:
            pass
    try:
        tkfont.nametofont("TkFixedFont").configure(size=sizes["mono"])
    except Exception:
        pass
    # Treeview row height must grow with the text or rows clip.
    try:
        ttk.Style(root).configure("Treeview", rowheight=int(base * 2.2))
    except Exception:
        pass
    return sizes


# --------------------------------------------------------------------------- #
#  Persistent last-used settings
# --------------------------------------------------------------------------- #
def _settings_file() -> str:
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    d = os.path.join(base, "MROPacker")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "last_settings.json")


def save_last_settings(st: PackSettings):
    try:
        with open(_settings_file(), "w", encoding="utf-8") as f:
            json.dump(asdict(st), f, indent=2)
    except Exception:
        pass


def load_last_settings() -> Optional[PackSettings]:
    try:
        with open(_settings_file(), "r", encoding="utf-8") as f:
            d = json.load(f)
        return PackSettings(**{k: v for k, v in d.items() if k in PackSettings.__dataclass_fields__})
    except Exception:
        return None


# --------------------------------------------------------------------------- #
#  CLI
# --------------------------------------------------------------------------- #
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="MRO_Packer",
        description="Pack metallic + specular into one channel of an MRO texture.")
    # Shipped as a standalone exe that gets copied around, so "which build is
    # this?" has to be answerable without opening the GUI.
    p.add_argument("--version", action="version",
                   version=f"MRO Packer {APP_VERSION}")
    p.add_argument("--mro", help="MRO / ORM map (metallic source and destination)")
    p.add_argument("--spec", help="Specular map")
    p.add_argument("--metal", help="optional separate metallic map (defaults to MRO R)")
    p.add_argument("--out", help="output path (default: overwrite --mro)")
    p.add_argument("--in-place", action="store_true", help="overwrite the MRO in place (backup first)")
    p.add_argument("--no-backup", action="store_true", help="do not keep a backup")
    p.add_argument("--preset", help="JSON preset with any PackSettings fields")
    p.add_argument("--dry-run", action="store_true", help="report stats only, write nothing")
    d = DEFAULT_SETTINGS
    p.add_argument("--mode", choices=("zone", "add"), default=d.mode)
    # Default is None, not d.split: the shipped default is the studio convention's
    # ABSOLUTE band edges, so --split must be opt-in. Defaulting it to a number
    # and forcing linked mode is how the CLI silently ignored the studio bands.
    p.add_argument("--split", type=float, default=None,
                   help="band boundary: metal gets [split..1], spec gets [0..split-guard]. "
                        "Passing this switches to linked-split mode and REPLACES the "
                        "default studio band edges. 0.5 = even 50/50.")
    p.add_argument("--linked-split", action="store_true",
                   help="derive both bands from --split instead of using the default "
                        "studio S-channel edges")
    p.add_argument("--guard", type=float, default=d.guard,
                   help="dead zone between the bands (default 0.01)")
    p.add_argument("--manual-bands", action="store_true",
                   help="ignore --split and use the explicit --metal-lo/hi --spec-lo/hi values")
    # Artists specify conventions in Photoshop levels, not floats. Accept them
    # directly so nobody has to divide by 255 by hand.
    p.add_argument("--convention", choices=tuple(CONVENTIONS),
                   help="named studio convention: " +
                        "; ".join(f"{k} = {v['label']}" for k, v in CONVENTIONS.items()))
    p.add_argument("--metal-ps", metavar="LO-HI",
                   help="metal band in Photoshop 0-255 levels, e.g. 180-255")
    p.add_argument("--spec-ps", metavar="LO-HI",
                   help="spec band in Photoshop 0-255 levels, e.g. 115-140")
    p.add_argument("--sweep", action="store_true",
                   help="report decode error across split ratios and exit (needs --mro/--spec)")
    p.add_argument("--metal-lo", type=float, default=d.metal_lo)
    p.add_argument("--metal-hi", type=float, default=d.metal_hi)
    p.add_argument("--spec-lo", type=float, default=d.spec_lo)
    p.add_argument("--spec-hi", type=float, default=d.spec_hi)
    p.add_argument("--metal-threshold", type=float, default=d.metal_threshold)
    p.add_argument("--metal-remap", action="store_true")
    # --- source-range remapping (on by default) ------------------------------ #
    # The band is filled from each signal's measured range instead of a nominal
    # 0..1, which is what stops the specular half from wasting levels.
    p.add_argument("--no-metal-auto-range", dest="metal_auto_range",
                   action="store_false", default=d.metal_auto_range,
                   help="do not auto-fit the metal band to the measured range")
    p.add_argument("--no-spec-auto-range", dest="spec_auto_range",
                   action="store_false", default=d.spec_auto_range,
                   help="do not auto-fit the spec band to the measured range")
    p.add_argument("--metal-in-lo", type=float, default=d.metal_in_lo,
                   help="manual input range low (with --no-metal-auto-range)")
    p.add_argument("--metal-in-hi", type=float, default=d.metal_in_hi)
    p.add_argument("--spec-in-lo", type=float, default=d.spec_in_lo,
                   help="manual input range low (with --no-spec-auto-range)")
    p.add_argument("--spec-in-hi", type=float, default=d.spec_in_hi)
    p.add_argument("--trim-pct", type=float, default=d.auto_percentile,
                   dest="auto_percentile",
                   help="trim this percent of outliers off each end when measuring "
                        "the range. 0 (default) = true min/max, pure remap with no "
                        "clipping. Above 0 DOES clip the trimmed tails.")
    # default=None, not the setting: it has to be possible to tell "user asked
    # for R" apart from "user said nothing", because when they say nothing the
    # channel is read from the file name (ORM -> B, MRO -> R).
    p.add_argument("--metal-channel", default=None, choices=CHAN_CHOICES,
                   help="channel holding metal in the MRO/ORM. Default: read "
                        "from the file name, then fall back to R.")
    p.add_argument("--spec-channel", default=d.spec_channel, choices=CHAN_CHOICES)
    p.add_argument("--out-channel", default=d.out_channel, choices=("R", "G", "B"))
    p.add_argument("--invert-spec", action="store_true")
    p.add_argument("--multiply", type=float, default=d.multiply)
    p.add_argument("--offset", type=float, default=d.offset)
    p.add_argument("--gamma", type=float, default=d.gamma)
    p.add_argument("--bit-depth", type=int, choices=(8, 16), default=d.bit_depth)
    p.add_argument("--folder", metavar="DIR",
                   help="one asset folder: auto-classify the files by name and pick "
                        "the MRO/SRO/ORM, Specular, Metallic and BaseColor maps. "
                        "Prints what it chose before doing anything.")
    p.add_argument("--recursive", "-r", action="store_true",
                   help="with --folder: walk subfolders too and pack every asset "
                        "found, grouping files by asset name the same way the GUI "
                        "does. Without this, only the named folder is scanned.")
    p.add_argument("--from-basecolor", action="store_true",
                   help="with --folder: if no specular map is found, derive one from "
                        "the basecolor/diffuse luminance. This is a placeholder, not "
                        "authored reflectance - basecolor is albedo.")
    p.add_argument("--batch-dir", help="batch: folder to scan for MRO/Spec pairs")
    p.add_argument("--mro-token", default="MRO")
    p.add_argument("--spec-token", default="Spec")
    p.add_argument("--diag", action="store_true", help="print capability info and exit")
    p.add_argument("--lang", choices=("auto", "en", "zh"), default="auto",
                   help="message language. 'auto' (default) follows the OS UI "
                        "language. Machine-readable prefixes (PACK/NOTE/SKIP/"
                        "ALBEDO) are never translated, so scripts parsing this "
                        "output keep working in any language.")
    # --- metal albedo validation --------------------------------------------- #
    p.add_argument("--no-check-albedo", dest="check_albedo", action="store_false",
                   default=d.check_albedo,
                   help="skip the metal-albedo check against the reference chart")
    p.add_argument("--albedo-warn-only", action="store_true",
                   help="report albedo failures but pack anyway (default is to refuse)")
    p.add_argument("--albedo-floor", type=float, default=None,
                   metavar="LINEAR",
                   help=f"minimum allowed linear albedo for metal pixels "
                        f"(default {MIN_METAL_ALBEDO:.4f}, the darkest metal on "
                        f"the chart: {DARKEST_METAL[0]})")
    p.add_argument("--albedo-mask-threshold", type=float, default=d.albedo_mask_threshold,
                   metavar="V",
                   help="metallic value at or above which a pixel counts as metal "
                        f"(default {d.albedo_mask_threshold})")
    p.add_argument("--albedo-raw", dest="albedo_srgb", action="store_false",
                   default=d.albedo_srgb,
                   help="treat basecolor values as already linear instead of sRGB. "
                        "Physically wrong for ordinary 8-bit basecolor PNGs and much "
                        "more permissive - only use it if your basecolor really is linear.")
    p.add_argument("--list-metals", action="store_true",
                   help="print the metal albedo reference chart and exit")
    p.add_argument("--snippet", action="store_true",
                   help="print the decode snippet, including the measured range "
                        "constants the shader needs, then continue")
    return p


def run_cli(args) -> int:
    # Set the language before anything is printed, so --diag and the chart
    # listing below come out in the requested language too.
    set_lang(getattr(args, "lang", "auto"))
    if getattr(args, "list_metals", False):
        # Reference data, so it stays in the chart's own naming - only the
        # header and column titles are translated.
        print(t("Metal albedo reference chart (linear)"))
        print(t("Floor in use: {floor:.6f} linear (PS {ps}) from {ref}",
                floor=MIN_METAL_ALBEDO, ps=linear_to_ps(MIN_METAL_ALBEDO),
                ref=DARKEST_METAL[0]))
        print(f"{'name':24s} {'zh':10s} {'R':>9s} {'G':>9s} {'B':>9s} {'lum':>9s} {'PS':>4s}")
        for name, zh, r, g, b in METAL_ALBEDO:
            lum = _lum709(r, g, b)
            print(f"{name:24s} {zh:10s} {r:9.6f} {g:9.6f} {b:9.6f} "
                  f"{lum:9.6f} {linear_to_ps(lum):4d}")
        return 0
    if args.diag:
        print(f"{APP_NAME} {APP_VERSION}")
        print(f"  drag-and-drop : {'yes' if _HAVE_DND else 'NO (tkdnd missing)'}")
        print(f"  16-bit RGB    : {'yes' if SUPPORTS_16BIT else 'NO (Pillow limit) - 8-bit pipeline only'}")
        print(f"  python        : {sys.version.split()[0]}")
        return 0
    if args.bit_depth == 16 and not SUPPORTS_16BIT:
        print(t("16-bit RGB is not supported by this Pillow build; using 8-bit."))
        args.bit_depth = 8
    # Band mode: follow the shipped default (absolute studio edges) unless the
    # caller opts into linked-split by passing --split / --linked-split.
    # --manual-bands still forces absolute edges and wins over both.
    link = DEFAULT_SETTINGS.link_split
    if args.split is not None or args.linked_split:
        link = True
    if args.manual_bands:
        link = False
    split_val = DEFAULT_SETTINGS.split if args.split is None else args.split
    st = PackSettings(
        mode=args.mode, link_split=link,
        split=split_val, guard=args.guard,
        metal_lo=args.metal_lo, metal_hi=args.metal_hi,
        spec_lo=args.spec_lo, spec_hi=args.spec_hi, metal_threshold=args.metal_threshold,
        metal_remap=args.metal_remap,
        metal_channel=(args.metal_channel or DEFAULT_SETTINGS.metal_channel),
        spec_channel=args.spec_channel, out_channel=args.out_channel,
        invert_spec=args.invert_spec, multiply=args.multiply, offset=args.offset,
        gamma=args.gamma, bit_depth=args.bit_depth, backup=not args.no_backup,
        metal_auto_range=args.metal_auto_range, spec_auto_range=args.spec_auto_range,
        metal_in_lo=args.metal_in_lo, metal_in_hi=args.metal_in_hi,
        spec_in_lo=args.spec_in_lo, spec_in_hi=args.spec_in_hi,
        auto_percentile=args.auto_percentile,
        check_albedo=args.check_albedo,
        albedo_block=not args.albedo_warn_only,
        albedo_mask_threshold=args.albedo_mask_threshold,
        albedo_floor=(-1.0 if args.albedo_floor is None else args.albedo_floor),
        albedo_srgb=args.albedo_srgb,
    )
    if args.preset and os.path.isfile(args.preset):
        with open(args.preset, "r", encoding="utf-8") as f:
            d = json.load(f)
        st = replace(st, **{k: v for k, v in d.items() if k in PackSettings.__dataclass_fields__})

    # Conventions and PS-level bands are applied after the preset so an explicit
    # flag on the command line always wins.
    if args.convention:
        st = apply_convention(st, args.convention)
        print("convention: " + t(CONVENTIONS[args.convention]["label"]))

    def _parse_ps(text, what):
        try:
            lo, hi = (float(x) for x in str(text).replace(",", "-").split("-"))
        except Exception:
            raise SystemExit(t("--{what}-ps expects LO-HI in 0-255, got {got}",
                               what=what, got=repr(text)))
        if not (0 <= lo < hi <= 255):
            raise SystemExit(t("--{what}-ps needs 0 <= LO < HI <= 255, got {lo}-{hi}",
                               what=what, lo=lo, hi=hi))
        return lo, hi

    if args.metal_ps or args.spec_ps:
        r = st.resolved()
        m_lo, m_hi = (_parse_ps(args.metal_ps, "metal") if args.metal_ps
                      else (unit_to_ps(r.metal_lo), unit_to_ps(r.metal_hi)))
        s_lo, s_hi = (_parse_ps(args.spec_ps, "spec") if args.spec_ps
                      else (unit_to_ps(r.spec_lo), unit_to_ps(r.spec_hi)))
        st = replace(st, **bands_from_ps(m_lo, m_hi, s_lo, s_hi))
        print(f"bands from Photoshop levels: metal {m_lo:.0f}-{m_hi:.0f}  "
              f"spec {s_lo:.0f}-{s_hi:.0f}  -> threshold PS "
              f"{unit_to_ps(st.decode_threshold())}")

    rband = st.resolved()
    if rband.spec_hi >= rband.metal_lo:
        print("ERROR: " + t("bands overlap (spec top {s} >= metal bottom {m} in PS "
                            "levels). The decoder could not tell them apart.",
                            s=unit_to_ps(rband.spec_hi),
                            m=unit_to_ps(rband.metal_lo)))
        return 2

    # jobs entries are (mro_path, spec_path, out_path, derive_spec, asset). When
    # derive_spec is True, spec_path points at a BASECOLOR map to be greyscaled
    # rather than at an authored specular map. `asset` is set for the two
    # --folder modes; when it is an assembling asset the first three are None
    # and the MRO is BUILT rather than packed in place.
    jobs = []
    if args.folder and args.recursive:
        # Same grouping the GUI uses, so a folder that works in one works in
        # the other. One asset per job; --out is meaningless for many outputs.
        if not os.path.isdir(args.folder):
            print(t("--folder: not a directory: {path}", path=args.folder))
            return 2
        if args.out:
            print(t("--out cannot be combined with --recursive (many outputs)."))
            return 2
        assets = scan_assets(args.folder, True)
        print(f"folder: {args.folder}  (recursive)")
        n_skip = 0
        for a in assets:
            rel = os.path.relpath(a.folder, args.folder)
            where = "" if rel in (".", "") else f"{rel}{os.sep}"
            if a.assemble:
                # BUILD, not PACK: nothing is being overwritten. A build script
                # grepping PACK would otherwise think a source file changed.
                plan = assemble_outputs(a)
                print(f"  BUILD {where}{a.name}  ->  {os.path.basename(plan['mro'])}")
                jobs.append((None, None, None, False, a))
                continue
            if not a.mro:
                # The leading token stays English on purpose: SKIP / NOTE / PACK
                # are what build scripts grep for. Only the reason is localised.
                print(f"  SKIP  {where}{a.name}: " + t("no MRO map"))
                n_skip += 1
                continue
            if a.spec:
                jobs.append((a.mro, a.spec, None, False, None))
            elif a.basecolor and args.from_basecolor:
                print(f"  NOTE  {where}{a.name}: "
                      + t("no spec - deriving from basecolor"))
                jobs.append((a.mro, a.basecolor, None, True, None))
            elif a.basecolor:
                print(f"  SKIP  {where}{a.name}: "
                      + t("no spec map (pass --from-basecolor to derive one)"))
                n_skip += 1
                continue
            else:
                print(f"  SKIP  {where}{a.name}: " + t("no spec and no basecolor"))
                n_skip += 1
                continue
            print(f"  PACK  {where}{a.name}  ->  {os.path.basename(a.mro)}")
        n_build = sum(1 for j in jobs if j[4] is not None and j[4].assemble)
        print("  " + t("{n} to pack, {b} to build, {s} skipped",
                       n=len(jobs) - n_build, b=n_build, s=n_skip))
        if not jobs:
            print("ERROR: " + t("nothing packable found."))
            return 2
    elif args.folder:
        if not os.path.isdir(args.folder):
            print(t("--folder: not a directory: {path}", path=args.folder))
            return 2
        res = resolve_folder_maps(args.folder)
        print(f"folder: {args.folder}")
        for line in res["report"].splitlines():
            print(f"  {line}")
        ch = res["chosen"]
        if not ch["mro"]:
            # No packed map here. If there are separate channel maps, build one
            # instead of failing - that is the whole point of this mode.
            found = res["found"]
            cand = Asset(
                key=os.path.basename(args.folder.rstrip("\\/")).lower(),
                name=os.path.basename(args.folder.rstrip("\\/")),
                folder=args.folder,
                **{k: _pick(found[k]) for k in
                   ("mro", "spec", "metal", "basecolor", "rough", "ao", "normal", "height")})
            if not cand.assemble:
                print("ERROR: " + t("no MRO / SRO / ORM map found in that folder."))
                return 2
            cand.out_base = ue_base_name(cand.rough or cand.ao)
            plan = assemble_outputs(cand)
            print(f"  BUILD -> {os.path.basename(plan['mro'])}")
            print(assemble_report(cand))
            jobs.append((None, None, None, False, cand))
        elif ch["spec"]:
            jobs.append((ch["mro"], ch["spec"], args.out, False, None))
        elif ch["basecolor"] and args.from_basecolor:
            print("  NOTE: " + t("no specular map - deriving one from the basecolor "
                                 "luminance (placeholder, not authored reflectance)."))
            jobs.append((ch["mro"], ch["basecolor"], args.out, True, None))
        elif ch["basecolor"]:
            print("ERROR: " + t("no specular map found. A basecolor map is present - "
                                "pass --from-basecolor to derive a placeholder spec "
                                "from it."))
            return 2
        else:
            print("ERROR: " + t("no specular map and no basecolor to derive one from."))
            return 2
        if ch["metal"] and not args.metal:
            args.metal = ch["metal"]
    elif args.batch_dir:
            for mro, spec in find_pairs(args.batch_dir, args.mro_token, args.spec_token):
                if spec:
                    jobs.append((os.path.join(args.batch_dir, mro),
                                 os.path.join(args.batch_dir, spec), None, False, None))
    elif args.mro and args.spec:
        jobs.append((args.mro, args.spec, args.out, False, None))
    else:
        print(t("Need --mro and --spec, or --folder, or --batch-dir"))
        return 2

    rc = 0
    if args.sweep:
        mro_p, spec_p, _, derive, _a = jobs[0]
        if mro_p is None:
            print("ERROR: " + t("--sweep needs an existing MRO and specular map."))
            return 2
        mro_arr, _ = load_map(mro_p)
        spec_arr, _ = load_map(spec_p)
        metal_arr, _ = load_map(args.metal) if args.metal else (mro_arr, None)
        m = extract_channel(metal_arr, st.metal_channel)
        if derive:
            s, dnote = spec_from_basecolor(spec_arr, st.auto_percentile)
            print(f"spec {dnote}")
        else:
            s = extract_channel(spec_arr, st.spec_channel)
        if m.shape != s.shape:
            print(f"size mismatch {m.shape} vs {s.shape}")
            return 1
        prec = source_precision(m, s)
        print(f"metallic: {prec['metal_unique']} distinct values, "
              f"{prec['metal_binary_pct']:.1f}% pure 0/1   |   "
              f"specular: {prec['spec_unique']} distinct values")
        print()
        print("       band lv   used lv  | err in ORIGINAL map levels     |")
        print("split  m / s     m / s    | metal rms/max | spec rms/max | wrong | verdict")
        rows = sweep_split(m, s, st, 0.20, 0.90, 0.05, st.bit_depth)
        clean = []
        for r in rows:
            v, tag = verdict_of(r)
            if tag == "ok":
                clean.append(r)
            print("%.2f  %4d %4d  %4d %4d | %6.3f / %-4.1f | %6.3f / %-4.1f | %5d | %s" % (
                r["split"], r["metal_levels"], r["spec_levels"],
                r["used_metal"], r["used_spec"],
                r["metal_rmse"], r["metal_max"], r["spec_rmse"], r["spec_max"],
                r["misclassified"], v))
        if clean:
            print()
            print(f"clean from split {clean[0]['split']:.2f} to {clean[-1]['split']:.2f}; "
                  f"0.50 (even split) is a safe default")
            best = min(rows, key=lambda r: max(r["metal_max"], r["spec_max"]))
            print(f"balanced (lowest worst-case of the two): split {best['split']:.2f}")
            # A band far larger than the values it holds is range being wasted.
            # Raising the split shrinks the metal band and grows the spec band.
            need_m = max(r["used_metal"] for r in rows)
            spec_sat = [r for r in clean if r["used_spec"] >= max(x["used_spec"] for x in rows)]
            room = [r for r in clean if r["metal_levels"] >= need_m]
            if room and spec_sat:
                print(f"note: metallic only occupies {need_m} distinct levels in its zone, "
                      f"so the metal band has room to spare. Raising the split gives that "
                      f"range to specular; specular stops gaining at split "
                      f"{spec_sat[0]['split']:.2f} and metal still has "
                      f"{room[-1]['metal_levels']} levels at split {room[-1]['split']:.2f}.")
        return 0

    for mro_p, spec_p, out_p, derive, asset in jobs:
        try:
            if asset is not None and asset.assemble:
                # ---- build a new MRO from separate channel maps ---------- #
                # One write path, shared with the GUI: assemble_asset does the
                # gate, the backup, the write and the sidecar.
                print(assemble_report(asset))
                try:
                    res = assemble_asset(asset, st, dry=args.dry_run)
                except AlbedoError as e:
                    for line in albedo_report(e.res).splitlines():
                        print(f"  ALBEDO {line}")
                    print(f"  ALBEDO BLOCKED: not building "
                          f"{os.path.basename(assemble_outputs(asset)['mro'])}  "
                          f"(build anyway: --albedo-warn-only)")
                    rc = 1
                    continue
                s = res["stats"]
                alb = res["albedo"]
                if alb:
                    for line in albedo_report(alb).splitlines():
                        print(f"  ALBEDO {line}")
                print(f"{os.path.basename(res['path'])}: "
                      f"{res['size'][0]}x{res['size'][1]}  "
                      f"metal {s['metal_pct']:.1f}%  clipped {s['clipped_pct']:.2f}%")
                for note in res["resized"]:
                    print(f"  SIZE {note}")
                if res["defaults"]:
                    print("  " + t("no source map for {ch} - used the default",
                                   ch=", ".join(res["defaults"])))
                if args.snippet:
                    print()
                    print(shader_snippet(res["st"], res["ranges"]))
                if args.dry_run:
                    print("  " + t("(dry run - nothing written)"))
                    continue
                print(f"  wrote {res['path']}")
                for nm, what in res["copies"].items():
                    print(f"  wrote {nm}  ({what})")
                continue
            mro_arr, mro_info = load_map(mro_p)
            spec_arr, _ = load_map(spec_p)
            resized_notes = []
            # Resample to the MRO rather than refusing. Reported, because a
            # mismatch is worth noticing - it can mean the wrong file paired in.
            spec_arr, was = match_size(spec_arr, mro_arr.shape)
            if was:
                print(f"  SIZE {os.path.basename(spec_p)}: resampled "
                      f"{was[0]}x{was[1]} -> {mro_arr.shape[1]}x{mro_arr.shape[0]} "
                      f"to match the MRO")
                resized_notes.append(f"spec {was[0]}x{was[1]} -> "
                                     f"{mro_arr.shape[1]}x{mro_arr.shape[0]}")
            metal_arr, _ = load_map(args.metal) if args.metal else (mro_arr, None)
            if args.metal:
                metal_arr, was = match_size(metal_arr, mro_arr.shape)
                if was:
                    print(f"  SIZE {os.path.basename(args.metal)}: resampled "
                          f"{was[0]}x{was[1]} -> {mro_arr.shape[1]}x{mro_arr.shape[0]} "
                          f"to match the MRO")
                    resized_notes.append(f"metallic {was[0]}x{was[1]} -> "
                                         f"{mro_arr.shape[1]}x{mro_arr.shape[0]}")
            # Per asset, because a batch can mix conventions: an ORM file holds
            # metal in B while an MRO file holds it in R, and reading the wrong
            # one packs occlusion as metal. Only when the user did not ask for
            # a channel explicitly - an explicit flag always wins.
            if args.metal_channel is None and not args.metal:
                hint = metal_channel_hint(mro_p)
                if hint and hint != st.metal_channel:
                    st.metal_channel = hint
                    print(f"  CHANNEL {os.path.basename(mro_p)}: metallic "
                          f"source set to {hint} (read from the file name)")
            m = extract_channel(metal_arr, st.metal_channel)
            derive_note = ""
            if derive:
                s, derive_note = spec_from_basecolor(spec_arr, st.auto_percentile)
            else:
                s = extract_channel(spec_arr, st.spec_channel)
            out, stats = pack_channel(m, s, st)
            rt = roundtrip_error(m, s, st, st.bit_depth)
            rr = st.resolved()
            mi = stats.get("metal_in", (0.0, 1.0))
            si = stats.get("spec_in", (0.0, 1.0))
            pm_lo, pm_hi, ps_lo, ps_hi = st.bands_ps()
            print(f"{os.path.basename(mro_p)}: metal {rr.metal_lo:g}-{rr.metal_hi:g} "
                  f"spec {rr.spec_lo:g}-{rr.spec_hi:g} thr {st.decode_threshold():.4f}")
            print(f"  PS levels: metal {pm_lo}-{pm_hi} ({stats['levels_metal']} used of "
                  f"{st.band_levels(8)[0]})   spec {ps_lo}-{ps_hi} "
                  f"({stats['levels_spec']} used of {st.band_levels(8)[1]})   "
                  f"threshold {unit_to_ps(st.decode_threshold())}")
            print(f"  src range: metal {mi[0]:.4f}-{mi[1]:.4f}"
                  f"{' auto' if st.metal_auto_range else ''}  "
                  f"spec {si[0]:.4f}-{si[1]:.4f}"
                  f"{' auto' if st.spec_auto_range else ''}   "
                  f"levels kept metal {stats.get('levels_metal', 0)} "
                  f"spec {stats.get('levels_spec', 0)}")
            print(f"  range {stats['min']:.4f}-{stats['max']:.4f} levels {stats['levels_8bit']} "
                  f"metal {stats['metal_pct']:.1f}% clipped {stats['clipped_pct']:.2f}%")
            print(f"  decode err: metal {rt['metal_rmse']:.3f}rms/{rt['metal_max']:.1f}max lv  "
                  f"spec {rt['spec_rmse']:.3f}rms/{rt['spec_max']:.1f}max lv  "
                  f"wrong band {rt['misclassified']} px")
            for tag, cap, used in (("metal", st.band_levels(8)[0], stats.get("src_levels_metal")),
                                   ("spec", st.band_levels(8)[1], stats.get("src_levels_spec"))):
                if used and cap and used > cap:
                    print(f"  NOTE: {tag} band holds {cap} levels but the source has "
                          f"{used} distinct values ({used / cap:.1f}x compression)")
            if derive_note:
                print(f"  SPEC IS DERIVED: {derive_note} "
                      f"(from {os.path.basename(spec_p)}) - placeholder, not authored")
            # --- metal albedo gate ---------------------------------------- #
            # Needs a real basecolor. When the spec half was derived FROM the
            # basecolor, that same file is the basecolor, so the check still
            # applies; otherwise look for one next to the MRO.
            alb = None
            if st.check_albedo:
                bc_path = None
                if derive:
                    bc_path = spec_p
                elif args.folder:
                    bc_path = resolve_folder_maps(os.path.dirname(
                        os.path.abspath(mro_p)) or ".")["chosen"].get("basecolor")
                bc_arr = load_map(bc_path)[0] if bc_path else None
                if bc_arr is not None:
                    # Match the metal mask, or the check reports "size mismatch"
                    # and tests nothing.
                    bc_arr, _ = match_size(bc_arr, m.shape)
                # Same rule as every other path: MRO.R is a valid mask only
                # until it has been packed once.
                try:
                    if not args.metal and previously_packed(mro_p):
                        alb = albedo_gate(st, None, bc_arr, mask_source="")
                        alb["reason"] = ("MRO already packed - pass --metal to "
                                         "re-check")
                    else:
                        alb = albedo_gate(
                            st, m, bc_arr,
                            mask_source=(os.path.basename(args.metal)
                                         if args.metal else f"MRO.{st.metal_channel}"))
                except AlbedoError as e:
                    # The gate raises on a blocking failure; here that has to
                    # become the standard BLOCKED report rather than an
                    # unhandled trace, or the ALBEDO token is lost from the log.
                    alb = e.res
                for line in albedo_report(alb).splitlines():
                    print(f"  ALBEDO {line}")
                if not alb["ok"]:
                    if st.albedo_block:
                        # Refuse this job but keep going with the rest, so a
                        # batch reports every bad asset in one run.
                        # Name the way out in the same line. A refusal with no
                        # stated override reads as a wall, and the user's next
                        # move becomes switching the check off entirely.
                        print(f"  ALBEDO BLOCKED: not writing "
                              f"{os.path.basename(mro_p)}  "
                              f"(pack anyway: --albedo-warn-only)")
                        rc = 1
                        continue
                    print("  ALBEDO WARN: packing anyway (--albedo-warn-only)")
            if args.snippet:
                print()
                print(shader_snippet(st, (mi, si)))
            if args.dry_run:
                continue
            dest = out_p or mro_p
            img = compose_output(mro_arr, out, st, st.bit_depth)
            if dest == mro_p and st.backup:
                b = make_backup(mro_p, st.keep_backups)
                print(f"  backup -> {os.path.basename(b)}")
            atomic_write(img, dest, mro_info.get("dpi"))
            print(f"  wrote {dest}")
            # Stamp the decode constants next to the file. With auto range on,
            # the settings alone are not enough to decode it later.
            try:
                folder = os.path.dirname(os.path.abspath(dest)) or "."
                log = read_backup_log(folder)
                rec = log.get(os.path.basename(dest), {})
                rec["decode"] = decode_record(st, (mi, si))
                rec["written"] = datetime.now().isoformat(timespec="seconds")
                stamp_albedo(rec, alb)
                if resized_notes:
                    rec["resized"] = resized_notes
                else:
                    rec.pop("resized", None)
                if derive_note:
                    rec["spec_source"] = {
                        "derived_from_basecolor": True,
                        "file": os.path.basename(spec_p),
                        "method": derive_note,
                        "warning": "Placeholder: basecolor is albedo, not reflectance. "
                                   "Replace with an authored specular map.",
                    }
                else:
                    rec.pop("spec_source", None)
                log[os.path.basename(dest)] = rec
                write_backup_log(folder, log)
            except Exception as e:
                print(f"  (could not update {LOG_NAME}: {e})")
        except Exception as e:
            print(f"{mro_p}: FAILED {e}")
            rc = 1
    return rc


def main():
    if len(sys.argv) > 1:
        args = build_parser().parse_args()
        if (args.mro or args.spec or args.folder or args.batch_dir
                or args.diag or args.list_metals):
            sys.exit(run_cli(args))
    root = TkinterDnD.Tk() if _HAVE_DND else tk.Tk()
    try:
        from ctypes import windll
        windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    # The GUI's own language comes from its saved preference, which defaults to
    # "auto" = follow the OS. A --lang on the command line overrides it for
    # this run without overwriting what the user picked in the UI.
    try:
        pref = load_ui_prefs().get("lang", "auto")
        if len(sys.argv) > 1 and getattr(args, "lang", "auto") != "auto":
            pref = args.lang
        set_lang(pref)
    except Exception:
        pass
    app = App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
