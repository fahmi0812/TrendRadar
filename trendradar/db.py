"""SQLite schema and small query helpers."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone

from trendradar.config import DATA_DIR, DB_PATH
from trendradar.records import Record

SCHEMA = """
CREATE TABLE IF NOT EXISTS observations (
    id INTEGER PRIMARY KEY,
    platform TEXT NOT NULL,
    format TEXT NOT NULL,
    topic TEXT NOT NULL,
    topic_key TEXT NOT NULL,
    country TEXT NOT NULL,
    observed_on TEXT NOT NULL,
    rank INTEGER,
    metrics_json TEXT NOT NULL,
    source_url TEXT,
    source_name TEXT NOT NULL,
    is_top INTEGER NOT NULL,
    raw_score REAL,
    norm_score REAL,
    collected_at TEXT NOT NULL,
    UNIQUE (platform, country, observed_on, topic_key, source_name, rank)
);

CREATE TABLE IF NOT EXISTS topic_periods (
    period_type TEXT NOT NULL,
    period_key TEXT NOT NULL,
    topic_key TEXT NOT NULL,
    topic TEXT NOT NULL,
    country TEXT NOT NULL,
    platform TEXT NOT NULL,
    format TEXT NOT NULL,
    score REAL NOT NULL,
    best_rank INTEGER,
    phase TEXT,
    top_count INTEGER NOT NULL,
    under_count INTEGER NOT NULL,
    PRIMARY KEY (period_type, period_key, topic_key, country, platform, format)
);

CREATE TABLE IF NOT EXISTS opportunities (
    period_type TEXT NOT NULL,
    period_key TEXT NOT NULL,
    topic_key TEXT NOT NULL,
    topic TEXT NOT NULL,
    country TEXT NOT NULL,
    hot_platforms TEXT NOT NULL,
    quiet_platforms TEXT NOT NULL,
    score REAL NOT NULL,
    PRIMARY KEY (period_type, period_key, topic_key, country)
);

CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    detail TEXT
);

CREATE INDEX IF NOT EXISTS idx_obs_lookup
    ON observations (observed_on, platform, country, format);
CREATE INDEX IF NOT EXISTS idx_obs_topic
    ON observations (topic_key, platform, country);
"""


def connect() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(SCHEMA)
    return conn


def insert_records(conn: sqlite3.Connection, records: list[Record]) -> int:
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    rows = []
    for rec in records:
        if not rec.topic or not rec.topic_key():
            continue
        rows.append(
            (
                rec.platform,
                rec.format,
                rec.topic.strip(),
                rec.topic_key(),
                rec.country,
                rec.date,
                rec.rank,
                json.dumps(rec.metrics, ensure_ascii=False),
                rec.source_url,
                rec.source_name,
                1 if rec.is_top else 0,
                now,
            )
        )
    conn.executemany(
        """
        INSERT OR IGNORE INTO observations (
            platform, format, topic, topic_key, country, observed_on, rank,
            metrics_json, source_url, source_name, is_top, collected_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        rows,
    )
    conn.commit()
    return len(rows)


def start_run(conn: sqlite3.Connection, kind: str) -> int:
    cur = conn.execute(
        "INSERT INTO runs (kind, started_at) VALUES (?, ?)",
        (kind, datetime.now(timezone.utc).isoformat(timespec="seconds")),
    )
    conn.commit()
    return int(cur.lastrowid)


def finish_run(conn: sqlite3.Connection, run_id: int, detail: str) -> None:
    conn.execute(
        "UPDATE runs SET finished_at = ?, detail = ? WHERE id = ?",
        (datetime.now(timezone.utc).isoformat(timespec="seconds"), detail, run_id),
    )
    conn.commit()
