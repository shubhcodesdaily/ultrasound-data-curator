"""Data-quality rules. Item rules run per record; dataset rules run across records.

Severity: 'error' rules quarantine the offending records, 'warn' rules are reported only,
'info' rules describe the data. See docs/data_dictionary.md for the rule catalogue.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

import numpy as np

from . import images

# rule name -> severity (the catalogue; every rule appears in every quality report)
RULES: dict[str, str] = {
    "readable": "error",
    "min_dimensions": "error",
    "channel_count": "error",
    "not_flat": "error",
    "not_saturated": "error",
    "label_valid": "error",
    "exact_duplicate": "error",
    "conflicting_labels": "error",
    "identifiers_removed": "warn",
    "patient_id_present": "warn",
    "near_duplicate_label_conflict": "warn",
    "near_duplicate_cluster": "info",
    "no_split_leakage": "error",
    # ultrasound-specific
    "fov_coverage": "error",
    "mask_matches_image": "error",
    "mask_label_consistent": "warn",
    "color_annotation": "warn",
    "burned_in_text_suspected": "warn",
    "quality_outlier": "warn",
    "black_borders": "info",
}


@dataclass
class Failure:
    rule: str
    detail: str


def label_name(raw, label_map: dict) -> str | None:
    """Map a raw source label to its configured name; None if unknown or missing."""
    if raw is None:
        return None
    return label_map.get(str(raw))


def item_failures(loaded: images.Loaded, label: str | None, cfg: dict) -> list[Failure]:
    chk = cfg["checks"]
    out: list[Failure] = []
    h, w = loaded.pixels.shape
    if min(h, w) < int(chk["min_size"]):
        out.append(Failure("min_dimensions", f"{w}x{h} below minimum {chk['min_size']}"))
    channels = loaded.channels
    if chk.get("allow_rgb_as_gray") and channels in (3, 4):
        channels = 1  # RGB container, grayscale content; coloured overlays are flagged separately
    if channels != int(chk["expected_channels"]):
        out.append(
            Failure("channel_count", f"{loaded.channels} channels, expected {chk['expected_channels']}")
        )
    std = float(loaded.pixels.std())
    if std < float(chk["min_std"]):
        out.append(Failure("not_flat", f"pixel std {std:.2f} below {chk['min_std']}"))
    extreme = float(np.mean((loaded.pixels == 0) | (loaded.pixels == 255)))
    if extreme > float(chk["max_saturated_fraction"]):
        out.append(Failure("not_saturated", f"{extreme:.0%} of pixels are 0 or 255"))
    if label is None:
        out.append(Failure("label_valid", "label missing or not in configured label set"))
    return out


def find_exact_duplicates(items: list[dict]) -> tuple[dict[str, str], dict[str, list[str]]]:
    """items: dicts with source_key, image_id, label. Records are processed in key order.

    Returns (quarantine: source_key -> rule, groups: image_id -> source_keys).
    Groups whose members disagree on label are quarantined entirely (conflicting_labels).
    Otherwise the first record is kept and the rest are quarantined (exact_duplicate).
    """
    groups: dict[str, list[dict]] = defaultdict(list)
    for it in sorted(items, key=lambda i: i["source_key"]):
        groups[it["image_id"]].append(it)
    quarantine: dict[str, str] = {}
    members: dict[str, list[str]] = {}
    for image_id, grp in groups.items():
        members[image_id] = [g["source_key"] for g in grp]
        if len(grp) == 1:
            continue
        if len({g["label"] for g in grp}) > 1:
            for g in grp:
                quarantine[g["source_key"]] = "conflicting_labels"
        else:
            for g in grp[1:]:
                quarantine[g["source_key"]] = "exact_duplicate"
    return quarantine, members


def cluster_near_duplicates(dhashes: dict[str, int], max_hamming: int) -> dict[str, int]:
    """Group images whose 64-bit dHashes differ in <= max_hamming bits (transitively).

    Uses 8 byte-wide bands: two hashes within 7 bits must share at least one identical band,
    so candidate pairs are found without comparing every pair. Returns image_id -> cluster_id,
    where cluster ids are assigned deterministically by sorted smallest member id.
    """
    ids = sorted(dhashes)
    parent = {i: i for i in ids}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: str, b: str) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)

    buckets: dict[tuple[int, int], list[str]] = defaultdict(list)
    for iid in ids:
        value = dhashes[iid]
        for band in range(8):
            buckets[(band, (value >> (8 * band)) & 0xFF)].append(iid)
    for members in buckets.values():
        for i, a in enumerate(members):
            for b in members[i + 1 :]:
                if images.hamming(dhashes[a], dhashes[b]) <= max_hamming:
                    union(a, b)
    roots = sorted({find(i) for i in ids})
    rank = {root: n for n, root in enumerate(roots)}
    return {i: rank[find(i)] for i in ids}


def summarise(rule: str, checked: int, failed: int, severity: str | None = None) -> dict:
    severity = severity or RULES[rule]
    pct = round(100.0 * failed / checked, 3) if checked else 0.0
    if failed == 0:
        status = "pass"
    else:
        status = "fail" if severity == "error" else "warn"
    if severity == "info":
        status = "pass"
    return {
        "rule": rule,
        "severity": severity,
        "checked": checked,
        "failed": failed,
        "failed_pct": pct,
        "status": status,
    }
