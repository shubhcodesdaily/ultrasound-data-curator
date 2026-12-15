-- usdata-curator metadata and lineage schema (standard SQL; runs on SQLite, portable to PostgreSQL)

CREATE TABLE IF NOT EXISTS runs (
    run_id       TEXT PRIMARY KEY,
    started_at   TEXT NOT NULL,
    finished_at  TEXT,
    status       TEXT NOT NULL CHECK (status IN ('running', 'succeeded', 'failed')),
    config_hash  TEXT NOT NULL,
    config_json  TEXT NOT NULL,
    message      TEXT
);

CREATE TABLE IF NOT EXISTS source_files (
    run_id  TEXT NOT NULL REFERENCES runs(run_id),
    uri     TEXT NOT NULL,
    sha256  TEXT NOT NULL,
    bytes   INTEGER NOT NULL,
    PRIMARY KEY (run_id, uri)
);

-- One row per distinct image (content-addressed by pixel hash).
CREATE TABLE IF NOT EXISTS images (
    image_id       TEXT PRIMARY KEY,
    width          INTEGER NOT NULL,
    height         INTEGER NOT NULL,
    label          TEXT NOT NULL,
    patient_pseudo TEXT,
    dhash          TEXT NOT NULL,
    stored_path    TEXT NOT NULL,
    first_run_id   TEXT NOT NULL REFERENCES runs(run_id)
);

-- One row per ingested source record: where it came from and what happened to it.
CREATE TABLE IF NOT EXISTS observations (
    run_id       TEXT NOT NULL REFERENCES runs(run_id),
    source_key   TEXT NOT NULL,
    image_id     TEXT,
    status       TEXT NOT NULL CHECK (status IN ('accepted', 'quarantined')),
    source_split TEXT,
    label        TEXT,
    PRIMARY KEY (run_id, source_key)
);

CREATE TABLE IF NOT EXISTS check_results (
    run_id     TEXT NOT NULL REFERENCES runs(run_id),
    rule       TEXT NOT NULL,
    severity   TEXT NOT NULL CHECK (severity IN ('error', 'warn', 'info')),
    checked    INTEGER NOT NULL,
    failed     INTEGER NOT NULL,
    failed_pct REAL NOT NULL,
    status     TEXT NOT NULL CHECK (status IN ('pass', 'warn', 'fail')),
    PRIMARY KEY (run_id, rule)
);

CREATE TABLE IF NOT EXISTS rejects (
    run_id     TEXT NOT NULL REFERENCES runs(run_id),
    source_key TEXT NOT NULL,
    rule       TEXT NOT NULL,
    detail     TEXT
);

CREATE TABLE IF NOT EXISTS dataset_versions (
    version         TEXT PRIMARY KEY,
    run_id          TEXT NOT NULL REFERENCES runs(run_id),
    created_at      TEXT NOT NULL,
    config_hash     TEXT NOT NULL,
    manifest_sha256 TEXT NOT NULL,
    n_images        INTEGER NOT NULL,
    split_strategy  TEXT NOT NULL,
    seed            INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS dataset_members (
    version    TEXT NOT NULL REFERENCES dataset_versions(version),
    image_id   TEXT NOT NULL REFERENCES images(image_id),
    split      TEXT NOT NULL CHECK (split IN ('train', 'val', 'test')),
    label      TEXT NOT NULL,
    cluster_id INTEGER NOT NULL,
    PRIMARY KEY (version, image_id)
);

CREATE INDEX IF NOT EXISTS idx_obs_image ON observations(image_id);
CREATE INDEX IF NOT EXISTS idx_members_image ON dataset_members(image_id);

-- Per-image ultrasound QC measurements (static properties of the pixels).
CREATE TABLE IF NOT EXISTS image_metrics (
    image_id        TEXT PRIMARY KEY REFERENCES images(image_id),
    fov_fraction    REAL NOT NULL,
    mean_intensity  REAL NOT NULL,
    contrast        REAL NOT NULL,
    sharpness       REAL NOT NULL,
    text_components INTEGER NOT NULL,
    color_fraction  REAL NOT NULL,
    border_fraction REAL NOT NULL,
    lesion_fraction REAL,
    mask_path       TEXT
);

-- Per-run QC flags (some are relative to the run's population, so they are stored per run).
CREATE TABLE IF NOT EXISTS qc_flags (
    run_id   TEXT NOT NULL REFERENCES runs(run_id),
    image_id TEXT NOT NULL,
    flag     TEXT NOT NULL,
    detail   TEXT,
    PRIMARY KEY (run_id, image_id, flag)
);
