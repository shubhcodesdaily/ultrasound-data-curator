"""Ultrasound-specific image QC: field of view, burned-in text, sharpness and contrast.

All measurements are heuristics on pixel data. They are meant to surface images a human should
look at, not to make clinical judgements. Thresholds are configurable and dataset dependent.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import ndimage

TEXT_BRIGHT = 235  # on-screen text is rendered near white
TEXT_MIN_HEIGHT, TEXT_MAX_HEIGHT = 5, 28
TEXT_MAX_WIDTH = 28


@dataclass
class Metrics:
    fov_fraction: float
    mean_intensity: float
    contrast: float
    sharpness: float
    text_components: int


def field_of_view(pixels: np.ndarray, threshold: int = 10) -> np.ndarray:
    """Boolean mask of the imaged region: largest bright blob, holes filled.

    Uses a smoothed threshold so speckle inside the sector does not fragment it, then keeps the
    largest connected component. Dark lesions inside the tissue are filled back in.
    """
    smooth = ndimage.uniform_filter(pixels.astype(np.float32), size=5) > threshold
    smooth = ndimage.binary_opening(smooth, iterations=2)
    labels, n = ndimage.label(smooth)
    if n == 0:
        return np.zeros(pixels.shape, dtype=bool)
    sizes = ndimage.sum(smooth, labels, index=np.arange(1, n + 1))
    largest = labels == (int(np.argmax(sizes)) + 1)
    return ndimage.binary_fill_holes(largest)


def count_text_like_components(pixels: np.ndarray) -> int:
    """Size of the largest row of glyph-sized bright components (a proxy for on-screen text).

    Counts near-white connected components of character size that sit on the same text line and
    are spaced like characters. Real tissue seldom forms such rows. This is not OCR.
    """
    bright = pixels >= TEXT_BRIGHT
    if not bright.any():
        return 0
    bright = ndimage.binary_dilation(bright, structure=np.ones((3, 3)))  # join thin strokes
    labels, n = ndimage.label(bright, structure=np.ones((3, 3)))
    boxes = ndimage.find_objects(labels)
    areas = ndimage.sum(bright, labels, index=np.arange(1, n + 1))
    glyphs = []
    for box, area in zip(boxes, areas, strict=True):
        h = box[0].stop - box[0].start
        w = box[1].stop - box[1].start
        fill = area / (h * w)
        if (TEXT_MIN_HEIGHT <= h <= TEXT_MAX_HEIGHT and 1 <= w <= TEXT_MAX_WIDTH
                and area >= 12 and 0.15 <= fill <= 0.9):
            glyphs.append((box[0].start + h / 2.0, box[1].start, box[1].stop, h))
    best = 0
    for cy, _, _, h in glyphs:
        line = sorted(
            (g for g in glyphs if abs(g[0] - cy) <= 3 and abs(g[3] - h) <= 5), key=lambda g: g[1]
        )
        if len(line) <= best:
            continue
        gaps = [b[1] - a[2] for a, b in zip(line, line[1:], strict=False)]
        median_h = float(np.median([g[3] for g in line]))
        spaced = sum(1 for g in gaps if g <= 2.5 * median_h)
        if gaps and spaced / len(gaps) >= 0.7:
            best = len(line)
    return best


def measure(pixels: np.ndarray, fov_threshold: int = 10) -> Metrics:
    """Compute QC metrics on a 2-D uint8 image."""
    fov = field_of_view(pixels, fov_threshold)
    area = float(fov.sum())
    fov_fraction = area / pixels.size
    if area < 25:
        inner = np.ones(pixels.shape, dtype=bool)
    else:
        inner = ndimage.binary_erosion(fov, iterations=3)
        if inner.sum() < 25:
            inner = fov
    values = pixels[inner].astype(np.float64)
    lap = ndimage.laplace(pixels.astype(np.float64))
    return Metrics(
        fov_fraction=round(fov_fraction, 4),
        mean_intensity=round(float(values.mean()), 3),
        contrast=round(float(values.std()), 3),
        sharpness=round(float(lap[inner].var()), 3),
        text_components=count_text_like_components(pixels),
    )


def robust_outliers(values: dict[str, float], z_limit: float, log: bool = False) -> dict[str, float]:
    """Return {id: robust z} for ids whose |z| exceeds z_limit (median/MAD based).

    Returns an empty dict when there are fewer than 20 values or the spread is zero, because a
    population statistic is meaningless on tiny or constant data.
    """
    if len(values) < 20:
        return {}
    ids = list(values)
    x = np.array([values[i] for i in ids], dtype=np.float64)
    if log:
        x = np.log1p(np.maximum(x, 0))
    med = np.median(x)
    mad = np.median(np.abs(x - med))
    if mad == 0:
        return {}
    z = 0.6745 * (x - med) / mad
    return {i: float(v) for i, v in zip(ids, z, strict=True) if abs(v) > z_limit}


def distribution(values: list[float]) -> dict[str, float]:
    a = np.asarray(values, dtype=np.float64)
    if a.size == 0:
        return {}
    return {
        "min": float(a.min()), "p5": float(np.percentile(a, 5)), "median": float(np.median(a)),
        "p95": float(np.percentile(a, 95)), "max": float(a.max()),
    }
