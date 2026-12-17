from __future__ import annotations

from datetime import datetime, timezone
from html import unescape
import json
import re
import httpx

import config
from classify import categorize
from db import upsert_snapshots, log_run

TAG_RE = re.compile(r"<[^>]+>")
SPACE_RE = re.compile(r"\s+")


def html_to_text(value: str | None) -> str:
    if not value:
        return ""
    return SPACE_RE.sub(" ", TAG_RE.sub(" ", unescape(value))).strip()


def normalize_payload(payload: dict, snapshot_date: str, source: str, capture_timestamp: str | None = None) -> list[dict]:
    records = []
    for job in payload.get("jobs", []):
        title = (job.get("title") or "").strip()
        description = html_to_text(job.get("content"))
        departments = "; ".join(
            d.get("name", "") for d in job.get("departments", []) if d.get("name")
        )
        records.append({
            "snapshot_date": snapshot_date,
            "source": source,
            "capture_timestamp": capture_timestamp,
            "job_id": str(job.get("id", "")),
            "title": title,
            "category": categorize(title, departments),
            "location": ((job.get("location") or {}).get("name") or "").strip(),
            "departments": departments,
            "offices": "; ".join(
                o.get("name", "") for o in job.get("offices", []) if o.get("name")
            ),
            "updated_at": job.get("updated_at"),
            "absolute_url": job.get("absolute_url"),
            "description": description,
        })
    return records


def collect_live() -> int:
    now = datetime.now(timezone.utc)
    response = httpx.get(
        config.GREENHOUSE_URL,
        headers={"User-Agent": config.USER_AGENT, "Accept": "application/json"},
        timeout=config.REQUEST_TIMEOUT,
        follow_redirects=True,
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
        raise ValueError("Unexpected Greenhouse response.")

    config.RAW_DIR.mkdir(parents=True, exist_ok=True)
    raw_path = config.RAW_DIR / f"live_{now.strftime('%Y%m%dT%H%M%SZ')}.json"
    raw_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    records = normalize_payload(payload, now.date().isoformat(), "live")
    count = upsert_snapshots(records)
    log_run(now.isoformat(), "live", "success", count, str(raw_path))
    return count
