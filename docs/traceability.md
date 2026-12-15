# Requirement traceability

Maps each need of an ML-data-engineering role to the component that meets it and the test that
verifies it. A test (`tests/test_docs.py`) fails if a test named here no longer exists.

| # | Need | Component | Verified by |
|---|---|---|---|
| 1 | Ingest, clean and prepare datasets for ML | `sources.py`, `checks.py`, `curate.py` | `test_injected_defects_are_detected_exactly`, `test_medmnist_npz_adapter` |
| 2 | Reject or quarantine bad data, not silently drop it | `rejects` table, quality report | `test_quality_gate_failure_builds_no_version`, `test_trace_follows_an_image_back_to_its_source` |
| 3 | Avoid train/test leakage | `splits.py`, near-duplicate clustering | `test_near_duplicates_cluster_and_share_a_split`, `test_no_cluster_or_patient_spans_splits`, `test_preserve_strategy_surfaces_source_leakage` |
| 4 | Reproducible, versioned datasets | `versions.py`, content-addressed images | `test_rerun_is_idempotent`, `test_same_input_and_seed_give_identical_manifest_in_a_fresh_output_dir`, `test_manifest_hash_matches_version`, `test_different_seed_gives_different_version` |
| 5 | Traceability from model input back to source | `trace.py`, lineage schema | `test_trace_follows_an_image_back_to_its_source` |
| 6 | Reliability: fail loudly, health visibility | quality gate, `usdata health` | `test_health_reports_latest_run`, `test_missing_input_is_a_clean_error` |
| 7 | Medical image data handling (DICOM input) | `images.py`, `phi.py` | `test_identifier_scan_reports_dicom_files`, `test_identifiers_are_never_stored`, `test_pseudonym_is_stable_and_salt_dependent` |
| 8 | Internal tool other engineers can use | `usdata` CLI | `test_cli_end_to_end` |
| 9 | Documentation and controlled records | `docs/`, dataset card, quality report | this table, `test_docs_reference_existing_tests` |
| 10 | Stratified, balanced splits | `splits.py` | `test_splits_are_stratified` |
| 11 | Ultrasound image QC (sector, overlays, text, sharpness) | `usqc.py`, ultrasound rules in `checks.py` | `test_burned_in_text_colour_marks_and_blur_are_flagged`, `test_clean_images_are_not_flagged_for_text_or_colour`, `test_field_of_view_ignores_dark_corners`, `test_robust_outliers_need_a_population` |
| 12 | Image plus lesion-mask datasets kept consistent | `sources.py` (BUSI adapter), mask rules | `test_busi_adapter_reads_folders_and_masks`, `test_mask_problems_quarantine_the_record`, `test_normal_with_lesion_and_lesion_with_empty_mask_are_flagged_not_dropped`, `test_changing_only_a_mask_changes_the_version` |
| 13 | Preprocessing that does not break lineage | border cropping before hashing | `test_black_borders_are_cropped_and_mask_stays_aligned`, `test_padded_copy_dedupes_only_when_cropping_is_on`, `test_trim_black_borders_and_flat_image` |
| 14 | Reviewable QC output for engineers and clinicians | quality report, `usdata trace` | `test_quality_report_lists_flagged_images`, `test_trace_shows_metrics_and_flags`, `test_rgb_files_are_rejected_unless_explicitly_allowed` |

Not covered: DICOM networking, PACS integration, regulatory validation, burned-in annotation
detection. See `limitations.md`.
