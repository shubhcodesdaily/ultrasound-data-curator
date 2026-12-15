"""Versioned dataset manifests. The version id is derived from the manifest content."""

from __future__ import annotations

import csv
import hashlib
import io

MANIFEST_COLUMNS = [
    "image_id", "split", "label", "cluster_id", "width", "height", "path", "mask_path", "mask_sha256",
]


def build_manifest(rows: list[dict]) -> tuple[str, str]:
    """rows: dicts with MANIFEST_COLUMNS. Returns (csv_text, sha256) in canonical order."""
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=MANIFEST_COLUMNS, lineterminator="\n")
    writer.writeheader()
    for row in sorted(rows, key=lambda r: r["image_id"]):
        writer.writerow({c: row[c] for c in MANIFEST_COLUMNS})
    text = buf.getvalue()
    return text, hashlib.sha256(text.encode("utf-8")).hexdigest()


def version_id(manifest_sha256: str) -> str:
    return "v-" + manifest_sha256[:10]
