"""Ultrasound QC and lesion-mask tests on a BUSI-shaped synthetic folder (not real ultrasound)."""

import copy
import shutil
from pathlib import Path

import numpy as np
import pytest
import yaml
from PIL import Image

from usdata import curate, db, images, synth, trace, usqc

CONFIGS = Path(__file__).parent.parent / "configs"


def busi_cfg(tmp_path, **overrides):
    from usdata import config

    with open(CONFIGS / "synthetic_busi.yaml") as fh:
        raw = yaml.safe_load(fh)
    raw["source"]["path"] = str(tmp_path / "busi")
    raw["output"]["dir"] = str(tmp_path / "out")
    for section, values in overrides.items():
        raw[section].update(copy.deepcopy(values))
    return config.resolve(raw)


@pytest.fixture
def busi(tmp_path):
    expected = synth.generate_busi_like(tmp_path / "busi")
    return busi_cfg(tmp_path), expected


def flags_by_key(cfg, run_id):
    conn = db.connect(Path(cfg["output"]["dir"]) / "usdata.db")
    rows = conn.execute(
        "SELECT o.source_key, f.flag FROM qc_flags f JOIN observations o "
        "ON o.image_id = f.image_id AND o.run_id = f.run_id WHERE f.run_id=?", (run_id,)
    ).fetchall()
    out: dict[str, set] = {}
    for r in rows:
        out.setdefault(r["source_key"], set()).add(r["flag"])
    return out


def test_busi_adapter_reads_folders_and_masks(busi):
    cfg, expected = busi
    res = curate.run(cfg)
    assert res.records == expected["records"]
    assert res.status == "succeeded"


def test_mask_problems_quarantine_the_record(busi):
    cfg, expected = busi
    res = curate.run(cfg)
    conn = db.connect(Path(cfg["output"]["dir"]) / "usdata.db")
    rows = conn.execute(
        "SELECT source_key, detail FROM rejects WHERE rule='mask_matches_image' ORDER BY source_key"
    ).fetchall()
    assert [r["source_key"] for r in rows] == [expected["mask_size_mismatch"], expected["mask_missing"]]
    assert "differs from image" in rows[0]["detail"] and "no mask file" in rows[1]["detail"]
    assert res.quarantined == 3  # two mask failures + one exact duplicate


def test_normal_with_lesion_and_lesion_with_empty_mask_are_flagged_not_dropped(busi):
    cfg, expected = busi
    res = curate.run(cfg)
    flags = flags_by_key(cfg, res.run_id)
    assert "mask_label_consistent" in flags[expected["normal_with_lesion"]]
    assert "mask_label_consistent" in flags[expected["lesion_class_empty_mask"]]


def test_burned_in_text_colour_marks_and_blur_are_flagged(busi):
    cfg, expected = busi
    res = curate.run(cfg)
    flags = flags_by_key(cfg, res.run_id)
    for key in expected["text_flagged"]:
        assert "burned_in_text_suspected" in flags[key], key
    assert "color_annotation" in flags[expected["color_flagged"][0]]
    assert "quality_outlier" in flags[expected["blurred"]]


def test_clean_images_are_not_flagged_for_text_or_colour(busi):
    cfg, expected = busi
    res = curate.run(cfg)
    flags = flags_by_key(cfg, res.run_id)
    noisy = {k for k, v in flags.items() if v & {"burned_in_text_suspected", "color_annotation"}}
    assert noisy == set(expected["text_flagged"]) | set(expected["color_flagged"])


def test_black_borders_are_cropped_and_mask_stays_aligned(busi):
    cfg, expected = busi
    curate.run(cfg)
    out = Path(cfg["output"]["dir"])
    conn = db.connect(out / "usdata.db")
    row = conn.execute(
        "SELECT i.width, i.height, i.stored_path, m.mask_path, m.border_fraction FROM images i "
        "JOIN image_metrics m USING(image_id) JOIN observations o USING(image_id) "
        "WHERE o.source_key=?", (expected["border_flagged"][0],)
    ).fetchone()
    assert row["border_fraction"] > 0.3
    assert (row["width"], row["height"]) == (96, 96) or max(row["width"], row["height"]) < 100
    img = Image.open(out / row["stored_path"])
    mask = Image.open(out / row["mask_path"])
    assert img.size == mask.size


def test_padded_copy_dedupes_only_when_cropping_is_on(tmp_path):
    synth.generate_busi_like(tmp_path / "busi")
    src = tmp_path / "busi" / "benign"
    arr = np.asarray(Image.open(src / "benign (7).png"))
    Image.fromarray(np.pad(arr, ((12, 12), (12, 12), (0, 0)))).save(src / "benign (22).png")
    m = np.asarray(Image.open(src / "benign (7)_mask.png"))
    Image.fromarray(np.pad(m, 12)).save(src / "benign (22)_mask.png")

    on = curate.run(busi_cfg(tmp_path))
    dup_on = {c["rule"]: c["failed"] for c in on.check_results}["exact_duplicate"]
    shutil.rmtree(tmp_path / "out")
    off = curate.run(busi_cfg(tmp_path, preprocess={"crop_borders": False}))
    dup_off = {c["rule"]: c["failed"] for c in off.check_results}["exact_duplicate"]
    assert dup_on == dup_off + 1


def test_rgb_files_are_rejected_unless_explicitly_allowed(tmp_path):
    synth.generate_busi_like(tmp_path / "busi")
    res = curate.run(busi_cfg(tmp_path, checks={"allow_rgb_as_gray": False}))
    assert res.status == "failed"
    assert {c["rule"]: c["failed"] for c in res.check_results}["channel_count"] > 40


