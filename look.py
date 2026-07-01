"""
The Sony -> Canon "look": a tunable set of adjustments, and the code that
applies them to a developed image. `bake.py` uses this to bake the look into a
linear DNG.

TUNE THE LOOK by editing `look.toml` next to this file -- no Python needed.
Every value there maps to a field below. Missing files/keys fall back to the
defaults in `CanonLook`. It's a chart-free approximation of Canon's tendencies
(warmer skin, softer highlights, tamed olive-greens and punchy blues), not a
measured match; for accuracy, profile both bodies from a ColorChecker (README).
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np


@dataclass
class CanonLook:
    # --- Basic tone: Canon's gentle contrast + soft highlight roll-off --------
    contrast: int = 6
    highlights: int = -18
    shadows: int = 12
    whites: int = -6
    blacks: int = 4
    vibrance: int = 6

    # --- HSL: the skin-tone + colour-character work ---------------------------
    # Positive Hue shifts each band clockwise on the LrC HSL wheel.
    hsl: dict = field(default_factory=lambda: {
        "HueAdjustmentRed": 3,
        "HueAdjustmentOrange": -4,      # oranges toward red = warmer skin
        "SaturationAdjustmentOrange": 4,
        "LuminanceAdjustmentOrange": 4,
        "HueAdjustmentYellow": -6,      # Sony yellows lean green; pull toward orange
        "SaturationAdjustmentYellow": -4,
        "HueAdjustmentGreen": 12,       # tame Sony's olive/yellow-green foliage
        "SaturationAdjustmentGreen": -12,
        "HueAdjustmentAqua": 5,
        "SaturationAdjustmentAqua": -6,
        "SaturationAdjustmentBlue": -8,  # calm Sony's punchy blues
        "LuminanceAdjustmentBlue": -3,
    })

    # --- Warm tint in the highlights (Canon's warm highlight feel) ------------
    highlight_warmth: float = 6.0                      # amount; 0 = off
    highlight_tint: list = field(default_factory=lambda: [1.0, 0.72, 0.42])  # RGB direction


# --- config loading ---------------------------------------------------------
_BANDS_CAP = {"red": "Red", "orange": "Orange", "yellow": "Yellow", "green": "Green",
              "aqua": "Aqua", "blue": "Blue", "purple": "Purple", "magenta": "Magenta"}


def load_look(path: str | None = None) -> CanonLook:
    """Build a CanonLook from look.toml (next to this file), else defaults."""
    lk = CanonLook()
    toml_path = Path(path) if path else Path(__file__).with_name("look.toml")
    if not toml_path.exists():
        return lk
    with open(toml_path, "rb") as f:
        cfg = tomllib.load(f)

    tone = cfg.get("tone", {})
    for k in ("contrast", "highlights", "shadows", "whites", "blacks", "vibrance"):
        if k in tone:
            setattr(lk, k, tone[k])

    hsl = cfg.get("hsl", {})
    for kind, prefix in (("hue", "HueAdjustment"),
                         ("saturation", "SaturationAdjustment"),
                         ("luminance", "LuminanceAdjustment")):
        for band, val in hsl.get(kind, {}).items():
            cap = _BANDS_CAP.get(band.lower())
            if cap:
                lk.hsl[f"{prefix}{cap}"] = val

    tint = cfg.get("highlight_tint", {})
    if "warmth" in tint:
        lk.highlight_warmth = tint["warmth"]
    if "color" in tint:
        lk.highlight_tint = list(tint["color"])
    return lk


CANON_LOOK = load_look()


# --- vectorised RGB <-> HSV (all channels 0..1, hue in 0..1) -----------------
def rgb_to_hsv(rgb: np.ndarray) -> np.ndarray:
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    mx = rgb.max(-1)
    mn = rgb.min(-1)
    d = mx - mn
    h = np.zeros_like(mx)
    nz = d > 1e-12
    idx = (mx == r) & nz
    h[idx] = ((g[idx] - b[idx]) / d[idx]) % 6
    idx = (mx == g) & nz
    h[idx] = (b[idx] - r[idx]) / d[idx] + 2
    idx = (mx == b) & nz
    h[idx] = (r[idx] - g[idx]) / d[idx] + 4
    h /= 6.0
    s = np.where(mx > 1e-12, d / np.maximum(mx, 1e-12), 0.0)
    return np.stack([h, s, mx], -1)


def hsv_to_rgb(hsv: np.ndarray) -> np.ndarray:
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    h6 = h * 6
    # int16 sextant keeps the arithmetic in float32 (int64 would upcast to f64).
    i = np.floor(h6).astype(np.int16)
    f = h6 - i
    p = v * (1 - s)
    q = v * (1 - f * s)
    t = v * (1 - (1 - f) * s)
    i = i % 6
    r = np.select([i == 0, i == 1, i == 2, i == 3, i == 4, i == 5], [v, q, p, p, t, v])
    g = np.select([i == 0, i == 1, i == 2, i == 3, i == 4, i == 5], [t, v, v, q, p, p])
    b = np.select([i == 0, i == 1, i == 2, i == 3, i == 4, i == 5], [p, p, t, v, v, q])
    return np.clip(np.stack([r, g, b], -1), 0, 1)


# Lightroom HSL band centres, in hue degrees.
_BANDS = {
    "Red": 0, "Orange": 30, "Yellow": 60, "Green": 120,
    "Aqua": 180, "Blue": 240, "Purple": 280, "Magenta": 320,
}


_LUT_BINS = 3600  # 0.1-degree hue resolution — visually exact, tiny to build


def _hsl_luts(lk: CanonLook):
    """
    Per-pixel HSL adjustment depends only on hue, so precompute hue_shift /
    sat_mul / val_add over a fine hue axis once, then gather per pixel. This
    replaces 8 full-image Gaussians (the old hot path) with a cheap table.
    Only bands with a non-zero adjustment contribute.
    """
    axis = np.linspace(0.0, 360.0, _LUT_BINS, endpoint=False, dtype=np.float32)
    hue_shift = np.zeros(_LUT_BINS, np.float32)
    sat_mul = np.ones(_LUT_BINS, np.float32)
    val_add = np.zeros(_LUT_BINS, np.float32)
    for band, c in _BANDS.items():
        hs = lk.hsl.get(f"HueAdjustment{band}", 0) / 100.0 * 30.0
        ss = lk.hsl.get(f"SaturationAdjustment{band}", 0) / 100.0
        ls = lk.hsl.get(f"LuminanceAdjustment{band}", 0) / 100.0
        if hs == 0 and ss == 0 and ls == 0:
            continue
        d = np.abs((axis - c + 180) % 360 - 180)
        wb = np.exp(-(d ** 2) / (2 * 30.0 ** 2)).astype(np.float32)
        hue_shift += wb * hs
        sat_mul *= (1 + wb * ss)
        val_add += wb * ls * 0.3
    return hue_shift, sat_mul, val_add


def _apply_tone(rgb: np.ndarray, lk: CanonLook) -> np.ndarray:
    """Contrast (pivot S-curve) + highlight/shadow/white/black roll via masks."""
    x = rgb.copy()
    c = lk.contrast / 100.0
    x = np.clip((x - 0.5) * (1 + 0.6 * c) + 0.5, 0, 1)
    lum = (0.2126 * x[..., 0] + 0.7152 * x[..., 1] + 0.0722 * x[..., 2])[..., None]
    hi = np.clip((lum - 0.5) / 0.5, 0, 1) ** 1.5     # highlight mask
    sh = np.clip((0.5 - lum) / 0.5, 0, 1) ** 1.5     # shadow mask
    x += hi * (lk.highlights / 100.0) * 0.35
    x += sh * (lk.shadows / 100.0) * 0.35
    x += (lum ** 3) * (lk.whites / 100.0) * 0.2
    x += ((1 - lum) ** 3) * (lk.blacks / 100.0) * 0.2
    return np.clip(x, 0, 1)


def apply_look(rgb: np.ndarray, lk: CanonLook = CANON_LOOK) -> np.ndarray:
    """rgb float 0..1 (display sRGB) -> looked rgb float 0..1."""
    x = _apply_tone(rgb, lk)

    hsv = rgb_to_hsv(x)
    hue_deg = hsv[..., 0] * 360.0

    # HSL per band via a hue lookup table (hue slider ~+/-30deg at +/-100,
    # sat slider scales 0..2x). Gather the precomputed adjustment per pixel.
    lut_hs, lut_sm, lut_va = _hsl_luts(lk)
    bin_idx = (hue_deg * (_LUT_BINS / 360.0)).astype(np.int32)
    np.clip(bin_idx, 0, _LUT_BINS - 1, out=bin_idx)
    hue_shift = lut_hs[bin_idx]
    sat_mul = lut_sm[bin_idx]
    val_add = lut_va[bin_idx]

    hsv[..., 0] = ((hue_deg + hue_shift) % 360) / 360.0
    hsv[..., 1] = np.clip(hsv[..., 1] * sat_mul, 0, 1)
    hsv[..., 2] = np.clip(hsv[..., 2] + val_add, 0, 1)

    # vibrance: boost low-sat pixels more
    vib = lk.vibrance / 100.0
    hsv[..., 1] = np.clip(hsv[..., 1] * (1 + vib * (1 - hsv[..., 1])), 0, 1)

    x = hsv_to_rgb(hsv)

    # warm tint in the highlights
    lum = (0.2126 * x[..., 0] + 0.7152 * x[..., 1] + 0.0722 * x[..., 2])[..., None]
    hi = np.clip((lum - 0.5) / 0.5, 0, 1)
    warm = np.asarray(lk.highlight_tint, dtype=float)
    x += hi * (lk.highlight_warmth / 100.0) * 0.15 * (warm - 0.5)
    return np.clip(x, 0, 1)
