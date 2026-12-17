from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats

import config
from quality import clean_counts


def _prefer_source(group: pd.DataFrame) -> pd.DataFrame:
    # If a live and an archived snapshot share a date, use live.
    if (group["source"] == "live").any():
        return group[group["source"] == "live"]
    # Avoid duplicates from multiple imported sources for the same day.
    preferred = group["source"].iloc[0]
    return group[group["source"] == preferred]


def canonical_snapshots(snapshots: pd.DataFrame) -> pd.DataFrame:
    """Select one source per observed day and remove probable coverage duplicates."""
    if snapshots.empty:
        return snapshots.copy()
    required = {"snapshot_date", "source", "job_id"}
    missing = required - set(snapshots.columns)
    if missing:
        raise ValueError(f"Snapshot data is missing required columns: {sorted(missing)}")
    groups = []
    for snapshot_date, group in snapshots.groupby("snapshot_date", sort=True):
        selected = _prefer_source(group).copy()
        selected["snapshot_date"] = snapshot_date
        groups.append(selected)
    if not groups:
        return snapshots.iloc[0:0].copy()
    return clean_counts(pd.concat(groups, ignore_index=True))


def build_summary(snapshots: pd.DataFrame) -> pd.DataFrame:
    h = canonical_snapshots(snapshots).copy()
    if h.empty:
        return pd.DataFrame()

    h["snapshot_date"] = pd.to_datetime(h["snapshot_date"])
    counts = (
        h.groupby(["snapshot_date", "category"])["job_id"]
        .nunique().unstack(fill_value=0).sort_index()
    )
    for category in config.CATEGORY_RULES:
        if category not in counts:
            counts[category] = 0

    counts.insert(0, "Total Jobs", counts.sum(axis=1))
    counts["Infrastructure Jobs"] = (
        counts["Data Center & Hardware"] + counts["Cloud Infrastructure & SRE"]
    )
    counts["Commercial Jobs"] = (
        counts["Sales & Business Development"] + counts["Customer Success & Solutions"]
    )
    counts["Technical Intensity %"] = (
        (counts["Infrastructure Jobs"] + counts["AI & Machine Learning"])
        / counts["Total Jobs"].replace(0, np.nan) * 100
    )
    counts["Infrastructure Share %"] = (
        counts["Infrastructure Jobs"] / counts["Total Jobs"].replace(0, np.nan) * 100
    )
    counts["AI Share %"] = (
        counts["AI & Machine Learning"] / counts["Total Jobs"].replace(0, np.nan) * 100
    )
    counts["Commercial Share %"] = (
        counts["Commercial Jobs"] / counts["Total Jobs"].replace(0, np.nan) * 100
    )

    dates = list(counts.index)
    additions, removals = [], []
    for i, day in enumerate(dates):
        current = set(h.loc[h["snapshot_date"] == day, "job_id"].astype(str))
        if i == 0:
            additions.append(np.nan)
            removals.append(np.nan)
        else:
            previous = set(h.loc[h["snapshot_date"] == dates[i - 1], "job_id"].astype(str))
            additions.append(len(current - previous))
            removals.append(len(previous - current))
    counts["Added Since Prior Snapshot"] = additions
    counts["Removed Since Prior Snapshot"] = removals
    counts["Net Change Since Prior Snapshot"] = (
        counts["Added Since Prior Snapshot"] - counts["Removed Since Prior Snapshot"]
    )
    counts["Days Since Prior Snapshot"] = counts.index.to_series().diff().dt.days
    counts["Net Change Per 30 Days"] = (
        counts["Net Change Since Prior Snapshot"]
        / counts["Days Since Prior Snapshot"].replace(0, np.nan) * 30
    )

    # Calendar-aware lags, crucial because Wayback snapshots are irregular.
    base = counts.reset_index().rename(columns={"snapshot_date": "date"})
    for lag in (7, 30, 90):
        lagged = base[["date", "Total Jobs", "Infrastructure Jobs", "AI & Machine Learning"]].copy()
        lagged["date"] = lagged["date"] + pd.Timedelta(days=lag)
        lagged = lagged.rename(columns={
            "Total Jobs": f"Total Jobs Lag {lag}d",
            "Infrastructure Jobs": f"Infrastructure Lag {lag}d",
            "AI & Machine Learning": f"AI Lag {lag}d",
        })
        base = pd.merge_asof(
            base.sort_values("date"),
            lagged.sort_values("date"),
            on="date",
            direction="backward",
            tolerance=pd.Timedelta(days=max(7, lag // 3)),
        )
        base[f"Total {lag}d Growth %"] = (
            base["Total Jobs"] / base[f"Total Jobs Lag {lag}d"] - 1
        ) * 100
        base[f"Infrastructure {lag}d Growth %"] = (
            base["Infrastructure Jobs"] / base[f"Infrastructure Lag {lag}d"] - 1
        ) * 100
        base[f"AI {lag}d Growth %"] = (
            base["AI & Machine Learning"] / base[f"AI Lag {lag}d"] - 1
        ) * 100

    return base.rename(columns={"date": "snapshot_date"})


def keyword_history(snapshots: pd.DataFrame) -> pd.DataFrame:
    h = canonical_snapshots(snapshots).copy()
    if h.empty:
        return pd.DataFrame()
    text = (
        h["title"].fillna("") + " " +
        h["description"].fillna("") + " " +
        h["departments"].fillna("")
    ).str.lower()
    rows = []
    for day, idx in h.groupby("snapshot_date").groups.items():
        row = {"snapshot_date": pd.to_datetime(day)}
        subset = text.loc[idx]
        for keyword in config.KEYWORDS:
            row[keyword] = int(subset.str.contains(keyword.lower(), regex=False).sum())
        rows.append(row)
    return pd.DataFrame(rows).sort_values("snapshot_date")


def change_ledger(snapshots: pd.DataFrame) -> pd.DataFrame:
    h = canonical_snapshots(snapshots).copy()
    if h.empty:
        return pd.DataFrame()
    h["snapshot_date"] = pd.to_datetime(h["snapshot_date"])
    dates = sorted(h["snapshot_date"].unique())
    rows = []
    for i in range(1, len(dates)):
        current = h[h["snapshot_date"] == dates[i]].set_index("job_id")
        previous = h[h["snapshot_date"] == dates[i-1]].set_index("job_id")
        for job_id in current.index.difference(previous.index):
            r = current.loc[job_id]
            rows.append({
                "snapshot_date": dates[i], "change": "Added", "job_id": job_id,
                "title": r.get("title", ""), "category": r.get("category", ""),
                "location": r.get("location", ""), "url": r.get("absolute_url", "")
            })
        for job_id in previous.index.difference(current.index):
            r = previous.loc[job_id]
            rows.append({
                "snapshot_date": dates[i], "change": "Removed", "job_id": job_id,
                "title": r.get("title", ""), "category": r.get("category", ""),
                "location": r.get("location", ""), "url": r.get("absolute_url", "")
            })
    return pd.DataFrame(rows)


def merge_prices(summary: pd.DataFrame, prices: pd.DataFrame) -> pd.DataFrame:
    if summary.empty:
        return summary
    s = summary.sort_values("snapshot_date").copy()
    if prices.empty:
        s["close"] = np.nan
        for window in config.FORWARD_WINDOWS:
            s[f"Forward {window}D Return %"] = np.nan
        return s
    p = prices.copy()
    p["date"] = pd.to_datetime(p["date"])
    p = p.sort_values("date")
    merged = pd.merge_asof(
        s,
        p,
        left_on="snapshot_date",
        right_on="date",
        direction="backward",
        tolerance=pd.Timedelta(days=5),
    )
    for window in config.FORWARD_WINDOWS:
        p[f"Forward {window}D Return %"] = (p["close"].shift(-window) / p["close"] - 1) * 100
    forward_cols = ["date"] + [f"Forward {w}D Return %" for w in config.FORWARD_WINDOWS]
    merged = merged.merge(p[forward_cols], on="date", how="left")
    return merged


SIGNALS = [
    "Total 30d Growth %",
    "Infrastructure 30d Growth %",
    "AI 30d Growth %",
    "Net Change Per 30 Days",
    "Technical Intensity %",
    "Infrastructure Share %",
    "AI Share %",
    "Commercial Share %",
]


def backtest_table(dataset: pd.DataFrame) -> pd.DataFrame:
    rows = []
    if dataset.empty:
        return pd.DataFrame()
    for signal in SIGNALS:
        if signal not in dataset:
            continue
        for window in config.FORWARD_WINDOWS:
            target = f"Forward {window}D Return %"
            sample = dataset[[signal, target]].replace([np.inf, -np.inf], np.nan).dropna()
            n = len(sample)
            result = {
                "Signal": signal,
                "Forward Window": f"{window} trading days",
                "Observations": n,
                "Pearson Correlation": np.nan,
                "Spearman Correlation": np.nan,
                "P-Value": np.nan,
                "Positive-Signal Hit Rate %": np.nan,
                "Top vs Bottom Quartile Spread %": np.nan,
                "Status": "Insufficient",
            }
            if n >= config.MIN_CORRELATION_OBSERVATIONS and sample[signal].nunique() > 2:
                pearson, p_value = stats.pearsonr(sample[signal], sample[target])
                spearman, _ = stats.spearmanr(sample[signal], sample[target])
                positive = sample[sample[signal] > 0]
                hit = (positive[target] > 0).mean() * 100 if len(positive) else np.nan
                q1, q3 = sample[signal].quantile([0.25, 0.75])
                spread = (
                    sample.loc[sample[signal] >= q3, target].mean()
                    - sample.loc[sample[signal] <= q1, target].mean()
                )
                result.update({
                    "Pearson Correlation": pearson,
                    "Spearman Correlation": spearman,
                    "P-Value": p_value,
                    "Positive-Signal Hit Rate %": hit,
                    "Top vs Bottom Quartile Spread %": spread,
                    "Status": (
                        "Research-ready"
                        if n >= config.MIN_RESEARCH_READY_OBSERVATIONS
                        else "Preliminary"
                    ),
                })
            rows.append(result)
    return pd.DataFrame(rows)


def historical_percentile(series: pd.Series) -> float:
    clean = series.dropna()
    if clean.empty:
        return np.nan
    latest = clean.iloc[-1]
    return float((clean <= latest).mean() * 100)


def research_note(summary: pd.DataFrame, keywords: pd.DataFrame) -> str:
    if summary.empty:
        return "No hiring history is available yet."
    latest = summary.iloc[-1]
    prior = summary.iloc[-2] if len(summary) > 1 else None
    paragraphs = []
    paragraphs.append(
        f"Nebius currently has {int(latest['Total Jobs'])} active public openings."
    )
    if prior is not None:
        delta = int(latest["Total Jobs"] - prior["Total Jobs"])
        days = int(latest.get("Days Since Prior Snapshot") or 0)
        direction = "increased" if delta > 0 else "decreased" if delta < 0 else "was unchanged"
        paragraphs.append(
            f"Compared with the prior observed snapshot {days} days earlier, "
            f"the total {direction} by {abs(delta)} roles."
        )

    infra_pct = historical_percentile(summary["Infrastructure Jobs"])
    ai_pct = historical_percentile(summary["AI & Machine Learning"])
    paragraphs.append(
        f"Infrastructure openings are at the {infra_pct:.0f}th historical percentile; "
        f"AI/ML openings are at the {ai_pct:.0f}th percentile."
    )

    if not keywords.empty and len(keywords) > 1:
        changes = {}
        for keyword in config.KEYWORDS:
            changes[keyword] = int(keywords.iloc[-1][keyword] - keywords.iloc[-2][keyword])
        strongest = sorted(changes.items(), key=lambda x: abs(x[1]), reverse=True)[:3]
        readable = ", ".join(f"{k} {v:+d}" for k, v in strongest)
        paragraphs.append(f"Largest keyword changes versus the prior snapshot: {readable}.")
    paragraphs.append(
        "These observations describe hiring intent, not completed hires or revenue. "
        "Use them as evidence to investigate alongside capacity announcements, guidance, "
        "customer wins, and estimate revisions."
    )
    return "\n\n".join(paragraphs)
