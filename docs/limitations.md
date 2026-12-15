# Limitations

- This is a portfolio-scale tool. It is **not a medical device** and makes no regulatory claim
  (no ISO 13485 or clinical-validation claim).
- Burned-in text in pixel data (patient names drawn on the image) is **not** detected.
- Only DICOM header identifiers listed in `phi.py` are scanned. Other private tags are not.
- Patient pseudonyms use a salted HMAC. This reduces re-identification risk; it is not anonymisation.
- BreastMNIST has no patient ids, so patient-level leakage cannot be checked there; only exact and
  perceptual duplicates are handled. The `patient_id_present` warning reports this.
- Ultrasound QC rules are **heuristics** tuned on synthetic images. Their thresholds
  (`min_text_components`, `outlier_z`, `min_fov_fraction`, colour tolerance) must be reviewed on real data
  before anyone relies on them. Flags are for human review, not automatic decisions.
- Text detection finds rows of character-sized white blobs. It will miss small or low-contrast
  annotations and can fire on unusual anatomy. It does not read the text.
- `quality_outlier` is relative to the images in the same run; a uniformly poor dataset will not be flagged.
- Field-of-view detection finds the imaged region; it does not identify the transducer type or depth.
- Near-duplicate detection uses a 64-bit difference hash. It finds copies and light edits, not
  scans of the same lesion taken at a different angle.
- All images are loaded into memory per run. Fine for thousands of images, not millions.
- Multi-frame DICOM uses the middle frame only.
- BreastMNIST is a downsampled research dataset; results say nothing about clinical performance.
