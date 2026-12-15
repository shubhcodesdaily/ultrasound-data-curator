"""The curation run: ingest -> check -> quarantine -> split -> version, with full lineage."""

from __future__ import annotations

import hashlib
import json
import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from . import checks, config, db, images, phi, report, sources, splits, usqc, versions


@dataclass
class RunResult:
    run_id: str
    status: str
    message: str
    version: str | None = None
    reused_version: bool = False
    records: int = 0
    accepted: int = 0
    quarantined: int = 0
    new_images: int = 0
    check_results: list[dict] = field(default_factory=list)


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def run(cfg: dict) -> RunResult:
    out = Path(cfg["output"]["dir"])
    conn = db.connect(out / "usdata.db")
    cfg_hash = config.config_hash(cfg)
    run_id = f"run-{datetime.now(timezone.utc):%Y%m%dT%H%M%S}-{uuid.uuid4().hex[:6]}"
    started = _now()

    records, source_files = sources.open_source(cfg)
    label_map = {str(k): v for k, v in cfg["labels"].items()}
    chk = cfg["checks"]

    # ---- 1. per-record checks -------------------------------------------------------------
    items: list[dict] = []
    rule_failed: Counter = Counter()
    rule_checked: Counter = Counter()
    n_dicom = n_dicom_ids = 0

    for rec in sources.iter_records(records):
        label = checks.label_name(rec.label_raw, label_map)
        item = {
            "source_key": rec.source_key,
            "source_split": rec.source_split,
            "label": label,
            "image_id": None,
            "pixels": None,
            "dhash": None,
            "patient_pseudo": None,
            "mask": None,
            "metrics": None,
            "color_fraction": 0.0,
            "border_fraction": 0.0,
            "failures": [],
        }
        rule_checked["readable"] += 1
        try:
            loaded = rec.loader()
        except Exception as exc:  # unreadable or corrupt input is data, not a crash
            item["failures"].append(checks.Failure("readable", f"{type(exc).__name__}: {exc}"[:200]))
            rule_failed["readable"] += 1
            rule_checked["label_valid"] += 1
            if label is None:
                item["failures"].append(checks.Failure("label_valid", "label missing or unknown"))
                rule_failed["label_valid"] += 1
            items.append(item)
            continue

        # Lesion mask (datasets that ship masks): must exist and match the image grid.
        mask = None
        if rec.mask_loader is not None:
            rule_checked["mask_matches_image"] += 1
            try:
                mask = rec.mask_loader()
            except Exception as exc:
                item["failures"].append(
                    checks.Failure("mask_matches_image", f"mask unreadable: {exc}"[:200]))
                rule_failed["mask_matches_image"] += 1
            if mask is not None and mask.shape != loaded.pixels.shape:
                item["failures"].append(checks.Failure(
                    "mask_matches_image", f"mask {mask.shape} differs from image {loaded.pixels.shape}"))
                rule_failed["mask_matches_image"] += 1
                mask = None

        # Black borders: always measured; removed only if preprocess.crop_borders is on.
        original_size = loaded.pixels.size
        trimmed, (top, bottom, left, right) = images.trim_black_borders(
            loaded.pixels, int(cfg["preprocess"]["border_threshold"]))
        loaded.border_fraction = round(1.0 - trimmed.size / original_size, 4)
        if cfg["preprocess"]["crop_borders"]:
            loaded.pixels = trimmed
            if mask is not None:
                mask = mask[top:bottom, left:right]
        loaded.mask = mask

        for rule in ("min_dimensions", "channel_count", "not_flat", "not_saturated", "label_valid",
                     "fov_coverage"):
            rule_checked[rule] += 1
        for f in checks.item_failures(loaded, label, cfg):
            item["failures"].append(f)
            rule_failed[f.rule] += 1
        metrics = usqc.measure(loaded.pixels)
        if metrics.fov_fraction < float(chk["min_fov_fraction"]):
            item["failures"].append(checks.Failure(
                "fov_coverage", f"imaged region {metrics.fov_fraction:.1%} of frame, "
                f"below {float(chk['min_fov_fraction']):.0%}"))
            rule_failed["fov_coverage"] += 1
        if loaded.modality is not None:
            n_dicom += 1
            if loaded.identifier_tags:
                n_dicom_ids += 1
        pid = rec.patient_id or loaded.dicom_patient_id
        item["patient_pseudo"] = phi.pseudonymise(pid)
        item["pixels"] = loaded.pixels
        item["mask"] = loaded.mask
        item["metrics"] = metrics
        item["color_fraction"] = loaded.color_fraction
        item["border_fraction"] = loaded.border_fraction
        item["image_id"] = images.image_id(loaded.pixels)
        item["dhash"] = images.dhash(loaded.pixels)
        items.append(item)

    # ---- 2. duplicate detection across records --------------------------------------------
    candidates = [i for i in items if not i["failures"]]
    quarantine_rule, _ = checks.find_exact_duplicates(candidates)
    for it in candidates:
        rule = quarantine_rule.get(it["source_key"])
        rule_checked["exact_duplicate"] += 1
        rule_checked["conflicting_labels"] += 1
        if rule:
            it["failures"].append(checks.Failure(rule, "same pixel content as another record"))
            rule_failed[rule] += 1

    # ---- 3. accepted unique images and near-duplicate clusters ----------------------------
    def cluster_accepted():
        accepted_ = [i for i in items if not i["failures"]]
        unique_: dict[str, dict] = {}
        for it in accepted_:
            unique_.setdefault(it["image_id"], it)
        clusters_ = checks.cluster_near_duplicates(
            {iid: it["dhash"] for iid, it in unique_.items()}, int(chk["near_dup_hamming"])
        )
        return unique_, clusters_

    unique, cluster_of = cluster_accepted()
    cluster_sizes = Counter(cluster_of.values())
    cluster_labels: dict[int, set] = {}
    for iid, it in unique.items():
        cluster_labels.setdefault(cluster_of[iid], set()).add(it["label"])
    multi = [c for c, n in cluster_sizes.items() if n > 1]
    conflict_clusters = {c for c in multi if len(cluster_labels[c]) > 1}
    n_unique_before, n_in_clusters = len(unique), sum(cluster_sizes[c] for c in multi)
    n_multi_before = len(multi)
    conflict_action = chk["near_dup_conflict_action"]
    if conflict_action == "quarantine" and conflict_clusters:
        # Near-identical images with different labels give a model contradictory targets:
        # quarantine every record of every such cluster, then recluster what is left.
        bad_ids = {iid for iid in unique if cluster_of[iid] in conflict_clusters}
        for it in items:
            if not it["failures"] and it["image_id"] in bad_ids:
                it["failures"].append(checks.Failure(
                    "near_duplicate_label_conflict",
                    "near-duplicate of an image with a different label"))
        unique, cluster_of = cluster_accepted()
        cluster_sizes = Counter(cluster_of.values())
        cluster_labels = {}
        for iid, it in unique.items():
            cluster_labels.setdefault(cluster_of[iid], set()).add(it["label"])
        multi = [c for c, n in cluster_sizes.items() if n > 1]
    rule_checked["near_duplicate_cluster"] = n_unique_before
    rule_failed["near_duplicate_cluster"] = n_in_clusters
    rule_checked["near_duplicate_label_conflict"] = n_multi_before
    rule_failed["near_duplicate_label_conflict"] = len(conflict_clusters)
    rule_checked["patient_id_present"] = len(unique)
    rule_failed["patient_id_present"] = sum(1 for u in unique.values() if not u["patient_pseudo"])
    rule_checked["identifiers_removed"] = n_dicom
    rule_failed["identifiers_removed"] = n_dicom_ids

    # ---- 3b. ultrasound QC flags and mask consistency (reported, not quarantined) ------------
    flags: dict[str, list[tuple[str, str]]] = {iid: [] for iid in unique}
    empty_labels = set(cfg["masks"]["empty_labels"])
    for iid, it in unique.items():
        m = it["metrics"]
        if it["color_fraction"] > float(chk["color_annotation_fraction"]):
            flags[iid].append(("color_annotation", f"{it['color_fraction']:.4f} of pixels coloured"))
        if m.text_components >= int(chk["min_text_components"]):
            flags[iid].append(
                ("burned_in_text_suspected", f"{m.text_components} glyph-like components in a row"))
        if it["border_fraction"] > float(chk["border_info_fraction"]):
            flags[iid].append(("black_borders", f"{it['border_fraction']:.1%} of frame is black border"))
        if it["mask"] is not None:
            has_lesion = bool(it["mask"].any())
            if (it["label"] in empty_labels) == has_lesion:
                flags[iid].append(("mask_label_consistent", "lesion mask disagrees with label"))
    out_ids: dict[str, list[str]] = {}
    for metric, log in (("sharpness", True), ("contrast", False), ("mean_intensity", False)):
        vals = {iid: getattr(it["metrics"], metric) for iid, it in unique.items()}
        for iid, z in usqc.robust_outliers(vals, float(chk["outlier_z"]), log=log).items():
            flags[iid].append(("quality_outlier", f"{metric} robust z={z:+.1f}"))
            out_ids.setdefault(metric, []).append(iid)
    for iid, fl in flags.items():  # one row per (image, flag): merge details of repeated flags
        merged: dict[str, list[str]] = {}
        for flag, detail in fl:
            merged.setdefault(flag, []).append(detail)
        flags[iid] = [(flag, "; ".join(details)) for flag, details in merged.items()]
    for rule in ("color_annotation", "burned_in_text_suspected", "quality_outlier", "black_borders"):
        rule_checked[rule] = len(unique)
        rule_failed[rule] = sum(1 for fl in flags.values() if any(f[0] == rule for f in fl))
    rule_checked["mask_label_consistent"] = sum(1 for u in unique.values() if u["mask"] is not None)
    rule_failed["mask_label_consistent"] = sum(
        1 for fl in flags.values() if any(f[0] == "mask_label_consistent" for f in fl))

    # ---- 4. splits ------------------------------------------------------------------------
    members = [
        {
            "image_id": iid,
            "label": it["label"],
            "cluster_id": cluster_of[iid],
            "patient_pseudo": it["patient_pseudo"],
            "source_split": it["source_split"],
        }
        for iid, it in sorted(unique.items())
    ]
    has_source_splits = any(m["source_split"] for m in members)
    spill = splits.source_split_spill(members) if has_source_splits else None
    split_of: dict[str, str] = {}
    leakage = 0
    sp = cfg["splits"]
    if members:
        if sp["strategy"] == "regroup":
            groups = splits.build_groups(members)
            split_of = splits.assign(members, groups, sp["ratios"], int(sp["seed"]))
        else:
            split_of = {m["image_id"]: m["source_split"] for m in members}
            if any(s not in splits.SPLITS for s in split_of.values()):
                raise sources.SourceError("strategy 'preserve' needs a train/val/test split per record")
        leakage = splits.leakage_count(members, split_of)
        n_groups = len({("c", m["cluster_id"]) for m in members}) + len(
            {("p", m["patient_pseudo"]) for m in members if m["patient_pseudo"]}
        )
        rule_checked["no_split_leakage"] = n_groups
        rule_failed["no_split_leakage"] = leakage

    # ---- 5. gate --------------------------------------------------------------------------
    total = len(items)
    quarantined = [i for i in items if i["failures"]]
    reject_pct = 100.0 * len(quarantined) / total if total else 0.0
    problems = []
    if not unique:
        problems.append("no valid images")
    if reject_pct > float(chk["max_reject_pct"]):
        problems.append(
            f"{reject_pct:.2f}% of records quarantined, above the {chk['max_reject_pct']}% gate"
        )
    if leakage:
        problems.append(f"{leakage} duplicate cluster(s) or patient(s) span more than one split")
    status = "failed" if problems else "succeeded"
    message = "; ".join(problems) if problems else "ok"

    severity_override = {"near_duplicate_label_conflict": "error"} if conflict_action == "quarantine" else {}
    check_rows = [
        checks.summarise(rule, rule_checked[rule], rule_failed[rule], severity_override.get(rule))
        for rule in checks.RULES
    ]
    reject_rows = [
        {"source_key": i["source_key"], "rule": f.rule, "detail": f.detail}
        for i in quarantined
        for f in i["failures"]
    ]

    # ---- 6. persist (one transaction) -----------------------------------------------------
    version_info = None
    reused = False
    new_images = 0
    with conn:
        conn.execute(
            "INSERT INTO runs(run_id, started_at, status, config_hash, config_json) "
            "VALUES (?,?,?,?,?)",
            (run_id, started, "running", cfg_hash, config.config_json(cfg)),
        )
        conn.executemany(
            "INSERT INTO source_files(run_id, uri, sha256, bytes) VALUES (?,?,?,?)",
            [(run_id, f["uri"], f["sha256"], f["bytes"]) for f in source_files],
        )
        for i in items:
            bad = bool(i["failures"])
            conn.execute(
                "INSERT INTO observations(run_id, source_key, image_id, status, source_split, label)"
                " VALUES (?,?,?,?,?,?)",
                (run_id, i["source_key"], i["image_id"], "quarantined" if bad else "accepted",
                 i["source_split"], i["label"]),
            )
        conn.executemany(
            "INSERT INTO rejects(run_id, source_key, rule, detail) VALUES (?,?,?,?)",
            [(run_id, r["source_key"], r["rule"], r["detail"]) for r in reject_rows],
        )
        conn.executemany(
            "INSERT INTO check_results(run_id, rule, severity, checked, failed, failed_pct, status)"
            " VALUES (?,?,?,?,?,?,?)",
            [(run_id, c["rule"], c["severity"], c["checked"], c["failed"], c["failed_pct"],
              c["status"]) for c in check_rows],
        )

        conn.executemany(
            "INSERT INTO qc_flags(run_id, image_id, flag, detail) VALUES (?,?,?,?)",
            [(run_id, iid, flag, detail) for iid, fl in sorted(flags.items()) for flag, detail in fl],
        )

        if status == "succeeded":
            manifest_rows = []
            for iid, it in sorted(unique.items()):
                rel = f"images/{iid[:2]}/{iid}.png"
                mask = it["mask"]
                mask_rel, mask_sha = "", ""
                if mask is not None:
                    mask_u8 = (mask.astype("uint8")) * 255
                    mask_rel = f"masks/{iid[:2]}/{iid}.png"
                    mask_sha = hashlib.sha256(mask_u8.tobytes()).hexdigest()
                    if not (out / mask_rel).exists():
                        images.save_png(mask_u8, out / mask_rel)
                exists = conn.execute("SELECT 1 FROM images WHERE image_id=?", (iid,)).fetchone()
                if not exists:
                    images.save_png(it["pixels"], out / rel)
                    h, w = it["pixels"].shape
                    conn.execute(
                        "INSERT INTO images(image_id, width, height, label, patient_pseudo, dhash,"
                        " stored_path, first_run_id) VALUES (?,?,?,?,?,?,?,?)",
                        (iid, w, h, it["label"], it["patient_pseudo"], f"{it['dhash']:016x}", rel,
                         run_id),
                    )
                    m = it["metrics"]
                    conn.execute(
                        "INSERT INTO image_metrics(image_id, fov_fraction, mean_intensity, contrast,"
                        " sharpness, text_components, color_fraction, border_fraction,"
                        " lesion_fraction, mask_path) VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (iid, m.fov_fraction, m.mean_intensity, m.contrast, m.sharpness,
                         m.text_components, round(it["color_fraction"], 5), it["border_fraction"],
                         round(float(mask.mean()), 5) if mask is not None else None, mask_rel or None),
                    )
                    new_images += 1
                h, w = it["pixels"].shape
                manifest_rows.append({
                    "image_id": iid, "split": split_of[iid], "label": it["label"],
                    "cluster_id": cluster_of[iid], "width": w, "height": h, "path": rel,
                    "mask_path": mask_rel, "mask_sha256": mask_sha,
                })
            manifest_text, manifest_sha = versions.build_manifest(manifest_rows)
            vid = versions.version_id(manifest_sha)
            existing = conn.execute(
                "SELECT * FROM dataset_versions WHERE version=?", (vid,)
            ).fetchone()
            if existing:
                reused = True
                version_info = dict(existing)
            else:
                version_info = {
                    "version": vid, "run_id": run_id, "created_at": _now(),
                    "config_hash": cfg_hash, "manifest_sha256": manifest_sha,
                    "n_images": len(manifest_rows), "split_strategy": sp["strategy"],
                    "seed": int(sp["seed"]),
                }
                conn.execute(
                    "INSERT INTO dataset_versions(version, run_id, created_at, config_hash,"
                    " manifest_sha256, n_images, split_strategy, seed) VALUES (?,?,?,?,?,?,?,?)",
                    tuple(version_info[k] for k in (
                        "version", "run_id", "created_at", "config_hash", "manifest_sha256",
                        "n_images", "split_strategy", "seed")),
                )
                conn.executemany(
                    "INSERT INTO dataset_members(version, image_id, split, label, cluster_id)"
                    " VALUES (?,?,?,?,?)",
                    [(vid, r["image_id"], r["split"], r["label"], r["cluster_id"])
                     for r in manifest_rows],
                )
        conn.execute(
            "UPDATE runs SET status=?, finished_at=?, message=? WHERE run_id=?",
            (status, _now(), message + (" (dataset version unchanged)" if reused else ""), run_id),
        )

    # ---- 7. reports and version files -----------------------------------------------------
    totals = {
        "records": total, "accepted": len(unique), "quarantined": len(quarantined),
        "reject_pct": reject_pct, "max_reject_pct": chk["max_reject_pct"],
    }
    run_meta = {"run_id": run_id, "status": status, "message": message, "config_hash": cfg_hash,
                "dataset": cfg["dataset"]}
    qc_summary = {
        "distributions": {
            name: usqc.distribution([getattr(u["metrics"], name) for u in unique.values()])
            for name in ("fov_fraction", "mean_intensity", "contrast", "sharpness")
        },
        "flags": [(iid, f, d) for iid, fl in sorted(flags.items()) for f, d in fl],
        "keys": {iid: u["source_key"] for iid, u in unique.items()},
    }
    qr = report.quality_report(run_meta, check_rows, reject_rows, totals, qc_summary)
    (out / "reports").mkdir(parents=True, exist_ok=True)
    (out / "reports" / f"{run_id}.md").write_text(qr, encoding="utf-8")

    if status == "succeeded" and not reused:
        vdir = out / "versions" / version_info["version"]
        vdir.mkdir(parents=True, exist_ok=True)
        (vdir / "manifest.csv").write_text(manifest_text, encoding="utf-8")
        (vdir / "config.json").write_text(
            json.dumps(json.loads(config.config_json(cfg)), indent=2, sort_keys=True),
            encoding="utf-8",
        )
        (vdir / "quality_report.md").write_text(qr, encoding="utf-8")
        split_counts: dict[str, Counter] = {s: Counter() for s in splits.SPLITS}
        for r in manifest_rows:
            split_counts[r["split"]][r["label"]] += 1
        label_counts = Counter(r["label"] for r in manifest_rows)
        card = report.dataset_card(
            version_info, split_counts, label_counts, cfg,
            {"source_split_spill": spill,
             "no_patient": sum(1 for u in unique.values() if not u["patient_pseudo"])},
        )
        (vdir / "dataset_card.md").write_text(card, encoding="utf-8")

    return RunResult(
        run_id=run_id, status=status, message=message,
        version=version_info["version"] if version_info else None,
        reused_version=reused, records=total, accepted=len(unique),
        quarantined=len(quarantined), new_images=new_images, check_results=check_rows,
    )
