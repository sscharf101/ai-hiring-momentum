from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
import pandas as pd
import config
from classify import reclassify


SCHEMA = """
CREATE TABLE IF NOT EXISTS job_snapshots (
    snapshot_date TEXT NOT NULL,
    source TEXT NOT NULL,
    capture_timestamp TEXT,
    job_id TEXT NOT NULL,
    title TEXT,
    category TEXT,
    location TEXT,
    departments TEXT,
    offices TEXT,
    updated_at TEXT,
    absolute_url TEXT,
    description TEXT,
    PRIMARY KEY (snapshot_date, source, job_id)
);

CREATE TABLE IF NOT EXISTS prices (
    date TEXT PRIMARY KEY,
    close REAL,
    volume REAL
);

CREATE TABLE IF NOT EXISTS events (
    event_date TEXT NOT NULL,
    event_type TEXT NOT NULL,
    title TEXT NOT NULL,
    notes TEXT,
    source_url TEXT,
    PRIMARY KEY (event_date, event_type, title)
);

CREATE TABLE IF NOT EXISTS collection_runs (
    run_timestamp TEXT PRIMARY KEY,
    run_type TEXT,
    status TEXT,
    rows_written INTEGER,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS peer_job_snapshots (
    snapshot_date TEXT NOT NULL,
    company TEXT NOT NULL,
    ats TEXT,
    job_id TEXT NOT NULL,
    title TEXT,
    category TEXT,
    location TEXT,
    departments TEXT,
    absolute_url TEXT,
    description TEXT,
    normalized_fingerprint TEXT,
    PRIMARY KEY (snapshot_date, company, job_id)
);

CREATE TABLE IF NOT EXISTS fundamentals (
    period_end TEXT NOT NULL,
    metric TEXT NOT NULL,
    value REAL,
    unit TEXT,
    form TEXT,
    filed TEXT,
    fiscal_year INTEGER,
    fiscal_period TEXT,
    source TEXT,
    PRIMARY KEY (period_end, metric, form, filed)
);

CREATE TABLE IF NOT EXISTS source_health (
    checked_at TEXT NOT NULL,
    source_name TEXT NOT NULL,
    status TEXT NOT NULL,
    rows_received INTEGER,
    expected_min_rows INTEGER,
    latency_seconds REAL,
    error_type TEXT,
    error_message TEXT,
    metadata_json TEXT,
    PRIMARY KEY (checked_at, source_name)
);

CREATE TABLE IF NOT EXISTS pipeline_runs (
    run_id TEXT PRIMARY KEY,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL,
    successful_sources INTEGER DEFAULT 0,
    failed_sources INTEGER DEFAULT 0,
    warning_count INTEGER DEFAULT 0,
    snapshot_rows INTEGER DEFAULT 0,
    report_path TEXT,
    email_status TEXT,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS report_deliveries (
    report_type TEXT NOT NULL,
    period_key TEXT NOT NULL,
    delivered_at TEXT NOT NULL,
    subject TEXT,
    status TEXT NOT NULL,
    error_message TEXT,
    PRIMARY KEY (report_type, period_key)
);
"""


@contextmanager
def connect():
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(config.DB_PATH)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(SCHEMA)
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with connect():
        pass


def upsert_snapshots(records: list[dict]) -> int:
    if not records:
        return 0
    columns = [
        "snapshot_date", "source", "capture_timestamp", "job_id", "title",
        "category", "location", "departments", "offices", "updated_at",
        "absolute_url", "description"
    ]
    values = [tuple(r.get(c) for c in columns) for r in records]
    placeholders = ",".join("?" for _ in columns)
    sql = f"""
        INSERT OR REPLACE INTO job_snapshots ({",".join(columns)})
        VALUES ({placeholders})
    """
    with connect() as conn:
        conn.executemany(sql, values)
    return len(values)


def upsert_prices(df: pd.DataFrame) -> int:
    if df.empty:
        return 0
    rows = list(df[["date", "close", "volume"]].itertuples(index=False, name=None))
    with connect() as conn:
        conn.executemany(
            "INSERT OR REPLACE INTO prices(date, close, volume) VALUES (?, ?, ?)",
            rows,
        )
    return len(rows)


def load_snapshots() -> pd.DataFrame:
    init_db()
    with connect() as conn:
        return reclassify(pd.read_sql_query(
            "SELECT * FROM job_snapshots ORDER BY snapshot_date, job_id", conn
        ))


def load_prices() -> pd.DataFrame:
    init_db()
    with connect() as conn:
        return pd.read_sql_query("SELECT * FROM prices ORDER BY date", conn)


def load_events() -> pd.DataFrame:
    init_db()
    with connect() as conn:
        return pd.read_sql_query("SELECT * FROM events ORDER BY event_date", conn)


def add_event(event_date: str, event_type: str, title: str, notes: str = "", source_url: str = ""):
    with connect() as conn:
        conn.execute(
            """INSERT OR REPLACE INTO events
               (event_date, event_type, title, notes, source_url)
               VALUES (?, ?, ?, ?, ?)""",
            (event_date, event_type, title, notes, source_url),
        )


def log_run(run_timestamp: str, run_type: str, status: str, rows_written: int, notes: str = ""):
    with connect() as conn:
        conn.execute(
            """INSERT OR REPLACE INTO collection_runs
               (run_timestamp, run_type, status, rows_written, notes)
               VALUES (?, ?, ?, ?, ?)""",
            (run_timestamp, run_type, status, rows_written, notes),
        )


