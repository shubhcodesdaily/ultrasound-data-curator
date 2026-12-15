"""Leakage-free, stratified, deterministic train/val/test splitting.

Images that are near-duplicates of each other, or that come from the same patient, must land in
the same split; otherwise a model is evaluated on data it has effectively already seen.
Such images are merged into groups, and whole groups are assigned to splits.
"""

from __future__ import annotations

import hashlib
from collections import Counter, defaultdict

SPLITS = ("train", "val", "test")


def build_groups(members: list[dict]) -> dict[str, int]:
    """members: dicts with image_id, cluster_id, patient_pseudo. Returns image_id -> group id.

    Two images share a group if they share a near-duplicate cluster or a patient (transitively).
    """
    parent = {m["image_id"]: m["image_id"] for m in members}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)

    first_by_key: dict[tuple, str] = {}
    for m in sorted(members, key=lambda m: m["image_id"]):
        keys = [("cluster", m["cluster_id"])]
        if m.get("patient_pseudo"):
            keys.append(("patient", m["patient_pseudo"]))
        for k in keys:
            if k in first_by_key:
                union(first_by_key[k], m["image_id"])
            else:
                first_by_key[k] = m["image_id"]
    roots = sorted({find(m["image_id"]) for m in members})
    rank = {r: n for n, r in enumerate(roots)}
    return {m["image_id"]: rank[find(m["image_id"])] for m in members}


def assign(members: list[dict], groups: dict[str, int], ratios: dict, seed: int) -> dict[str, str]:
    """Greedy stratified group assignment; identical input and seed give identical output."""
    by_group: dict[int, list[dict]] = defaultdict(list)
    for m in members:
        by_group[groups[m["image_id"]]].append(m)

    label_totals = Counter(m["label"] for m in members)
    n_total = len(members)

    def order_key(item):
        _, grp = item
        anchor = min(m["image_id"] for m in grp)
        tie = hashlib.sha256(f"{seed}:{anchor}".encode()).hexdigest()
        return (-len(grp), tie)

    counts = {s: Counter() for s in SPLITS}
    sizes = {s: 0 for s in SPLITS}
    result: dict[str, str] = {}

    def cost_after(split: str, add: Counter, add_n: int) -> float:
        total = 0.0
        for s in SPLITS:
            n_s = sizes[s] + (add_n if s == split else 0)
            total += ((n_s - ratios[s] * n_total) / max(1.0, ratios[s] * n_total)) ** 2
            for label, lt in label_totals.items():
                c = counts[s][label] + (add[label] if s == split else 0)
                total += ((c - ratios[s] * lt) / max(1.0, ratios[s] * lt)) ** 2
        return total

    for _gid, grp in sorted(by_group.items(), key=order_key):
        add = Counter(m["label"] for m in grp)
        best = min(SPLITS, key=lambda s: (cost_after(s, add, len(grp)), SPLITS.index(s)))
        for m in grp:
            result[m["image_id"]] = best
        counts[best].update(add)
        sizes[best] += len(grp)
    return result


def leakage_count(members: list[dict], split_of: dict[str, str]) -> int:
    """Number of near-duplicate clusters and patients that appear in more than one split."""
    seen: dict[tuple, set] = defaultdict(set)
    for m in members:
        s = split_of[m["image_id"]]
        seen[("cluster", m["cluster_id"])].add(s)
        if m.get("patient_pseudo"):
            seen[("patient", m["patient_pseudo"])].add(s)
    return sum(1 for v in seen.values() if len(v) > 1)


def source_split_spill(members: list[dict]) -> int:
    """Near-duplicate clusters or patients already spanning several SOURCE splits (info)."""
    seen: dict[tuple, set] = defaultdict(set)
    for m in members:
        s = m.get("source_split")
        if not s:
            continue
        seen[("cluster", m["cluster_id"])].add(s)
        if m.get("patient_pseudo"):
            seen[("patient", m["patient_pseudo"])].add(s)
    return sum(1 for v in seen.values() if len(v) > 1)
