"""
Bake the Sony->Canon look into a single self-contained 16-bit **linear DNG**
per raw. The DNG is a raw container carrying the look, so it opens in Lightroom
already Canon-styled -- no preset -- and stays editable.

The DNG embeds a "transony Linear" profile with an identity tone curve and an
unknown camera identity, so Lightroom renders it pass-through instead of
stacking its own default tone curve on top of the baked look. (Validated: the
DNG matches a straight render of the baked pixels.)

The look itself is the tunable definition in look.py, applied by look.apply_look.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

import look as look_mod

# sRGB (D65) primaries -> XYZ. The baked pixels live in linear sRGB, so this
# lets the DNG tell Lightroom how to interpret them colour-accurately.
_SRGB_TO_XYZ = np.array([
    [0.4124564, 0.3575761, 0.1804375],
    [0.2126729, 0.7151522, 0.0721750],
    [0.0193339, 0.1191920, 0.9503041],
])


def _srgb_to_linear(x: np.ndarray) -> np.ndarray:
    a = 0.055
    return np.where(x <= 0.04045, x / 12.92, ((x + a) / (1 + a)) ** 2.4)


def develop_looked(raw_path: str) -> np.ndarray:
    """Develop the raw to display sRGB (0..1) with the Canon look applied."""
    import rawpy
    with rawpy.imread(raw_path) as raw:
        rgb16 = raw.postprocess(use_camera_wb=True, output_bps=16, no_auto_bright=False)
    base = rgb16.astype(np.float32) / 65535.0
    return look_mod.apply_look(base, look_mod.CANON_LOOK)


def write_linear_dng(looked_srgb: np.ndarray, out_path: str, model: str = "transony Sony2Canon") -> str:
    """
    Write a 16-bit linear DNG carrying the baked look. Stored in linear sRGB
    light with a colour matrix so Lightroom interprets the colour correctly.
    """
    from pidng.core import DNGBASE, DNGTags, Tag
    from pidng.defs import PhotometricInterpretation, CalibrationIlluminant

    PROFILE_NAME = "transony Linear"

    # linear-light data is what a "linear" DNG is meant to hold
    linear = _srgb_to_linear(np.clip(looked_srgb, 0, 1))
    data = (linear * 65535 + 0.5).astype(np.uint16)
    h, w = data.shape[:2]

    # ColorMatrix1 maps XYZ(D65) -> camera-native (== linear sRGB here)
    color_matrix = np.linalg.inv(_SRGB_TO_XYZ)

    def _rat(mat, den=10000):
        # pidng wants Srational as a list of [numerator, denominator] pairs
        return [[int(round(float(v) * den)), den] for v in mat.flatten()]

    t = DNGTags()
    t.set(Tag.ImageWidth, w)
    t.set(Tag.ImageLength, h)
    t.set(Tag.BitsPerSample, [16, 16, 16])
    t.set(Tag.SamplesPerPixel, 3)
    t.set(Tag.PhotometricInterpretation, PhotometricInterpretation.Linear_Raw)
    t.set(Tag.PlanarConfiguration, 1)
    t.set(Tag.Orientation, 1)
    t.set(Tag.BlackLevel, [0])
    t.set(Tag.WhiteLevel, [65535])
    t.set(Tag.ColorMatrix1, _rat(color_matrix))
    t.set(Tag.CalibrationIlluminant1, CalibrationIlluminant.D65)
    t.set(Tag.AsShotNeutral, [[1, 1], [1, 1], [1, 1]])
    t.set(Tag.BaselineExposure, [[0, 1]])
    t.set(Tag.Make, "transony")
    t.set(Tag.Model, model)
    # Unknown camera identity -> Lightroom can't reach for a built-in Adobe
    # profile and must use the embedded one below.
    t.set(Tag.UniqueCameraModel, model)

    # The crux: an embedded profile with a LINEAR (identity) tone curve, so
    # Lightroom's default rendering is pass-through and does NOT stack its own
    # brightening tone curve on top of the already-baked look.
    t.set(Tag.ProfileName, PROFILE_NAME)
    t.set(Tag.ProfileToneCurve, [0.0, 0.0, 1.0, 1.0])
    t.set(Tag.ProfileEmbedPolicy, [0])   # 0 = allow copying, no restrictions
    t.set(Tag.DefaultBlackRender, [1])   # 1 = None (don't auto-adjust blacks)

    dng = DNGBASE()
    dng.options(t, path="")
    out = Path(out_path)
    dng.filter = None
    dng.convert(data, filename=str(out.with_suffix("")))
    return str(out.with_suffix(".dng"))


def bake_file(raw_path: str, out_dir: str) -> str:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    stem = Path(raw_path).stem
    looked = develop_looked(raw_path)
    return write_linear_dng(looked, str(out / f"{stem}.dng"))
