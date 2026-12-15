"""Lineage queries: where did an image come from, and which dataset versions contain it?"""

from __future__ import annotations

import sqlite3


def trace_image(conn: sqlite3.Connection, ident: str) -> dict | None:
    """ident: full or prefix image_id, or a source key seen in any run."""
    row = conn.execute(
        "SELECT * FROM images WHERE image_id LIKE ? ORDER BY image_id LIMIT 2", (ident + "%",)
    ).fetchall()
    if len(row) > 1:
        raise ValueError(f"identifier {ident!r} matches more than one image; give more characters")
    if not row:
        obs = conn.execute(
            "SELECT image_id FROM observations WHERE source_key=? AND image_id IS NOT NULL "
            "ORDER BY run_id DESC LIMIT 1", (ident,)
        ).fetchone()
        if not obs:
            return _trace_unknown_source(conn, ident)
        row = conn.execute("SELECT * FROM images WHERE image_id=?", (obs["image_id"],)).fetchall()
        if not row:
            return _trace_unknown_source(conn, ident)
    img = dict(row[0])
    img["observations"] = [
        dict(r) for r in conn.execute(
            "SELECT run_id, source_key, status, source_split FROM observations "
            "WHERE image_id=? ORDER BY run_id, source_key", (img["image_id"],))
    ]
    m = conn.execute("SELECT * FROM image_metrics WHERE image_id=?", (img["image_id"],)).fetchone()
    img["metrics"] = dict(m) if m else None
    img["qc_flags"] = [
        dict(r) for r in conn.execute(
            "SELECT run_id, flag, detail FROM qc_flags WHERE image_id=? ORDER BY run_id, flag",
            (img["image_id"],))
    ]
    img["versions"] = [
        dict(r) for r in conn.execute(
            "SELECT version, split, cluster_id FROM dataset_members WHERE image_id=? "
            "ORDER BY version", (img["image_id"],))
    ]
    return img


def _trace_unknown_source(conn: sqlite3.Connection, key: str) -> dict | None:
    """A source record that never became an image (quarantined): show why."""
    obs = conn.execute(
        "SELECT run_id, source_key, status FROM observations WHERE source_key=? "
        "ORDER BY run_id", (key,)
    ).fetchall()
    if not obs:
        return None
    rejects = [dict(r) for r in conn.execute(
        "SELECT run_id, rule, detail FROM rejects WHERE source_key=? ORDER BY run_id, rule", (key,))]
    return {"source_key": key, "image_id": None, "observations": [dict(o) for o in obs],
            "rejects": rejects, "versions": []}


def trace_version(conn: sqlite3.Connection, version: str) -> dict | None:
    v = conn.execute("SELECT * FROM dataset_versions WHERE version=?", (version,)).fetchone()
    if not v:
        return None
    out = dict(v)
    out["splits"] = {
        r["split"]: r["n"] for r in conn.execute(
            "SELECT split, COUNT(*) n FROM dataset_members WHERE version=? GROUP BY split",
            (version,))
    }
    run = conn.execute("SELECT * FROM runs WHERE run_id=?", (v["run_id"],)).fetchone()
    out["run"] = dict(run)
    out["source_files"] = [
        dict(r) for r in conn.execute(
            "SELECT uri, sha256, bytes FROM source_files WHERE run_id=?", (v["run_id"],))
    ]
    return out


def health(conn: sqlite3.Connection) -> dict:
    last = conn.execute("SELECT * FROM runs ORDER BY started_at DESC, run_id DESC LIMIT 1").fetchone()
    if not last:
        return {"status": "no_runs"}
    checks = [dict(r) for r in conn.execute(
        "SELECT rule, severity, failed, checked, status FROM check_results WHERE run_id=? "
        "ORDER BY rule", (last["run_id"],))]
    rejects = [dict(r) for r in conn.execute(
        "SELECT rule, COUNT(*) n FROM rejects WHERE run_id=? GROUP BY rule ORDER BY rule",
        (last["run_id"],))]
    latest_version = conn.execute(
        "SELECT version, n_images FROM dataset_versions ORDER BY created_at DESC, version DESC LIMIT 1"
    ).fetchone()
    return {
        "status": last["status"], "run_id": last["run_id"], "message": last["message"],
        "checks": checks, "rejects_by_rule": rejects,
        "latest_version": dict(latest_version) if latest_version else None,
    }
