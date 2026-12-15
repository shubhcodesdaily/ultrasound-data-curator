"""SQLite connection helpers. The schema uses standard SQL so it ports to PostgreSQL."""

from __future__ import annotations

import sqlite3
from importlib import resources
from pathlib import Path


def connect(path: str | Path) -> sqlite3.Connection:
    p = Path(path)
    if str(path) != ":memory:":
        p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    init(conn)
    return conn


def init(conn: sqlite3.Connection) -> None:
    ddl = resources.files("usdata").joinpath("schema.sql").read_text(encoding="utf-8")
    conn.executescript(ddl)
    conn.commit()
