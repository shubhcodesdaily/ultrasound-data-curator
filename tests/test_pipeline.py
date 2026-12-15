"""Tests are named after the requirement they verify; docs/traceability.md maps them to the JD."""

from pathlib import Path

import numpy as np
import pytest
from conftest import make_cfg

from usdata import cli, config, curate, db, images, phi, splits, synth, trace


def rule_counts(res):
    return {c["rule"]: c for c in res.check_results}


def test_injected_defects_are_detected_exactly(cfg, expected):
    res = curate.run(cfg)
    r = rule_counts(res)
    assert res.status == "succeeded"
    assert res.records == expected["records"]
    assert r["readable"]["failed"] == expected["readable"]
    assert r["label_valid"]["failed"] == expected["label_valid"]
    assert r["not_flat"]["failed"] == expected["not_flat"]
    assert r["exact_duplicate"]["failed"] == expected["exact_duplicate"]
    assert r["conflicting_labels"]["failed"] == expected["conflicting_labels"]
    assert res.quarantined == 6
    assert res.accepted == expected["clean_unique"]


def test_near_duplicates_cluster_and_share_a_split(cfg):
    curate.run(cfg)
    conn = db.connect(Path(cfg["output"]["dir"]) / "usdata.db")
    rows = conn.execute(
        "SELECT cluster_id, COUNT(DISTINCT split) s, COUNT(*) n FROM dataset_members "
        "GROUP BY cluster_id HAVING n > 1"
    ).fetchall()
    assert len(rows) == 1 and rows[0]["n"] == 2
    assert all(r["s"] == 1 for r in rows)


def test_no_cluster_or_patient_spans_splits(cfg):
    curate.run(cfg)
    conn = db.connect(Path(cfg["output"]["dir"]) / "usdata.db")
    bad_patients = conn.execute(
        "SELECT i.patient_pseudo FROM dataset_members m JOIN images i USING(image_id) "
        "WHERE i.patient_pseudo IS NOT NULL GROUP BY i.patient_pseudo "
        "HAVING COUNT(DISTINCT m.split) > 1"
    ).fetchall()
    assert bad_patients == []


def test_splits_are_stratified(cfg):
    curate.run(cfg)
    conn = db.connect(Path(cfg["output"]["dir"]) / "usdata.db")
    rows = conn.execute(
        "SELECT split, label, COUNT(*) n FROM dataset_members GROUP BY split, label"
    ).fetchall()
    seen = {(r["split"], r["label"]) for r in rows}
    assert {(s, lab) for s in ("train", "val", "test") for lab in ("malignant", "benign")} <= seen


def test_rerun_is_idempotent(cfg):
    first = curate.run(cfg)
    second = curate.run(cfg)
    assert second.version == first.version
    assert second.reused_version and second.new_images == 0
    conn = db.connect(Path(cfg["output"]["dir"]) / "usdata.db")
    assert conn.execute("SELECT COUNT(*) FROM dataset_versions").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 2


def test_different_seed_gives_different_version(tmp_path, expected):
    a = curate.run(make_cfg(tmp_path))
    b = curate.run(make_cfg(tmp_path, splits={"seed": 99}))
    assert a.version != b.version


def test_same_input_and_seed_give_identical_manifest_in_a_fresh_output_dir(tmp_path, expected):
    first = curate.run(make_cfg(tmp_path))
    cfg2 = make_cfg(tmp_path)
    cfg2["output"]["dir"] = str(tmp_path / "out2")
    second = curate.run(cfg2)
    assert first.version == second.version
    m1 = (tmp_path / "out" / "versions" / first.version / "manifest.csv").read_bytes()
    m2 = (tmp_path / "out2" / "versions" / second.version / "manifest.csv").read_bytes()
    assert m1 == m2


def test_manifest_hash_matches_version(cfg):
    res = curate.run(cfg)
    conn = db.connect(Path(cfg["output"]["dir"]) / "usdata.db")
    v = conn.execute("SELECT * FROM dataset_versions").fetchone()
    manifest = Path(cfg["output"]["dir"]) / "versions" / res.version / "manifest.csv"
    import hashlib
    assert hashlib.sha256(manifest.read_bytes()).hexdigest() == v["manifest_sha256"]
    assert res.version == "v-" + v["manifest_sha256"][:10]


