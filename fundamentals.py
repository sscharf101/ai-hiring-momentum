from __future__ import annotations
from datetime import datetime, timezone
import httpx
import pandas as pd
import config
from db import upsert_fundamentals, log_run

def _choose(payload, concepts):
    facts = payload.get("facts", {}).get("us-gaap", {})
    for concept in concepts:
        if concept in facts:
            return concept, facts[concept]
    return None, None

def _records(name, concept, metric):
    if not concept:
        return []
    units = concept.get("units", {})
    unit = "USD" if "USD" in units else next(iter(units), None)
    if not unit:
        return []
    rows = []
    for item in units[unit]:
        if item.get("form") not in {"6-K", "20-F", "10-Q", "10-K"}:
            continue
        if not item.get("end") or item.get("val") is None:
            continue
        rows.append({
            "period_end": item["end"], "metric": metric,
            "value": float(item["val"]), "unit": unit,
            "form": item.get("form", ""), "filed": item.get("filed", ""),
            "fiscal_year": item.get("fy"), "fiscal_period": item.get("fp", ""),
            "source": f"SEC companyfacts:{name}",
        })
    if not rows:
        return []
    df = pd.DataFrame(rows)
    df["filed_sort"] = pd.to_datetime(df["filed"], errors="coerce")
    return (
        df.sort_values(["period_end", "filed_sort"])
        .drop_duplicates(["period_end", "metric", "form"], keep="last")
        .drop(columns="filed_sort")
        .to_dict("records")
    )

def collect_sec_fundamentals():
    if not config.SEC_USER_AGENT:
        raise RuntimeError(
            "Set SEC_USER_AGENT in .env (your name and email) to query the SEC."
        )
    now = datetime.now(timezone.utc)
    response = httpx.get(
        config.SEC_COMPANYFACTS_URL,
        headers={"User-Agent": config.SEC_USER_AGENT, "Accept-Encoding": "gzip, deflate"},
        timeout=60, follow_redirects=True
    )
    response.raise_for_status()
    payload = response.json()
    rev_name, revenue = _choose(payload, config.REVENUE_CONCEPTS)
    capex_name, capex = _choose(payload, config.CAPEX_CONCEPTS)
    rows = _records(rev_name, revenue, "Revenue") + _records(capex_name, capex, "Capex")
    count = upsert_fundamentals(rows)
    log_run(
        now.isoformat(), "sec_fundamentals", "success", count,
        f"revenue={rev_name}; capex={capex_name}"
    )
    return {"rows": count, "revenue_concept": rev_name, "capex_concept": capex_name}

def fundamental_series(df, metric):
    if df.empty:
        return pd.DataFrame()
    out = df[df["metric"] == metric].copy()
    if out.empty:
        return out
    out["period_end"] = pd.to_datetime(out["period_end"])
    out["filed"] = pd.to_datetime(out["filed"], errors="coerce")
    out = out.sort_values(["period_end", "filed"]).drop_duplicates("period_end", keep="last")
    out["QoQ Growth %"] = out["value"].pct_change() * 100
    out["YoY Growth %"] = out["value"].pct_change(4) * 100
    return out