def test_changing_only_a_mask_changes_the_version(tmp_path):
    synth.generate_busi_like(tmp_path / "busi")
    first = curate.run(busi_cfg(tmp_path))
    mask_file = tmp_path / "busi" / "malignant" / "malignant (9)_mask.png"
    arr = np.asarray(Image.open(mask_file)).copy()
    arr[:5, :5] = 255
    Image.fromarray(arr).save(mask_file)
    second = curate.run(busi_cfg(tmp_path))
    assert first.version != second.version


def test_trace_shows_metrics_and_flags(busi):
    cfg, expected = busi
    curate.run(cfg)
    conn = db.connect(Path(cfg["output"]["dir"]) / "usdata.db")
    info = trace.trace_image(conn, expected["color_flagged"][0])
    assert info["metrics"]["color_fraction"] > 0
    assert {f["flag"] for f in info["qc_flags"]} == {"color_annotation"}


def test_quality_report_lists_flagged_images(busi):
    cfg, expected = busi
    res = curate.run(cfg)
    text = (Path(cfg["output"]["dir"]) / "reports" / f"{res.run_id}.md").read_text()
    assert "Ultrasound QC summary" in text
    assert expected["color_flagged"][0] in text


def test_trim_black_borders_and_flat_image():
    a = np.zeros((20, 30), np.uint8)
    a[5:15, 8:25] = 100
    trimmed, box = images.trim_black_borders(a)
    assert trimmed.shape == (10, 17) and box == (5, 15, 8, 25)
    flat, _ = images.trim_black_borders(np.zeros((10, 10), np.uint8))
    assert flat.shape == (10, 10)


def test_robust_outliers_need_a_population():
    assert usqc.robust_outliers({str(i): float(i) for i in range(10)}, 3.0) == {}
    values = {str(i): 100.0 + (i % 5) for i in range(40)}
    values["x"] = 1000.0
    assert set(usqc.robust_outliers(values, 5.0)) == {"x"}
    assert usqc.robust_outliers({str(i): 5.0 for i in range(40)}, 3.0) == {}


def test_field_of_view_ignores_dark_corners():
    pixels = np.zeros((100, 100), np.uint8)
    yy, xx = np.mgrid[0:100, 0:100]
    pixels[((xx - 50) ** 2 + (yy - 50) ** 2) < 40**2] = 90
    fov = usqc.field_of_view(pixels)
    assert 0.48 < fov.mean() < 0.58  # true disc is 0.503; smoothing grows the edge by ~2 px
    assert not fov[0, 0]


def add_conflicting_near_duplicate(tmp_path):
    """benign (8) re-filed under malignant with a tiny brightness change: same scan, other label."""
    synth.generate_busi_like(tmp_path / "busi")
    arr = np.asarray(Image.open(tmp_path / "busi" / "benign" / "benign (8).png")).astype(np.int16)
    Image.fromarray(np.clip(arr + 2, 0, 255).astype(np.uint8)).save(
        tmp_path / "busi" / "malignant" / "malignant (30).png")
    shutil.copy(tmp_path / "busi" / "benign" / "benign (8)_mask.png",
                tmp_path / "busi" / "malignant" / "malignant (30)_mask.png")


def rule_row(res, rule):
    return {c["rule"]: c for c in res.check_results}[rule]


def test_conflicting_near_duplicates_warn_by_default(tmp_path):
    add_conflicting_near_duplicate(tmp_path)
    res = curate.run(busi_cfg(tmp_path))
    row = rule_row(res, "near_duplicate_label_conflict")
    assert row["failed"] == 1 and row["status"] == "warn" and row["severity"] == "warn"
    conn = db.connect(tmp_path / "out" / "usdata.db")
    assert conn.execute(
        "SELECT COUNT(*) FROM rejects WHERE rule='near_duplicate_label_conflict'").fetchone()[0] == 0


def test_conflicting_near_duplicates_can_be_quarantined(tmp_path):
    add_conflicting_near_duplicate(tmp_path)
    cfg = busi_cfg(tmp_path, checks={"near_dup_conflict_action": "quarantine"})
    res = curate.run(cfg)
    row = rule_row(res, "near_duplicate_label_conflict")
    assert row["failed"] == 1 and row["status"] == "fail" and row["severity"] == "error"
    conn = db.connect(Path(cfg["output"]["dir"]) / "usdata.db")
    keys = {r[0] for r in conn.execute(
        "SELECT source_key FROM rejects WHERE rule='near_duplicate_label_conflict'")}
    assert keys == {"benign/benign (8).png", "malignant/malignant (30).png"}
    members = {r[0] for r in conn.execute(
        "SELECT o.source_key FROM dataset_members m JOIN observations o USING(image_id) "
        "WHERE m.version=?", (res.version,))}
    assert not keys & members  # neither copy reaches the published dataset


def test_dataset_card_says_not_applicable_without_source_splits(busi):
    cfg, _ = busi
    res = curate.run(cfg)
    card = (Path(cfg["output"]["dir"]) / "versions" / res.version / "dataset_card.md").read_text()
    assert "not applicable (the source has no predefined splits)" in card


def test_invalid_conflict_action_is_rejected(tmp_path):
    from usdata import config

    with pytest.raises(config.ConfigError):
        busi_cfg(tmp_path, checks={"near_dup_conflict_action": "ignore"})
    assert config.DEFAULTS["checks"]["near_dup_conflict_action"] == "warn"    