def test_identifiers_are_never_stored(cfg):
    curate.run(cfg)
    out = Path(cfg["output"]["dir"])
    for path in out.rglob("*"):
        if path.is_file() and path.suffix != ".png":
            blob = path.read_bytes()
            for needle in (b"Synthetic^Person", b"SYN-DCM", b"Fictional Test Hospital", b"19700101"):
                assert needle not in blob, f"{needle!r} leaked into {path}"
    conn = db.connect(out / "usdata.db")
    pseudo = conn.execute(
        "SELECT patient_pseudo FROM images WHERE patient_pseudo LIKE 'p_%'"
    ).fetchall()
    assert pseudo and all(r[0].startswith("p_") for r in pseudo)


def test_identifier_scan_reports_dicom_files(cfg, expected):
    r = rule_counts(curate.run(cfg))["identifiers_removed"]
    assert r["checked"] == expected["dicom"] and r["failed"] == expected["dicom"]
    assert r["status"] == "warn"


def test_pseudonym_is_stable_and_salt_dependent():
    assert phi.pseudonymise("A1", "s1") == phi.pseudonymise("A1", "s1")
    assert phi.pseudonymise("A1", "s1") != phi.pseudonymise("A1", "s2")
    assert phi.pseudonymise("", "s1") is None


def test_quality_gate_failure_builds_no_version(tmp_path, expected):
    cfg = make_cfg(tmp_path, checks={"max_reject_pct": 1.0})
    res = curate.run(cfg)
    assert res.status == "failed" and res.version is None
    out = Path(cfg["output"]["dir"])
    conn = db.connect(out / "usdata.db")
    assert conn.execute("SELECT COUNT(*) FROM dataset_versions").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM images").fetchone()[0] == 0
    assert conn.execute("SELECT status FROM runs").fetchone()[0] == "failed"
    assert conn.execute("SELECT COUNT(*) FROM rejects").fetchone()[0] > 0


def test_preserve_strategy_surfaces_source_leakage(tmp_path, expected):
    """The synthetic source splits put the same patient in several splits; 'preserve' must fail."""
    res = curate.run(make_cfg(tmp_path, splits={"strategy": "preserve"}))
    assert res.status == "failed"
    assert "span more than one split" in res.message


def test_trace_follows_an_image_back_to_its_source(cfg):
    res = curate.run(cfg)
    conn = db.connect(Path(cfg["output"]["dir"]) / "usdata.db")
    info = trace.trace_image(conn, "img/p001_0.png")
    assert info["observations"][0]["status"] == "accepted"
    assert info["versions"][0]["version"] == res.version
    rejected = trace.trace_image(conn, "img/blank.png")
    assert rejected["image_id"] is None
    assert {r["rule"] for r in rejected["rejects"]} == {"not_flat", "not_saturated", "fov_coverage"}
    ver = trace.trace_version(conn, res.version)
    assert sum(ver["splits"].values()) == ver["n_images"]
    assert ver["source_files"][0]["uri"] == "labels.csv"


def test_health_reports_latest_run(cfg):
    curate.run(cfg)
    conn = db.connect(Path(cfg["output"]["dir"]) / "usdata.db")
    h = trace.health(conn)
    assert h["status"] == "succeeded" and h["latest_version"]["n_images"] == 94


