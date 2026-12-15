# Data quality report: busi

- Run: `run-20261215T041039-4098df`
- Status: **succeeded**
- Config hash: `b8d700eda83adeaf`
- Source records: 780
- Accepted unique images: 762
- Quarantined records: 18 (2.31%, gate 5.0%)

> ok

## Rule results

| Rule | Severity | Checked | Failed | Failed % | Status |
|---|---|---:|---:|---:|---|
| readable | error | 780 | 0 | 0.00 | PASS |
| min_dimensions | error | 780 | 0 | 0.00 | PASS |
| channel_count | error | 780 | 0 | 0.00 | PASS |
| not_flat | error | 780 | 0 | 0.00 | PASS |
| not_saturated | error | 780 | 0 | 0.00 | PASS |
| label_valid | error | 780 | 0 | 0.00 | PASS |
| exact_duplicate | error | 780 | 0 | 0.00 | PASS |
| conflicting_labels | error | 780 | 2 | 0.26 | FAIL |
| identifiers_removed | warn | 0 | 0 | 0.00 | PASS |
| patient_id_present | warn | 762 | 762 | 100.00 | WARN |
| near_duplicate_label_conflict | error | 130 | 7 | 5.38 | FAIL |
| near_duplicate_cluster | info | 778 | 289 | 37.15 | PASS |
| no_split_leakage | error | 612 | 0 | 0.00 | PASS |
| fov_coverage | error | 780 | 0 | 0.00 | PASS |
| mask_matches_image | error | 780 | 0 | 0.00 | PASS |
| mask_label_consistent | warn | 762 | 0 | 0.00 | PASS |
| color_annotation | warn | 762 | 11 | 1.44 | WARN |
| burned_in_text_suspected | warn | 762 | 21 | 2.76 | WARN |
| quality_outlier | warn | 762 | 0 | 0.00 | PASS |
| black_borders | info | 762 | 11 | 1.44 | PASS |

## Quarantined records by rule

| Rule | Records |
|---|---:|
| conflicting_labels | 2 |
| near_duplicate_label_conflict | 16 |

First 20 examples:

- `benign/benign (131).png`: near_duplicate_label_conflict (near-duplicate of an image with a different label)
- `benign/benign (164).png`: near_duplicate_label_conflict (near-duplicate of an image with a different label)
- `benign/benign (269).png`: near_duplicate_label_conflict (near-duplicate of an image with a different label)
- `benign/benign (333).png`: near_duplicate_label_conflict (near-duplicate of an image with a different label)
- `benign/benign (399).png`: near_duplicate_label_conflict (near-duplicate of an image with a different label)
- `benign/benign (406).png`: near_duplicate_label_conflict (near-duplicate of an image with a different label)
- `benign/benign (42).png`: near_duplicate_label_conflict (near-duplicate of an image with a different label)
- `benign/benign (433).png`: conflicting_labels (same pixel content as another record)
- `benign/benign (437).png`: near_duplicate_label_conflict (near-duplicate of an image with a different label)
- `benign/benign (85).png`: near_duplicate_label_conflict (near-duplicate of an image with a different label)
- `malignant/malignant (145).png`: conflicting_labels (same pixel content as another record)
- `malignant/malignant (51).png`: near_duplicate_label_conflict (near-duplicate of an image with a different label)
- `malignant/malignant (52).png`: near_duplicate_label_conflict (near-duplicate of an image with a different label)
- `malignant/malignant (77).png`: near_duplicate_label_conflict (near-duplicate of an image with a different label)
- `malignant/malignant (93).png`: near_duplicate_label_conflict (near-duplicate of an image with a different label)
- `malignant/malignant (94).png`: near_duplicate_label_conflict (near-duplicate of an image with a different label)
- `normal/normal (1).png`: near_duplicate_label_conflict (near-duplicate of an image with a different label)
- `normal/normal (34).png`: near_duplicate_label_conflict (near-duplicate of an image with a different label)

## Ultrasound QC summary (accepted unique images)

| Metric | Min | P5 | Median | P95 | Max |
|---|---:|---:|---:|---:|---:|
| fov_fraction | 0.267 | 0.678 | 0.999 | 1.000 | 1.000 |
| mean_intensity | 35.198 | 55.308 | 88.124 | 119.447 | 169.716 |
| contrast | 27.662 | 34.119 | 50.156 | 63.893 | 74.470 |
| sharpness | 36.146 | 52.860 | 116.348 | 479.101 | 955.338 |

Flagged for human review: 32 image(s). Flags are heuristics, not diagnoses; open the files and decide.

- `benign/benign (136).png`: burned_in_text_suspected (5 glyph-like components in a row)
- `benign/benign (18).png`: burned_in_text_suspected (5 glyph-like components in a row)
- `benign/benign (4).png`: burned_in_text_suspected (9 glyph-like components in a row)
- `malignant/malignant (129).png`: burned_in_text_suspected (6 glyph-like components in a row)
- `benign/benign (2).png`: burned_in_text_suspected (12 glyph-like components in a row)
- `benign/benign (321).png`: burned_in_text_suspected (9 glyph-like components in a row)
- `malignant/malignant (25).png`: burned_in_text_suspected (5 glyph-like components in a row)
- `benign/benign (261).png`: color_annotation (0.0102 of pixels coloured)
- `malignant/malignant (35).png`: burned_in_text_suspected (5 glyph-like components in a row)
- `benign/benign (6).png`: color_annotation (0.0120 of pixels coloured)
- `benign/benign (266).png`: burned_in_text_suspected (11 glyph-like components in a row)
- `benign/benign (298).png`: burned_in_text_suspected (6 glyph-like components in a row)
- `malignant/malignant (11).png`: burned_in_text_suspected (5 glyph-like components in a row)
- `benign/benign (240).png`: color_annotation (0.0109 of pixels coloured)
- `malignant/malignant (196).png`: color_annotation (0.0075 of pixels coloured)
- `malignant/malignant (128).png`: burned_in_text_suspected (6 glyph-like components in a row)
- `benign/benign (292).png`: burned_in_text_suspected (5 glyph-like components in a row)
- `malignant/malignant (63).png`: burned_in_text_suspected (5 glyph-like components in a row)
- `benign/benign (247).png`: burned_in_text_suspected (5 glyph-like components in a row)
- `benign/benign (255).png`: color_annotation (0.0117 of pixels coloured)
- `benign/benign (319).png`: burned_in_text_suspected (6 glyph-like components in a row)
- `benign/benign (323).png`: color_annotation (0.0141 of pixels coloured)
- `benign/benign (152).png`: burned_in_text_suspected (6 glyph-like components in a row)
- `benign/benign (330).png`: color_annotation (0.0030 of pixels coloured)
- `benign/benign (277).png`: color_annotation (0.0159 of pixels coloured)
- `malignant/malignant (197).png`: burned_in_text_suspected (5 glyph-like components in a row)
- `benign/benign (174).png`: burned_in_text_suspected (5 glyph-like components in a row)
- `benign/benign (13).png`: color_annotation (0.0036 of pixels coloured)
- `benign/benign (367).png`: burned_in_text_suspected (9 glyph-like components in a row)
- `benign/benign (3).png`: burned_in_text_suspected (8 glyph-like components in a row)
