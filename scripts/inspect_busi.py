"""Build contact sheets so a human can check the pipeline's findings by eye.

Usage (from the project root, venv active):
    python scripts/inspect_busi.py --out data/busi

Writes PNG sheets to <out>/inspect/ (inside the git-ignored data folder) and prints a summary.
Sheets contain dataset images: do not commit or share them.
"""

from __future__ import annotations

import argparse
import random
import sqlite3
from collections import Counter
from pathlib import Path

from PIL import Image, ImageDraw

THUMB = 160
COLS = 6


def sheet(items: list[tuple[Path, str]], title: str, path: Path) -> None:
    if not items:
        return
    rows = (len(items) + COLS - 1) // COLS
    w, h = COLS * THUMB, rows * (THUMB + 28) + 24
    canvas = Image.new("RGB", (w, h), (30, 30, 30))
    draw = ImageDraw.Draw(canvas)
    draw.text((6, 5), title, fill=(255, 255, 255))
    for i, (img_path, caption) in enumerate(items):
        x, y = (i % COLS) * THUMB, 24 + (i // COLS) * (THUMB + 28)
        im = Image.open(img_path).convert("L")
        im.thumbnail((THUMB - 4, THUMB - 4))
        canvas.paste(im.convert("RGB"), (x + 2, y + 2))
        draw.text((x + 2, y + THUMB + 1), caption[:26], fill=(220, 220, 120))
    path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(path)
    print(f"  wrote {path}  ({len(items)} images)")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True, help="output dir used by the run, e.g. data/busi")
    ap.add_argument("--n", type=int, default=24, help="max images per sheet")
    a = ap.parse_args()
    out = Path(a.out)
    conn = sqlite3.connect(out / "usdata.db")
    conn.row_factory = sqlite3.Row

    run = conn.execute(
        "SELECT run_id FROM runs WHERE status='succeeded' ORDER BY started_at DESC LIMIT 1"
    ).fetchone()
    if not run:
        print("no succeeded run found")
        return 1
    run_id = run["run_id"]
    version = conn.execute(
        "SELECT version FROM dataset_versions WHERE run_id=?", (run_id,)
    ).fetchone()
    if not version:
        version = conn.execute(
            "SELECT version FROM dataset_versions ORDER BY created_at DESC LIMIT 1"
        ).fetchone()
    version = version["version"]
    key_of = {r["image_id"]: r["source_key"] for r in conn.execute(
        "SELECT image_id, source_key FROM observations WHERE run_id=? AND status='accepted' "
        "ORDER BY source_key", (run_id,)) if r["image_id"]}
    path_of = {r["image_id"]: out / r["stored_path"] for r in conn.execute(
        "SELECT image_id, stored_path FROM images")}

    members = conn.execute(
        "SELECT image_id, cluster_id, split, label FROM dataset_members WHERE version=?",
        (version,)).fetchall()
    by_cluster: dict[int, list] = {}
    for m in members:
        by_cluster.setdefault(m["cluster_id"], []).append(m)
    sizes = Counter(len(v) for v in by_cluster.values())
    multi = {c: v for c, v in by_cluster.items() if len(v) > 1}
    print(f"version {version}: {len(members)} images, {len(multi)} multi-image clusters, "
          f"{sum(len(v) for v in multi.values())} images in them")
    print("cluster size -> count:", dict(sorted(sizes.items())))
    print("largest clusters:", sorted((len(v) for v in multi.values()), reverse=True)[:10])
    mixed = [c for c, v in multi.items() if len({m['label'] for m in v}) > 1]
    print(f"clusters with mixed labels: {len(mixed)}")

    def cap(m):
        return f"{key_of.get(m['image_id'], '?')}"

    big = sorted(multi, key=lambda c: -len(multi[c]))[:3]
    items = [(path_of[m["image_id"]], cap(m)) for c in big for m in multi[c][:8]]
    sheet(items, "Largest clusters (each cluster = a few rows)", out / "inspect/largest_clusters.png")

    rnd = random.Random(0)
    pairs = [c for c, v in multi.items() if len(v) == 2]
    pick = rnd.sample(pairs, min(len(pairs), a.n // 2))
    items = [(path_of[m["image_id"]], cap(m)) for c in pick for m in multi[c]]
    sheet(items, "Random 2-image clusters: are neighbours really the same scan?",
          out / "inspect/random_pairs.png")

    items = [(path_of[m["image_id"]], cap(m)) for c in mixed[:a.n // 2] for m in multi[c]]
    sheet(items, "Clusters whose images have DIFFERENT labels", out / "inspect/mixed_label_clusters.png")

    for flag in ("burned_in_text_suspected", "color_annotation", "quality_outlier",
                 "mask_label_consistent"):
        rows = conn.execute(
            "SELECT image_id, detail FROM qc_flags WHERE run_id=? AND flag=? ORDER BY image_id",
            (run_id, flag)).fetchall()
        print(f"flag {flag}: {len(rows)} image(s)")
        sample = rows if len(rows) <= a.n else rnd.sample(rows, a.n)
        items = [(path_of[r["image_id"]], key_of.get(r["image_id"], "?")) for r in sample
                 if r["image_id"] in path_of]
        sheet(items, f"Flag: {flag} ({len(rows)} total)", out / f"inspect/flag_{flag}.png")
    print("\nOpen the PNGs in", out / "inspect", "and judge them by eye.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())