def test_cli_end_to_end(tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert cli.main(["synth", "--out", "in"]) == 0
    cfg_text = (Path(__file__).parent.parent / "configs" / "synthetic.yaml").read_text()
    (tmp_path / "c.yaml").write_text(cfg_text.replace("demo_input", "in").replace("demo_output", "out"))
    assert cli.main(["run", "-c", "c.yaml"]) == 0
    assert cli.main(["health", "-c", "c.yaml"]) == 0
    assert cli.main(["trace", "-c", "c.yaml", "img/dcm_0.dcm"]) == 0
    assert "p_" in capsys.readouterr().out
    assert cli.main(["trace", "-c", "c.yaml", "nonexistent"]) == 1


def test_missing_input_is_a_clean_error(tmp_path, capsys):
    cfg_file = tmp_path / "c.yaml"
    cfg_file.write_text(
        "source: {type: folder, path: does_not_exist}\nlabels: {a: a}\n"
        f"output: {{dir: {tmp_path / 'o'}}}\n"
    )
    assert cli.main(["run", "-c", str(cfg_file)]) == 2
    assert "labels.csv not found" in capsys.readouterr().err


def test_bad_config_rejected(tmp_path):
    with pytest.raises(config.ConfigError):
        config.resolve({"source": {"type": "folder", "path": "x"},
                        "splits": {"ratios": {"train": 0.5, "val": 0.1, "test": 0.1}}})
    with pytest.raises(config.ConfigError):
        config.resolve({"source": {"type": "ftp", "path": "x"}})


def test_dhash_survives_small_perturbation_not_a_different_image():
    rng = np.random.default_rng(1)
    a = synth._speckle_image(rng, True)
    b = np.clip(a.astype(int) + 2, 0, 255).astype(np.uint8)
    c = synth._speckle_image(rng, False)
    assert images.hamming(images.dhash(a), images.dhash(b)) <= 4
    assert images.hamming(images.dhash(a), images.dhash(c)) > 4


def test_split_groups_merge_cluster_and_patient():
    members = [
        {"image_id": "a", "cluster_id": 0, "patient_pseudo": "p1", "label": "x"},
        {"image_id": "b", "cluster_id": 1, "patient_pseudo": "p1", "label": "x"},
        {"image_id": "c", "cluster_id": 0, "patient_pseudo": None, "label": "x"},
        {"image_id": "d", "cluster_id": 2, "patient_pseudo": None, "label": "x"},
    ]
    g = splits.build_groups(members)
    assert g["a"] == g["b"] == g["c"] != g["d"]


def test_medmnist_npz_adapter(tmp_path):
    rng = np.random.default_rng(0)

    def part(n):
        return rng.integers(0, 255, (n, 28, 28), dtype=np.uint8), rng.integers(0, 2, (n, 1))

    arrays = {}
    for s, n in (("train", 30), ("val", 6), ("test", 12)):
        arrays[f"{s}_images"], arrays[f"{s}_labels"] = part(n)
    arrays["train_images"][1] = arrays["train_images"][0]  # injected exact duplicate
    arrays["train_labels"][1] = arrays["train_labels"][0]
    np.savez(tmp_path / "breastmnist.npz", **arrays)
    cfg = config.resolve({
        "dataset": "fake_mnist",
        "source": {"type": "npz_mnist", "path": str(tmp_path / "breastmnist.npz")},
        "labels": {0: "malignant", 1: "normal_or_benign"},
        "checks": {"min_size": 16, "max_reject_pct": 10.0},
        "output": {"dir": str(tmp_path / "out")},
    })
    res = curate.run(cfg)
    assert res.records == 48 and res.status == "succeeded"
    assert rule_counts(res)["exact_duplicate"]["failed"] == 1
    assert rule_counts(res)["patient_id_present"]["failed"] == res.accepted  # honest warning


def test_md5_mismatch_is_refused(tmp_path):
    np.savez(tmp_path / "x.npz", train_images=np.zeros((1, 28, 28), np.uint8),
             train_labels=np.zeros((1, 1), int), val_images=np.zeros((0, 28, 28), np.uint8),
             val_labels=np.zeros((0, 1), int), test_images=np.zeros((0, 28, 28), np.uint8),
             test_labels=np.zeros((0, 1), int))
    cfg = config.resolve({
        "source": {"type": "npz_mnist", "path": str(tmp_path / "x.npz"), "expected_md5": "0" * 32},
        "labels": {0: "a", 1: "b"}, "output": {"dir": str(tmp_path / "o")},
    })
    from usdata import sources
    with pytest.raises(sources.SourceError, match="MD5 mismatch"):
        curate.run(cfg)
