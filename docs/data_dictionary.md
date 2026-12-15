# Data dictionary and quality rules

## Tables (SQLite; standard SQL, portable to PostgreSQL)

| Table | Purpose | Key |
|---|---|---|
| `runs` | One row per pipeline run: status, config hash, full config | `run_id` |
| `source_files` | SHA-256 and size of every input file per run | `(run_id, uri)` |
| `images` | One row per distinct image, content-addressed by pixel hash | `image_id` |
| `observations` | One row per source record per run: accepted or quarantined | `(run_id, source_key)` |
| `check_results` | Every rule's checked/failed counts and status per run | `(run_id, rule)` |
| `rejects` | Each quarantine reason per source record | none |
| `dataset_versions` | A published dataset: manifest hash, split strategy, seed | `version` |
| `image_metrics` | Ultrasound QC measurements per distinct image (field of view, brightness, contrast, sharpness, text components, colour, border, lesion fraction, mask path) | `image_id` |
| `qc_flags` | Per-run flags raised for an image (some are relative to that run's population) | `(run_id, image_id, flag)` |
| `dataset_members` | Which image is in which split of which version | `(version, image_id)` |

`image_id` is the SHA-256 of image shape plus pixel bytes. The same pixels always get the same id.

## Rules

| Rule | Severity | Meaning |
|---|---|---|
| `readable` | error | File decodes. |
| `min_dimensions` | error | Width and height at least `checks.min_size`. |
| `channel_count` | error | Channels equal `checks.expected_channels`. |
| `not_flat` | error | Pixel standard deviation at least `checks.min_std`. |
| `not_saturated` | error | Share of pixels at 0 or 255 is at most `checks.max_saturated_fraction`. |
| `label_valid` | error | Label is present and in the configured label set. |
| `exact_duplicate` | error | Same pixels as an earlier record with the same label; later copies are quarantined. |
| `conflicting_labels` | error | Same pixels with different labels; every copy is quarantined. |
| `identifiers_removed` | warn | DICOM files that carried identifying tags. Tags are never stored. |
| `patient_id_present` | warn | Images with no patient id, so patient-level leakage cannot be checked. |
| `near_duplicate_label_conflict` | warn | Near-duplicate cluster whose members have different labels. |
| `near_duplicate_cluster` | info | Images belonging to a near-duplicate cluster (64-bit dHash, Hamming distance within `checks.near_dup_hamming`). |
| `no_split_leakage` | error | No near-duplicate cluster or patient appears in more than one split. |

### Ultrasound and mask rules

| Rule | Severity | Meaning |
|---|---|---|
| `fov_coverage` | error | The imaged region (largest bright blob, holes filled) covers at least `checks.min_fov_fraction` of the frame. |
| `mask_matches_image` | error | A lesion mask exists, can be read, and has the same size as the image (after any border crop). |
| `mask_label_consistent` | warn | Labels in `masks.empty_labels` (for example `normal`) have an empty mask; all others have a non-empty mask. |
| `color_annotation` | warn | More than `checks.color_annotation_fraction` of pixels are coloured (calipers, markers). |
| `burned_in_text_suspected` | warn | At least `checks.min_text_components` glyph-sized near-white components sit on one text line. A heuristic, not OCR. |
| `quality_outlier` | warn | Sharpness (Laplacian variance, log), contrast or mean intensity is a robust outlier (median/MAD z-score above `checks.outlier_z`) among this run's images. Needs 20 or more images. |
| `black_borders` | info | More than `checks.border_info_fraction` of the frame is black border. Borders are removed only if `preprocess.crop_borders` is on. |

Cropping borders happens before hashing, so the same image with and without a black frame is
recognised as a duplicate. Masks are cropped with the image so they stay aligned. The manifest
records `mask_sha256`, so changing only a mask produces a new dataset version.

Error rules quarantine records. If the quarantined share exceeds `checks.max_reject_pct`, or any
leakage remains, the run is marked `failed` and **no dataset version is built**.
