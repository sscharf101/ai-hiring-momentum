from __future__ import annotations
from datetime import datetime, timezone
from html import unescape
import re
import httpx
import config
from db import upsert_peer_snapshots, log_run
from classify import categorize
from quality import normalized_fingerprint

TAG_RE = re.compile(r"<[^>]+>")
SPACE_RE = re.compile(r"\s+")

def _text(value):
    if not value:
        return ""
    return SPACE_RE.sub(" ", TAG_RE.sub(" ", unescape(value))).strip()

def fetch_greenhouse(token):
    url = f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true"
    response = httpx.get(
        url, headers={"User-Agent": config.USER_AGENT, "Accept": "application/json"},
        timeout=config.REQUEST_TIMEOUT, follow_redirects=True
    )
    response.raise_for_status()
    rows = []
    for job in response.json().get("jobs", []):
        description = _text(job.get("content"))
        title = (job.get("title") or "").strip()
        location = ((job.get("location") or {}).get("name") or "").strip()
        department = "; ".join(
            d.get("name", "") for d in job.get("departments", []) if d.get("name")
        )
        rows.append({
            "job_id": str(job.get("id", "")), "title": title,
            "category": categorize(title, str(department)), "location": location,
            "departments": department, "absolute_url": job.get("absolute_url", ""),
            "description": description,
        })
    return rows

def fetch_ashby(token):
    url = f"https://api.ashbyhq.com/posting-api/job-board/{token}?includeCompensation=true"
    response = httpx.get(
        url, headers={"User-Agent": config.USER_AGENT, "Accept": "application/json"},
        timeout=config.REQUEST_TIMEOUT, follow_redirects=True
    )
    response.raise_for_status()
    rows = []
    for job in response.json().get("jobs", []):
        description = _text(job.get("descriptionHtml") or job.get("descriptionPlain"))
        title = (job.get("title") or "").strip()
        location = job.get("location") or job.get("locationName") or ""
        department = job.get("department") or job.get("team") or ""
        rows.append({
            "job_id": str(job.get("id") or job.get("jobId") or job.get("jobUrl") or title),
            "title": title, "category": categorize(title, str(department)),
            "location": str(location), "departments": str(department),
            "absolute_url": job.get("jobUrl") or job.get("applyUrl") or "",
            "description": description,
        })
    return rows

def collect_peers():
    now = datetime.now(timezone.utc)
    day = now.date().isoformat()
    results, failures, total = {}, [], 0
    for company, spec in config.PEER_BOARDS.items():
        if not spec.get("enabled", True):
            continue
        try:
            jobs = (
                fetch_greenhouse(spec["token"])
                if spec["ats"] == "greenhouse"
                else fetch_ashby(spec["token"])
            )
            records = []
            for job in jobs:
                records.append({
                    "snapshot_date": day, "company": company, "ats": spec["ats"],
                    **job,
                    "normalized_fingerprint": normalized_fingerprint(
                        job["title"], job["location"], job["departments"]
                    ),
                })
            count = upsert_peer_snapshots(records)
            results[company] = count
            total += count
        except Exception as exc:
            results[company] = 0
            failures.append(f"{company}: {exc}")
    log_run(
        now.isoformat(), "peer_collection",
        "partial" if failures else "success", total, " | ".join(failures)
    )
    return {"companies": results, "total": total, "failures": failures}
