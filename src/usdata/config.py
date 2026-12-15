"""YAML configuration: defaults, validation and a stable hash for lineage."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

import yaml

DEFAULTS: dict = {
    "dataset": "dataset",
    "source": {},
    "labels": {},
    "checks": {
        "min_size": 16,
        "expected_channels": 1,
        "min_std": 2.0,
        "max_saturated_fraction": 0.95,
        "near_dup_hamming": 4,
        "near_dup_conflict_action": "warn",  # warn | quarantine near-duplicates with different labels
        "max_reject_pct": 5.0,
        "allow_rgb_as_gray": False,  # accept RGB files whose content is grayscale (e.g. BUSI PNGs)
        "min_fov_fraction": 0.10,  # imaged region must cover at least this share of the frame
        "color_annotation_fraction": 0.0005,  # coloured pixels above this share are flagged
        "min_text_components": 5,  # glyph-like components on one line to suspect burned-in text
        "outlier_z": 5.0,  # robust z-score limit for sharpness / contrast / brightness
        "border_info_fraction": 0.01,  # report images with more black border than this
    },
    "preprocess": {"crop_borders": False, "border_threshold": 8},
    "masks": {"empty_labels": []},  # labels whose lesion mask must be empty (e.g. normal)
    "splits": {
        "strategy": "regroup",
        "ratios": {"train": 0.7, "val": 0.1, "test": 0.2},
        "seed": 42,
    },
    "output": {"dir": "data"},
}

# Keys that describe where files live on one machine; excluded from the config hash.
_HASH_EXCLUDE = (("output",), ("source", "path"))


class ConfigError(ValueError):
    pass


def _merge(base: dict, extra: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in (extra or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def load(path: str | Path) -> dict:
    with open(path, encoding="utf-8") as fh:
        raw = yaml.safe_load(fh) or {}
    return resolve(raw)


def resolve(raw: dict) -> dict:
    cfg = _merge(DEFAULTS, raw)
    validate(cfg)
    return cfg


def validate(cfg: dict) -> None:
    src = cfg.get("source") or {}
    if src.get("type") not in ("npz_mnist", "folder", "busi"):
        raise ConfigError("source.type must be 'npz_mnist', 'folder' or 'busi'")
    if not src.get("path"):
        raise ConfigError("source.path is required")
    sp = cfg["splits"]
    if sp["strategy"] not in ("regroup", "preserve"):
        raise ConfigError("splits.strategy must be 'regroup' or 'preserve'")
    ratios = sp["ratios"]
    if set(ratios) != {"train", "val", "test"}:
        raise ConfigError("splits.ratios must define train, val and test")
    if abs(sum(ratios.values()) - 1.0) > 1e-6:
        raise ConfigError("splits.ratios must sum to 1")
    if not 0 <= int(cfg["checks"]["near_dup_hamming"]) <= 7:
        raise ConfigError("checks.near_dup_hamming must be between 0 and 7")
    if cfg["checks"]["near_dup_conflict_action"] not in ("warn", "quarantine"):
        raise ConfigError("checks.near_dup_conflict_action must be 'warn' or 'quarantine'")
    if not 0 <= float(cfg["checks"]["max_reject_pct"]) <= 100:
        raise ConfigError("checks.max_reject_pct must be between 0 and 100")


def _strip(cfg: dict) -> dict:
    out = copy.deepcopy(cfg)
    for path in _HASH_EXCLUDE:
        node = out
        for key in path[:-1]:
            node = node.get(key, {})
        node.pop(path[-1], None)
    return out


def config_json(cfg: dict) -> str:
    return json.dumps(_strip(cfg), sort_keys=True, default=str)


def config_hash(cfg: dict) -> str:
    return hashlib.sha256(config_json(cfg).encode("utf-8")).hexdigest()
