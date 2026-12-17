from __future__ import annotations

import argparse
from datetime import datetime, timezone
import time
import httpx

import config
from db import upsert_snapshots, log_run
from jobs import normalize_payload


def query_captures(from_date: str, to_date: str) -> list[dict]:
    params = {
        "url": config.GREENHOUSE_URL,
        "from": from_date.replace("-", ""),
        "to": to_date.replace("-", ""),
        "output": "json",
        "fl": "timestamp,original,statuscode,mimetype,digest",
        "filter": ["statuscode:200", "mimetype:application/json"],
        "collapse": "digest",
    }
    response = httpx.get(
        config.WAYBACK_CDX_URL,
        params=params,
        headers={"User-Agent": config.USER_AGENT},
        timeout=60,
        follow_redirects=True,
    )
    response.raise_for_status()
    rows = response.json()
    if not rows or len(rows) < 2:
        return []
    header = rows[0]
    return [dict(zip(header, row)) for row in rows[1:]]


def one_capture_per_day(captures: list[dict]) -> list[dict]:
    chosen = {}
    for capture in captures:
        timestamp = capture["timestamp"]
        day = datetime.strptime(timestamp[:8], "%Y%m%d").date().isoformat()
        # Retain the latest capture within each day.
        if day not in chosen or timestamp > chosen[day]["timestamp"]:
            chosen[day] = capture
    return [chosen[d] for d in sorted(chosen)]


def download_capture(capture: dict) -> dict:
    timestamp = capture["timestamp"]
    replay = f"{config.WAYBACK_REPLAY_PREFIX}/{timestamp}id_/{config.GREENHOUSE_URL}"
    response = httpx.get(
        replay,
        headers={"User-Agent": config.USER_AGENT},
        timeout=90,
        follow_redirects=True,
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
        raise ValueError("Archived response was not a Greenhouse jobs payload.")
    return payload


def backfill(from_date: str, to_date: str) -> dict:
    started = datetime.now(timezone.utc)
    captures = one_capture_per_day(query_captures(from_date, to_date))
    imported = 0
    rows_written = 0
    failures = []

    for capture in captures:
        timestamp = capture["timestamp"]
        day = datetime.strptime(timestamp[:8], "%Y%m%d").date().isoformat()
        try:
            payload = download_capture(capture)
            records = normalize_payload(payload, day, "wayback", timestamp)
            rows_written += upsert_snapshots(records)
            imported += 1
            time.sleep(0.35)
        except Exception as exc:
            failures.append(f"{day}: {exc}")

    status = "success" if not failures else "partial"
    notes = f"captures={len(captures)} imported={imported}; " + " | ".join(failures[:10])
    log_run(started.isoformat(), "wayback", status, rows_written, notes)
    return {
        "captures": len(captures),
        "imported_days": imported,
        "rows": rows_written,
        "failures": failures,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--from-date", required=True)
    parser.add_argument("--to-date", required=True)
    args = parser.parse_args()
    result = backfill(args.from_date, args.to_date)
    print(result)
