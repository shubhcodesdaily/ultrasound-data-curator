"""Deterministic synthetic ultrasound-style images with injected data defects.

Used for tests and the offline demo only. These images are NOT real or clinically meaningful.
"""

from __future__ import annotations

import csv
import shutil
from pathlib import Path

import numpy as np
from PIL import Image

SIZE = 96


def _speckle_image(rng: np.random.Generator, malignant: bool, with_mask: bool = False,
                   lesion: bool = True):
    """Speckle-textured fan image. With with_mask, returns (image, lesion mask)."""
    yy, xx = np.mgrid[0:SIZE, 0:SIZE].astype(np.float64)
    base = rng.rayleigh(scale=0.35, size=(SIZE, SIZE))
    depth = 1.0 - 0.5 * (yy / SIZE)
    cx, cy = rng.uniform(30, SIZE - 30, size=2)
    rx, ry = (rng.uniform(10, 16), rng.uniform(8, 13)) if malignant else (
        rng.uniform(8, 12), rng.uniform(8, 12))
    wobble = 1.0 + (0.25 * np.sin(6 * np.arctan2(yy - cy, xx - cx)) if malignant else 0.0)
    blob = (((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2) < wobble**2
    img = base * depth
    if not lesion:
        blob = np.zeros_like(blob)
    img[blob] *= 0.25 if malignant else 0.4
    fan = ((xx - SIZE / 2) ** 2 + (yy + 20) ** 2) < (SIZE + 22) ** 2
    img[~fan] = 0
    img = img / img.max() * 255
    out = np.clip(img, 0, 255).astype(np.uint8)
    return (out, blob & fan) if with_mask else out


def _save_png(arr: np.ndarray, path: Path) -> None:
    Image.fromarray(arr).save(path, format="PNG")


def _save_dicom(arr: np.ndarray, path: Path, idx: int) -> None:
    from pydicom.dataset import Dataset, FileMetaDataset
    from pydicom.uid import ExplicitVRLittleEndian, UltrasoundImageStorage, generate_uid

    ds = Dataset()
    ds.file_meta = FileMetaDataset()
    ds.file_meta.TransferSyntaxUID = ExplicitVRLittleEndian
    ds.file_meta.MediaStorageSOPClassUID = UltrasoundImageStorage
    ds.file_meta.MediaStorageSOPInstanceUID = generate_uid(entropy_srcs=[f"synth{idx}"])
    ds.SOPClassUID = UltrasoundImageStorage
    ds.SOPInstanceUID = ds.file_meta.MediaStorageSOPInstanceUID
    ds.Modality = "US"
    ds.PatientName = f"Synthetic^Person{idx}"  # fake identifiers: the pipeline must not keep them
    ds.PatientID = f"SYN-DCM-{idx:03d}"
    ds.PatientBirthDate = "19700101"
    ds.InstitutionName = "Fictional Test Hospital"
    ds.Rows, ds.Columns = arr.shape
    ds.SamplesPerPixel = 1
    ds.PhotometricInterpretation = "MONOCHROME2"
    ds.BitsAllocated = ds.BitsStored = 8
    ds.HighBit = 7
    ds.PixelRepresentation = 0
    ds.PixelData = arr.tobytes()
    ds.preamble = b"\0" * 128
    try:
        ds.save_as(str(path), enforce_file_format=True)  # pydicom >= 3
    except TypeError:
        ds.save_as(str(path), write_like_original=False)  # pydicom 2.x


def generate(out_dir: str | Path, seed: int = 7, n_patients: int = 30, per_patient: int = 3,
             n_dicom: int = 4) -> dict:
    """Write images + labels.csv under out_dir. Returns the expected defect counts."""
    out = Path(out_dir)
    if out.exists():
        shutil.rmtree(out)
    (out / "img").mkdir(parents=True)
    rng = np.random.default_rng(seed)
    rows: list[dict] = []
    clean_arrays: list[tuple[str, np.ndarray, str, str]] = []

    for p in range(n_patients):
        label = "malignant" if p % 3 == 0 else "benign"
        for k in range(per_patient):
            name = f"img/p{p:03d}_{k}.png"
            arr = _speckle_image(rng, label == "malignant")
            _save_png(arr, out / name)
            split = str(rng.choice(["train", "val", "test"], p=[0.7, 0.1, 0.2]))
            rows.append({"file": name, "label": label, "patient_id": f"P{p:03d}", "split": split})
            clean_arrays.append((name, arr, label, f"P{p:03d}"))

    for d in range(n_dicom):
        label = "benign" if d % 2 else "malignant"
        arr = _speckle_image(rng, label == "malignant")
        name = f"img/dcm_{d}.dcm"
        _save_dicom(arr, out / name, d)
        rows.append({"file": name, "label": label, "patient_id": "", "split": "train"})

    # --- injected defects ---
    src_name, src_arr, src_label, src_pat = clean_arrays[0]
    shutil.copy(out / src_name, out / "img/dup_exact.png")  # exact duplicate (same label)
    rows.append({"file": "img/dup_exact.png", "label": src_label, "patient_id": src_pat,
                 "split": "test"})

    near = np.clip(src_arr.astype(np.int16) + 2, 0, 255).astype(np.uint8)  # near-duplicate
    _save_png(near, out / "img/dup_near.png")
    rows.append({"file": "img/dup_near.png", "label": src_label, "patient_id": "P_OTHER",
                 "split": "test"})

    c_name, _, c_label, c_pat = clean_arrays[5]
    shutil.copy(out / c_name, out / "img/conflict.png")  # same pixels, different label
    rows.append({"file": "img/conflict.png",
                 "label": "benign" if c_label == "malignant" else "malignant",
                 "patient_id": c_pat, "split": "val"})

    _save_png(np.zeros((SIZE, SIZE), dtype=np.uint8), out / "img/blank.png")
    rows.append({"file": "img/blank.png", "label": "benign", "patient_id": "P_BLANK",
                 "split": "train"})

    arr = _speckle_image(rng, False)
    _save_png(arr, out / "img/badlabel.png")
    rows.append({"file": "img/badlabel.png", "label": "unknown", "patient_id": "P_BADLABEL",
                 "split": "train"})

    (out / "img/corrupt.png").write_bytes(b"this is not an image")
    rows.append({"file": "img/corrupt.png", "label": "benign", "patient_id": "P_CORRUPT",
                 "split": "train"})

    with open(out / "labels.csv", "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=["file", "label", "patient_id", "split"])
        writer.writeheader()
        writer.writerows(rows)

    clean = n_patients * per_patient + n_dicom
    return {
        "records": len(rows),
        "clean_unique": clean,
        "exact_duplicate": 1,
        "conflicting_labels": 2,  # both members of the conflicting pair are quarantined
        "not_flat": 1,
        "label_valid": 1,
        "readable": 1,
        "near_duplicate_with_original": 1,
        "dicom": n_dicom,
    }


def generate_busi_like(out_dir: str | Path, seed: int = 11) -> dict:
    """Write a BUSI-shaped folder (benign/malignant/normal, RGB PNGs, *_mask.png) with defects.

    Counts: 20 benign, 14 malignant, 10 normal clean images, plus injected defects. Synthetic
    only: used to test the ultrasound QC rules, not to imitate real breast ultrasound.
    """
    from PIL import ImageDraw, ImageFilter, ImageFont

    out = Path(out_dir)
    if out.exists():
        shutil.rmtree(out)
    rng = np.random.default_rng(seed)
    for c in ("benign", "malignant", "normal"):
        (out / c).mkdir(parents=True)
    font = ImageFont.load_default(size=15)

    def write(cls: str, name: str, arr: np.ndarray, mask: np.ndarray | None, rgb=None):
        img = Image.fromarray(arr).convert("RGB") if rgb is None else rgb
        img.save(out / cls / f"{name}.png")
        if mask is not None:
            Image.fromarray((mask.astype(np.uint8)) * 255).save(out / cls / f"{name}_mask.png")

    plan = {"benign": 20, "malignant": 14, "normal": 10}
    made: dict[str, list[tuple[str, np.ndarray, np.ndarray | None]]] = {c: [] for c in plan}
    for cls, n in plan.items():
        for i in range(1, n + 1):
            name = f"{cls} ({i})"
            if cls == "normal":
                arr, mask = _speckle_image(rng, False, with_mask=True, lesion=False)
            else:
                arr, mask = _speckle_image(rng, cls == "malignant", with_mask=True)
            write(cls, name, arr, mask)
            made[cls].append((name, arr, mask))

    # --- defects (each replaces or adds exactly one file as documented in the return value) ---
    for i in (1, 2, 3):  # burned-in text on malignant images 1-3
        name, arr, mask = made["malignant"][i - 1]
        img = Image.fromarray(arr).convert("RGB")
        ImageDraw.Draw(img).text((3, 3), "L12-5 MI 0.9", fill=(255, 255, 255), font=font)
        write("malignant", name, arr, mask, rgb=img)
    name, arr, mask = made["benign"][0]  # coloured caliper marks
    img = Image.fromarray(arr).convert("RGB")
    d = ImageDraw.Draw(img)
    for xy in ((40, 40), (50, 48), (60, 56)):
        d.rectangle([xy[0], xy[1], xy[0] + 4, xy[1] + 4], fill=(255, 0, 0))
    write("benign", name, arr, mask, rgb=img)
    name, arr, mask = made["benign"][1]  # black border (pad 12 px each side), mask padded to match
    padded = np.pad(arr, 12)
    write("benign", name, padded, np.pad(mask, 12))
    name, arr, mask = made["benign"][2]  # heavy blur
    blurred = np.asarray(Image.fromarray(arr).filter(ImageFilter.GaussianBlur(4)))
    write("benign", name, blurred, mask)
    name, arr, mask = made["benign"][3]  # mask of the wrong size
    write("benign", name, arr, np.pad(mask, 2))
    name, arr, mask = made["benign"][4]  # mask file missing
    (out / "benign" / f"{name}_mask.png").unlink()
    name, arr, mask = made["normal"][0]  # normal image that carries a lesion mask
    write("normal", name, arr, made["malignant"][5][2])
    name, arr, mask = made["malignant"][4]  # lesion class with an empty mask
    write("malignant", name, arr, np.zeros_like(mask))
    name, arr, mask = made["benign"][5]  # exact duplicate of a benign image
    write("benign", "benign (21)", arr, mask)

    return {
        "records": 45,
        "text_flagged": ["malignant/malignant (1).png", "malignant/malignant (2).png",
                         "malignant/malignant (3).png"],
        "color_flagged": ["benign/benign (1).png"],
        "border_flagged": ["benign/benign (2).png"],
        "blurred": "benign/benign (3).png",
        "mask_size_mismatch": "benign/benign (4).png",
        "mask_missing": "benign/benign (5).png",
        "normal_with_lesion": "normal/normal (1).png",
        "lesion_class_empty_mask": "malignant/malignant (5).png",
        "exact_duplicate": "benign/benign (21).png",
    }
