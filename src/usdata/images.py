"""Image loading and hashing. Pixel data is normalised to 2-D uint8 for checks and storage."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image

from . import phi

COLOR_TOLERANCE = 24  # channel spread above this counts as a coloured pixel


@dataclass
class Loaded:
    pixels: np.ndarray  # 2-D uint8
    channels: int = 1
    frames: int = 1
    modality: str | None = None
    identifier_tags: list[str] = field(default_factory=list)
    dicom_patient_id: str | None = None
    color_fraction: float = 0.0  # share of pixels whose colour channels differ (coloured overlays)
    border_fraction: float = 0.0  # share of the frame removed as black border
    mask: np.ndarray | None = None  # lesion mask (bool), same grid as pixels


def to_uint8(arr: np.ndarray) -> np.ndarray:
    """Scale any numeric 2-D array to 0-255 (min-max); flat arrays become all zeros."""
    if arr.dtype == np.uint8:
        return arr
    a = arr.astype(np.float64)
    lo, hi = float(a.min()), float(a.max())
    if hi <= lo:
        return np.zeros(a.shape, dtype=np.uint8)
    return np.round((a - lo) / (hi - lo) * 255).astype(np.uint8)


def from_array(arr: np.ndarray) -> Loaded:
    """Wrap an in-memory image array (H, W) or (H, W, C)."""
    arr = np.asarray(arr)
    if arr.ndim == 2:
        return Loaded(pixels=to_uint8(arr), channels=1)
    if arr.ndim == 3:
        channels = arr.shape[-1]
        gray = arr.mean(axis=-1) if channels > 1 else arr[..., 0]
        return Loaded(pixels=to_uint8(gray), channels=channels)
    raise ValueError(f"unsupported array shape {arr.shape}")


def load_file(path: str | Path) -> Loaded:
    p = Path(path)
    if p.suffix.lower() == ".dcm":
        return _load_dicom(p)
    with Image.open(p) as img:
        img.load()
        channels = len(img.getbands())
        gray = img.convert("L")
        color_fraction = 0.0
        if channels >= 3:
            rgb = np.asarray(img.convert("RGB"), dtype=np.int16)
            color_fraction = float(np.mean((rgb.max(axis=2) - rgb.min(axis=2)) > COLOR_TOLERANCE))
    return Loaded(
        pixels=np.asarray(gray, dtype=np.uint8), channels=channels, color_fraction=color_fraction
    )


def load_mask(path: str | Path) -> np.ndarray:
    """Load a binary lesion mask (any non-zero pixel is foreground)."""
    with Image.open(path) as img:
        img.load()
        return np.asarray(img.convert("L")) > 0


def trim_black_borders(
    pixels: np.ndarray, threshold: int = 8
) -> tuple[np.ndarray, tuple[int, int, int, int]]:
    """Remove outer rows/columns whose brightest pixel is <= threshold.

    Returns (trimmed, (top, bottom, left, right)) as slice bounds into the input. A fully dark
    image is returned unchanged so that the flat-image rule can report it.
    """
    bright = pixels > threshold
    rows, cols = np.where(bright.any(axis=1))[0], np.where(bright.any(axis=0))[0]
    if rows.size == 0 or cols.size == 0:
        return pixels, (0, pixels.shape[0], 0, pixels.shape[1])
    top, bottom, left, right = rows[0], rows[-1] + 1, cols[0], cols[-1] + 1
    return pixels[top:bottom, left:right], (int(top), int(bottom), int(left), int(right))


def _load_dicom(path: Path) -> Loaded:
    import pydicom

    ds = pydicom.dcmread(str(path))
    arr = ds.pixel_array
    frames = 1
    samples = int(getattr(ds, "SamplesPerPixel", 1))
    if samples == 1 and arr.ndim == 3 or samples > 1 and arr.ndim == 4:  # multi-frame cine loop: use the middle frame
        frames = arr.shape[0]
        arr = arr[frames // 2]
    loaded = from_array(arr)
    loaded.frames = frames
    loaded.channels = samples
    loaded.modality = str(getattr(ds, "Modality", "")) or None
    loaded.identifier_tags = phi.find_identifiers(ds)
    pid = getattr(ds, "PatientID", None)
    loaded.dicom_patient_id = str(pid) if pid else None
    return loaded


def image_id(pixels: np.ndarray) -> str:
    """Content address: SHA-256 over shape and pixel bytes."""
    h = hashlib.sha256()
    h.update(f"{pixels.shape[0]}x{pixels.shape[1]}:".encode())
    h.update(np.ascontiguousarray(pixels).tobytes())
    return h.hexdigest()


def dhash(pixels: np.ndarray) -> int:
    """64-bit difference hash; small Hamming distance means near-duplicate images."""
    small = Image.fromarray(pixels).resize((9, 8), Image.LANCZOS)
    a = np.asarray(small, dtype=np.int16)
    bits = (a[:, 1:] > a[:, :-1]).flatten()
    value = 0
    for b in bits:
        value = (value << 1) | int(b)
    return value


def hamming(a: int, b: int) -> int:
    return (a ^ b).bit_count()


def save_png(pixels: np.ndarray, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(pixels).save(path, format="PNG")