def migrate_csv(csv_path: str | Path, source: str = "imported") -> int:
    path = Path(csv_path)
    if not path.exists():
        raise FileNotFoundError(path)
    df = pd.read_csv(path, dtype={"job_id": "string"})
    required = {"snapshot_date", "job_id", "title"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"CSV is missing required columns: {sorted(missing)}")
    records = []
    for row in df.to_dict("records"):
        records.append({
            "snapshot_date": str(row.get("snapshot_date", ""))[:10],
            "source": row.get("source") or source,
            "capture_timestamp": row.get("capture_timestamp"),
            "job_id": str(row.get("job_id", "")),
            "title": row.get("title", ""),
            "category": row.get("category", ""),
            "location": row.get("location", ""),
            "departments": row.get("departments", ""),
            "offices": row.get("offices", ""),
            "updated_at": row.get("updated_at"),
            "absolute_url": row.get("absolute_url", ""),
            "description": row.get("description", ""),
        })
    return upsert_snapshots(records)


def upsert_peer_snapshots(records: list[dict]) -> int:
    if not records:
        return 0
    columns = [
        "snapshot_date", "company", "ats", "job_id", "title", "category",
        "location", "departments", "absolute_url", "description",
        "normalized_fingerprint"
    ]
    values = [tuple(r.get(c) for c in columns) for r in records]
    placeholders = ",".join("?" for _ in columns)
    with connect() as conn:
        conn.executemany(
            f"""INSERT OR REPLACE INTO peer_job_snapshots
                ({",".join(columns)}) VALUES ({placeholders})""",
            values,
        )
    return len(values)


def load_peer_snapshots() -> pd.DataFrame:
    init_db()
    with connect() as conn:
        return reclassify(pd.read_sql_query(
            "SELECT * FROM peer_job_snapshots ORDER BY snapshot_date, company, job_id",
            conn,
        ))


def upsert_fundamentals(records: list[dict]) -> int:
    if not records:
        return 0
    columns = [
        "period_end", "metric", "value", "unit", "form", "filed",
        "fiscal_year", "fiscal_period", "source"
    ]
    values = [tuple(r.get(c) for c in columns) for r in records]
    placeholders = ",".join("?" for _ in columns)
    with connect() as conn:
        conn.executemany(
            f"""INSERT OR REPLACE INTO fundamentals
                ({",".join(columns)}) VALUES ({placeholders})""",
            values,
        )
    return len(values)


def load_fundamentals() -> pd.DataFrame:
    init_db()
    with connect() as conn:
        return pd.read_sql_query(
            "SELECT * FROM fundamentals ORDER BY period_end, metric", conn
        )


def record_source_health(record: dict) -> None:
    columns = [
        "checked_at", "source_name", "status", "rows_received",
        "expected_min_rows", "latency_seconds", "error_type",
        "error_message", "metadata_json"
    ]
    with connect() as conn:
        conn.execute(
            f"""INSERT OR REPLACE INTO source_health
                ({",".join(columns)}) VALUES ({",".join("?" for _ in columns)})""",
            tuple(record.get(c) for c in columns),
        )


def load_source_health(limit: int = 500) -> pd.DataFrame:
    init_db()
    with connect() as conn:
        return pd.read_sql_query(
            """SELECT * FROM source_health
               ORDER BY checked_at DESC LIMIT ?""",
            conn,
            params=(limit,),
        )


def begin_pipeline_run(run_id: str, started_at: str) -> None:
    with connect() as conn:
        conn.execute(
            """INSERT OR REPLACE INTO pipeline_runs
               (run_id, started_at, status)
               VALUES (?, ?, 'running')""",
            (run_id, started_at),
        )


def finish_pipeline_run(
    run_id: str,
    finished_at: str,
    status: str,
    successful_sources: int,
    failed_sources: int,
    warning_count: int,
    snapshot_rows: int,
    report_path: str = "",
    email_status: str = "",
    notes: str = "",
) -> None:
    with connect() as conn:
        conn.execute(
            """UPDATE pipeline_runs SET
               finished_at=?, status=?, successful_sources=?,
               failed_sources=?, warning_count=?, snapshot_rows=?,
               report_path=?, email_status=?, notes=?
               WHERE run_id=?""",
            (
                finished_at, status, successful_sources, failed_sources,
                warning_count, snapshot_rows, report_path, email_status,
                notes, run_id
            ),
        )


def load_pipeline_runs(limit: int = 200) -> pd.DataFrame:
    init_db()
    with connect() as conn:
        return pd.read_sql_query(
            """SELECT * FROM pipeline_runs
               ORDER BY started_at DESC LIMIT ?""",
            conn,
            params=(limit,),
        )


def database_integrity_check() -> tuple[bool, str]:
    with connect() as conn:
        row = conn.execute("PRAGMA integrity_check").fetchone()
    message = row[0] if row else "No result"
    return message == "ok", message


def report_delivery_exists(report_type: str, period_key: str) -> bool:
    with connect() as conn:
        row = conn.execute(
            """SELECT 1 FROM report_deliveries
               WHERE report_type=? AND period_key=? AND status='sent'""",
            (report_type, period_key),
        ).fetchone()
    return row is not None


def record_report_delivery(
    report_type: str,
    period_key: str,
    delivered_at: str,
    subject: str,
    status: str,
    error_message: str = "",
) -> None:
    with connect() as conn:
        conn.execute(
            """INSERT OR REPLACE INTO report_deliveries
               (report_type, period_key, delivered_at, subject, status, error_message)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                report_type,
                period_key,
                delivered_at,
                subject,
                status,
                error_message,
            ),
        )


def load_report_deliveries(limit: int = 100) -> pd.DataFrame:
    init_db()
    with connect() as conn:
        return pd.read_sql_query(
            """SELECT * FROM report_deliveries
               ORDER BY delivered_at DESC LIMIT ?""",
            conn,
            params=(limit,),
        )
