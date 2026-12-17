from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
import json
import os
from pathlib import Path
import shutil
import sqlite3
import time
import uuid

import pandas as pd

import config
from db import (
    database_integrity_check,
    load_pipeline_runs,
    load_source_health,
    load_snapshots,
)


@contextmanager
def pipeline_lock():
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    if config.PIPELINE_LOCK.exists():
        age_seconds = time.time() - config.PIPELINE_LOCK.stat().st_mtime
        if age_seconds < 6 * 60 * 60:
            raise RuntimeError(
                f"Pipeline lock already exists: {config.PIPELINE_LOCK}. "
                "Another run may still be active."
            )
        config.PIPELINE_LOCK.unlink(missing_ok=True)

    config.PIPELINE_LOCK.write_text(
        json.dumps({
            "pid": os.getpid(),
            "created_at": datetime.now(timezone.utc).isoformat(),
        }),
        encoding="utf-8",
    )
    try:
        yield
    finally:
        config.PIPELINE_LOCK.unlink(missing_ok=True)


def backup_database() -> Path | None:
    if not config.DB_PATH.exists():
        return None

    config.BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    destination = config.BACKUP_DIR / f"nbis_terminal_{timestamp}.db"

    source_conn = sqlite3.connect(config.DB_PATH)
    destination_conn = sqlite3.connect(destination)
    try:
        source_conn.backup(destination_conn)
    finally:
        destination_conn.close()
        source_conn.close()

    cutoff = datetime.now(timezone.utc) - timedelta(
        days=config.DATABASE_BACKUP_RETENTION_DAYS
    )
    for path in config.BACKUP_DIR.glob("*.db"):
        modified = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
        if modified < cutoff:
            path.unlink(missing_ok=True)

    return destination


def export_research_tables() -> list[Path]:
    from db import (
        load_snapshots, load_peer_snapshots, load_prices,
        load_fundamentals, load_events
    )

    config.EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d")
    tables = {
        "nbis_snapshots": load_snapshots(),
        "peer_snapshots": load_peer_snapshots(),
        "prices": load_prices(),
        "fundamentals": load_fundamentals(),
        "events": load_events(),
    }

    paths = []
    for name, frame in tables.items():
        path = config.EXPORT_DIR / f"{name}_{timestamp}.csv"
        temp = path.with_suffix(".tmp")
        frame.to_csv(temp, index=False)
        temp.replace(path)
        paths.append(path)
    return paths


def collection_health_summary() -> tuple[pd.DataFrame, list[str]]:
    health = load_source_health(1000)
    alerts: list[str] = []

    if health.empty:
        alerts.append("No source-health records exist yet.")
        return pd.DataFrame(), alerts

    health["checked_at"] = pd.to_datetime(
        health["checked_at"], utc=True, errors="coerce"
    )
    latest = (
        health.sort_values("checked_at")
        .groupby("source_name", as_index=False)
        .tail(1)
        .sort_values("source_name")
    )

    now = pd.Timestamp.now(tz="UTC")
    latest["age_hours"] = (
        now - latest["checked_at"]
    ).dt.total_seconds() / 3600

    for _, row in latest.iterrows():
        source = row["source_name"]
        if row["status"] != "success":
            alerts.append(
                f"{source} latest collection status is {row['status']}: "
                f"{row.get('error_message') or 'no error details'}"
            )
        if row["age_hours"] > config.MAX_COLLECTION_AGE_HOURS:
            alerts.append(
                f"{source} is stale: last checked {row['age_hours']:.1f} hours ago."
            )

    return latest, alerts


def data_anomaly_checks() -> list[str]:
    alerts: list[str] = []
    snapshots = load_snapshots()
    if snapshots.empty:
        return ["NBIS snapshot table is empty."]

    counts = (
        snapshots.groupby("snapshot_date")["job_id"]
        .nunique()
        .sort_index()
    )
    latest_count = int(counts.iloc[-1])
    if latest_count < config.MIN_EXPECTED_NBIS_JOBS:
        alerts.append(
            f"Latest NBIS count is only {latest_count}, below the minimum "
            f"expected threshold of {config.MIN_EXPECTED_NBIS_JOBS}."
        )

    if len(counts) >= 2 and counts.iloc[-2] > 0:
        change_pct = abs(counts.iloc[-1] / counts.iloc[-2] - 1) * 100
        if change_pct > config.MAX_DAILY_JOB_COUNT_CHANGE_PCT:
            alerts.append(
                f"NBIS job count changed {change_pct:.1f}% versus the prior "
                "observed snapshot. Verify that this is not an ATS or parser change."
            )

    duplicate_rate = (
        snapshots.duplicated(["snapshot_date", "job_id"]).mean() * 100
    )
    if duplicate_rate > 0:
        alerts.append(
            f"Duplicate snapshot-date/job-ID rate is {duplicate_rate:.2f}%."
        )

    return alerts


def system_health_report() -> dict:
    integrity_ok, integrity_message = database_integrity_check()
    source_latest, source_alerts = collection_health_summary()
    anomaly_alerts = data_anomaly_checks()
    runs = load_pipeline_runs(30)

    alerts = source_alerts + anomaly_alerts
    if not integrity_ok:
        alerts.insert(0, f"Database integrity check failed: {integrity_message}")

    successful_runs = (
        int((runs["status"] == "success").sum()) if not runs.empty else 0
    )
    failed_runs = (
        int((runs["status"] == "failed").sum()) if not runs.empty else 0
    )

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "database_integrity_ok": integrity_ok,
        "database_integrity_message": integrity_message,
        "alerts": alerts,
        "latest_sources": source_latest.to_dict("records"),
        "recent_successful_runs": successful_runs,
        "recent_failed_runs": failed_runs,
        "status": "healthy" if integrity_ok and not alerts else "attention",
    }


def write_health_report() -> Path:
    config.HEALTH_DIR.mkdir(parents=True, exist_ok=True)
    report = system_health_report()
    path = config.HEALTH_DIR / "latest_health.json"
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    temp.replace(path)
    return path
