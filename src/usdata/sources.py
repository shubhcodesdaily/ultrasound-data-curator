"""Source adapters. Each yields SourceRecord objects plus hashes of the input files."""

from __future__ import annotations

import csv
import hashlib
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import images


class SourceError(RuntimeError):
    pass


@dataclass
class SourceRecord:
    source_key: str
    label_raw: object
    source_split: str | None
    patient_id: str | None
    loader: Callable[[], images.Loaded]
    mask_loader: Callable[[], np.ndarray] | None = None  # lesion mask, if the dataset has masks


def file_digest(path: Path, algo: str = "sha256") -> str:
    h = hashlib.new(algo)
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _record_file(path: Path) -> dict:
    return {"uri": path.name, "sha256": file_digest(path), "bytes": path.stat().st_size}


def open_source(cfg: dict) -> tuple[list[SourceRecord], list[dict]]:
    src = cfg["source"]
    path = Path(str(src["path"])).expanduser()
    if src["type"] == "npz_mnist":
        return _npz_mnist(path, src)
    if src["type"] == "folder":
        return _folder(path)
    if src["type"] == "busi":
        return _busi(path)
    raise SourceError(f"unknown source type {src['type']}")


def _npz_mnist(path: Path, src: dict) -> tuple[list[SourceRecord], list[dict]]:
    """Read a MedMNIST-format .npz directly (no torch/medmnist import needed)."""
    if not path.is_file():
        raise SourceError(f"input file not found: {path}")
    expected = (src.get("expected_md5") or "").strip().lower()
    if expected:
        actual = file_digest(path, "md5")
        if actual != expected:
            raise SourceError(f"MD5 mismatch for {path.name}: expected {expected}, got {actual}")
    data = np.load(path)
    records: list[SourceRecord] = []
    for split in ("train", "val", "test"):
        imgs, labs = data[f"{split}_images"], data[f"{split}_labels"]
        if len(imgs) != len(labs):
            raise SourceError(f"{split}: {len(imgs)} images but {len(labs)} labels")
        for i in range(len(imgs)):
            raw = labs[i]
            label = int(raw.flat[0]) if np.size(raw) == 1 else tuple(int(x) for x in raw)
            records.append(
                SourceRecord(
                    source_key=f"{split}/{i:05d}",
                    label_raw=label,
                    source_split=split,
                    patient_id=None,  # MedMNIST does not expose patient identifiers
                    loader=(lambda a=imgs[i]: images.from_array(a)),
                )
            )
    return records, [_record_file(path)]


def _folder(root: Path) -> tuple[list[SourceRecord], list[dict]]:
    """Folder of image files plus labels.csv with columns file,label[,patient_id,split]."""
    meta = root / "labels.csv"
    if not meta.is_file():
        raise SourceError(f"labels.csv not found in {root}")
    records: list[SourceRecord] = []
    with open(meta, newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        missing = {"file", "label"} - set(reader.fieldnames or [])
        if missing:
            raise SourceError(f"labels.csv is missing columns: {sorted(missing)}")
        for row in reader:
            rel = row["file"]
            records.append(
                SourceRecord(
                    source_key=rel,
                    label_raw=row["label"].strip() or None,
                    source_split=(row.get("split") or "").strip() or None,
                    patient_id=(row.get("patient_id") or "").strip() or None,
                    loader=(lambda p=root / rel: images.load_file(p)),
                )
            )
    return records, [_record_file(meta)]


def iter_records(records: list[SourceRecord]) -> Iterator[SourceRecord]:
    yield from sorted(records, key=lambda r: r.source_key)


BUSI_CLASSES = ("benign", "malignant", "normal")


def _busi(root: Path) -> tuple[list[SourceRecord], list[dict]]:
    """BUSI layout: <root>/{benign,malignant,normal}/<name>.png with <name>_mask[_N].png masks.

    The label is the folder name. Several masks for one image are merged (union).
    """
    folders = [root / c for c in BUSI_CLASSES if (root / c).is_dir()]
    if not folders:
        raise SourceError(f"no benign/malignant/normal folders found under {root}")
    records: list[SourceRecord] = []
    files: list[dict] = []
    for folder in folders:
        for path in sorted(folder.glob("*.png")):
            if "_mask" in path.stem:
                continue
            masks = sorted(folder.glob(f"{path.stem}_mask*.png"))
            records.append(
                SourceRecord(
                    source_key=f"{folder.name}/{path.name}",
                    label_raw=folder.name,
                    source_split=None,
                    patient_id=None,  # BUSI does not publish patient identifiers
                    loader=(lambda p=path: images.load_file(p)),
                    mask_loader=(lambda ms=tuple(masks): _merge_masks(ms)),
                )
            )
            files.append({"uri": f"{folder.name}/{path.name}", "sha256": file_digest(path),
                          "bytes": path.stat().st_size})
            for m in masks:
                files.append({"uri": f"{folder.name}/{m.name}", "sha256": file_digest(m),
                              "bytes": m.stat().st_size})
    if not records:
        raise SourceError(f"no images found under {root}")
    return records, files


def _merge_masks(paths: tuple[Path, ...]) -> np.ndarray:
    if not paths:
        raise ValueError("no mask file")
    merged = None
    for p in paths:
        m = images.load_mask(p)
        if merged is None:
            merged = m
        elif m.shape != merged.shape:
            raise ValueError(f"mask files differ in size: {p.name}")
        else:
            merged = merged | m
    return merged
