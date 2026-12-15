# Ultrasound Data Curator

[![CI](https://github.com/shubhcodesdaily/ultrasound-data-curator/actions/workflows/ci.yml/badge.svg)](https://github.com/shubhcodesdaily/ultrasound-data-curator/actions/workflows/ci.yml)

**A pipeline that turns messy ultrasound images into trusted, traceable training sets for machine learning.**

It checks every image against documented quality rules, quarantines the bad ones with a reason, splits the rest into train/validation/test sets without leakage, and records where every image came from.

> Not a medical device. This is a data-engineering project built on a public research dataset, with no clinical or regulatory claim.

---

## Business problem

Teams that train ML models on ultrasound often cannot trust their data:

- The same image can appear twice, sometimes with **different labels**.
- Near-copies of one scan can end up in both the training and test sets, which **inflates accuracy**.
- Images can carry on-screen text or measurement marks, and lesion masks can be missing or wrong.
- Months later, nobody can say **which images a model was trained on**.

## Action: what I built

I built a command-line pipeline (`usdata`) that does the following:

1. **Load** images, labels and lesion masks (BUSI folders, MedMNIST files, or any folder with a `labels.csv`).
2. **Check** every record against 20 documented rules, including ultrasound-specific image QC.
3. **Quarantine** failures with the rule and reason, instead of silently dropping them.
4. **Split** the clean data by class, keeping near-duplicates together so test images never leak into training.
5. **Stop** if too much data fails. The run is marked failed and no dataset is built.
6. **Publish** a versioned dataset with a manifest, a dataset card and a quality report. Everything is traceable in SQL.

---

## Result: what it found on real data (BUSI breast ultrasound)

I ran the pipeline on the public BUSI dataset. It turned 780 raw images into a checked, versioned dataset of 762 images, and it surfaced problems that are easy to miss when training a model:

| | |
|---|---|
| Images read | 780 |
| Accepted / quarantined | **762 / 18** (2.3%) |
| Identical image filed under two different labels | **1 pair** (`benign (433)` and `malignant (145)`) |
| Near-identical images with conflicting labels | **7 groups, 16 images** |
| Images with at least one near-duplicate | **289 of 778 (about 37%)** |
| Published dataset | `v-0f64277374`: 762 images, split 534 / 76 / 152 (train / val / test) |
| Lesion masks | No missing, wrong-size or label-contradicting masks |
| Flagged for human review | 21 possible on-screen text, 11 colour marks |

Full report: [docs/example_quality_report.md](docs/example_quality_report.md).

**What this means:** with a plain random split, a model trained on the raw data would be given the same image with two different answers, and could be tested on near-copies of images it had already seen. The pipeline removed or grouped these problems before any model saw the data, and every decision is recorded and traceable.

**How to read these numbers**

- Near-duplicates are images within 4 bits (of 64) of each other under a perceptual hash. A sample of pairs I checked by eye looked like the same scan.
- The text and colour flags are heuristics for a human to review. Roughly half of the text flags showed real text.
- BUSI has no patient IDs, so patient-level leakage could not be checked.
- These are findings about the copy of the dataset I downloaded.

---

## Quick start

Requires Python 3.10 or newer.

```bash
git clone https://github.com/shubhcodesdaily/ultrasound-data-curator.git
cd ultrasound-data-curator
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
python -m pytest -q
```

**Try it offline on synthetic data** (generated noise shaped like ultrasound, with defects added on purpose):

```bash
usdata synth --kind busi --out demo_busi
usdata run -c configs/synthetic_busi.yaml
```

## Run it on BUSI

The dataset is **not included** here. Download it yourself and check its terms first. Original paper:
[Al-Dhabyani et al., 2020](https://doi.org/10.1016/j.dib.2019.104863). It is also posted on Kaggle, for example
[this copy](https://www.kaggle.com/datasets/subhajournal/busi-breast-ultrasound-images-dataset) (a third-party upload).

1. Unzip it so you have a folder that directly contains `benign/`, `malignant/` and `normal/`.
2. In `configs/busi.yaml`, set `source.path` to that folder.
3. Run:

```bash
usdata run -c configs/busi.yaml
usdata health -c configs/busi.yaml
python scripts/inspect_busi.py --out data/busi    # picture sheets to check findings by eye
```

## Commands

| Command | What it does |
|---|---|
| `usdata run -c CONFIG` | Check, split and version a dataset. Exit code 0 = succeeded, 1 = quality gate failed, 2 = input or config error. |
| `usdata health -c CONFIG` | Show the latest run: status, rule results, rejected records. |
| `usdata trace -c CONFIG TARGET` | Show where an image came from. TARGET can be an image id, a file name like `benign/benign (433).png`, or a version. |
| `usdata synth [--kind busi] --out DIR` | Generate synthetic demo data. |

---

## The quality rules

| Group | Rules |
|---|---|
| File and label | `readable`, `min_dimensions`, `channel_count`, `not_flat`, `not_saturated`, `label_valid` |
| Duplicates | `exact_duplicate`, `conflicting_labels`, `near_duplicate_cluster`, `near_duplicate_label_conflict` |
| Ultrasound QC | `fov_coverage`, `black_borders`, `burned_in_text_suspected`, `color_annotation`, `quality_outlier` |
| Lesion masks | `mask_matches_image`, `mask_label_consistent` |
| Privacy | `identifiers_removed`, `patient_id_present` |
| Splits | `no_split_leakage` |

Errors quarantine the record, warnings are only reported, and info rules describe the data. Details for every rule are in [docs/data_dictionary.md](docs/data_dictionary.md).

## What you get after a run

```
<output folder>/
  usdata.db                  SQL database: lineage, rule results, rejects, versions
  images/, masks/            curated images and lesion masks
  reports/<run_id>.md        quality report for the run
  versions/<version>/
    manifest.csv             image id, split, label, paths
    dataset_card.md          provenance, class balance, limitations
    quality_report.md        report from the run that built it
    config.json              the exact settings used
```

The same input, settings and seed always produce the same version id.

## Design choices

- **Images are identified by a hash of their pixels,** so duplicates are exact and ids are stable.
- **Near-duplicates and same-patient images always share a split.** Splits are stratified by class and repeatable.
- **Conflicting labels are quarantined, not guessed.** A model cannot learn from contradictory targets.
- **Black borders are cropped before comparing images,** so a padded copy of a scan is still caught.
- **Rerunning is safe.** It never duplicates images or versions.
- **The SQL is standard,** so the schema ports from SQLite to PostgreSQL.

## Tech

Python 3.10+, SQL (SQLite), NumPy, SciPy, Pillow, pydicom, PyYAML, pytest, ruff, GitHub Actions.

## Project layout

```
src/usdata/    the pipeline (loading, rules, ultrasound QC, splitting, versioning, CLI)
configs/       settings for BUSI, BreastMNIST and the synthetic demos
scripts/       inspect_busi.py, which builds picture sheets for human review
docs/          data dictionary, runbook, requirements-to-tests table, limitations
tests/         41 tests
```

## Limitations

- **Not a medical device,** and nothing here is clinically validated.
- **The ultrasound checks are heuristics,** tuned on synthetic images and spot-checked on BUSI. Use the flags to decide what to look at, not what to delete. Thresholds need review on any new dataset.
- **Text detection is not OCR.** It finds rows of character-sized white blobs, misses faint text, and flags some images wrongly.
- **No patient IDs in BUSI,** so patient-level leakage cannot be checked there.
- **Near-duplicate detection** finds copies and light edits, not the same lesion scanned from another angle. Because groups link transitively, conflicting-label quarantine can remove look-alikes along with true copies.
- **DICOM support is tested on synthetic files only,** not real scanner output.
- **Scale:** images are processed in memory, which suits thousands of images, not millions.

More detail: [docs/limitations.md](docs/limitations.md).

## Credit and licence

Dataset: Al-Dhabyani W, Gomaa M, Khaled H, Fahmy A. *Dataset of breast ultrasound images.* Data in Brief. 2020;28:104863. DOI [10.1016/j.dib.2019.104863](https://doi.org/10.1016/j.dib.2019.104863). The images are not redistributed here.

Code: [MIT Licence](LICENSE). The dataset has its own terms.

Author: Shubh Keshri
