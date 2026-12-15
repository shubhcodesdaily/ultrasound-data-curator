"""Human-readable outputs: quality report and dataset card (Markdown)."""

from __future__ import annotations

from collections import Counter

_ICON = {"pass": "PASS", "warn": "WARN", "fail": "FAIL"}


def quality_report(
    run: dict, checks: list[dict], rejects: list[dict], totals: dict, qc: dict | None = None
) -> str:
    lines = [
        f"# Data quality report: {run['dataset']}",
        "",
        f"- Run: `{run['run_id']}`",
        f"- Status: **{run['status']}**",
        f"- Config hash: `{run['config_hash'][:16]}`",
        f"- Source records: {totals['records']}",
        f"- Accepted unique images: {totals['accepted']}",
        f"- Quarantined records: {totals['quarantined']} ({totals['reject_pct']:.2f}%, "
        f"gate {totals['max_reject_pct']}%)",
    ]
    if run.get("message"):
        lines += ["", f"> {run['message']}"]
    lines += [
        "",
        "## Rule results",
        "",
        "| Rule | Severity | Checked | Failed | Failed % | Status |",
        "|---|---|---:|---:|---:|---|",
    ]
    for c in checks:
        lines.append(
            f"| {c['rule']} | {c['severity']} | {c['checked']} | {c['failed']} | "
            f"{c['failed_pct']:.2f} | {_ICON[c['status']]} |"
        )
    by_rule = Counter(r["rule"] for r in rejects)
    lines += ["", "## Quarantined records by rule", ""]
    if by_rule:
        lines += ["| Rule | Records |", "|---|---:|"]
        lines += [f"| {rule} | {n} |" for rule, n in sorted(by_rule.items())]
        lines += ["", "First 20 examples:", ""]
        for r in rejects[:20]:
            lines.append(f"- `{r['source_key']}`: {r['rule']} ({r['detail']})")
    else:
        lines.append("None.")
    if qc and qc["distributions"].get("sharpness"):
        lines += [
            "", "## Ultrasound QC summary (accepted unique images)", "",
            "| Metric | Min | P5 | Median | P95 | Max |", "|---|---:|---:|---:|---:|---:|",
        ]
        for name, d in qc["distributions"].items():
            lines.append(
                f"| {name} | {d['min']:.3f} | {d['p5']:.3f} | {d['median']:.3f} | "
                f"{d['p95']:.3f} | {d['max']:.3f} |")
        shown = [x for x in qc["flags"] if x[1] != "black_borders"]
        lines += ["", f"Flagged for human review: {len({x[0] for x in shown})} image(s). "
                  "Flags are heuristics, not diagnoses; open the files and decide.", ""]
        for iid, flag, detail in shown[:30]:
            lines.append(f"- `{qc['keys'][iid]}`: {flag} ({detail})")
    return "\n".join(lines) + "\n"


def dataset_card(version: dict, split_counts: dict, label_counts: dict, cfg: dict, notes: dict) -> str:
    lines = [
        f"# Dataset card: {cfg['dataset']} {version['version']}",
        "",
        "Intended use: training and evaluating ML models on curated image data. "
        "Not a medical device and not validated for clinical use.",
        "",
        "## Provenance",
        "",
        f"- Created by run `{version['run_id']}` at {version['created_at']}",
        f"- Manifest SHA-256: `{version['manifest_sha256']}`",
        f"- Config hash: `{version['config_hash'][:16]}`",
        f"- Split strategy: {version['split_strategy']} (seed {version['seed']})",
        f"- Images: {version['n_images']}",
        "",
        "## Split and label balance",
        "",
        "| Split | Images | " + " | ".join(sorted(label_counts)) + " |",
        "|---|---:|" + "---:|" * len(label_counts),
    ]
    for split in ("train", "val", "test"):
        per_label = split_counts.get(split, Counter())
        n = sum(per_label.values())
        row = " | ".join(str(per_label.get(lbl, 0)) for lbl in sorted(label_counts))
        lines.append(f"| {split} | {n} | {row} |")
    lines += [
        "",
        "## Known limitations",
        "",
        "- Near-duplicate clusters spanning more than one source split: "
        + (
            "not applicable (the source has no predefined splits)"
            if notes["source_split_spill"] is None
            else str(notes["source_split_spill"])
        ),
        f"- Images without a patient identifier: {notes['no_patient']} of {version['n_images']}. "
        "Where no patient id exists, patient-level leakage cannot be ruled out.",
        "- Burned-in text is only flagged heuristically (see the quality report); it is not removed or read.",
        "- Quality rules and results: see the quality report for the creating run.",
    ]
    return "\n".join(lines) + "\n"
