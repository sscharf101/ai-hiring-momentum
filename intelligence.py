from __future__ import annotations

import math
import numpy as np
import pandas as pd

import config
from analytics import canonical_snapshots, historical_percentile
from classify import matches_any


def infer_initiatives(snapshots: pd.DataFrame) -> pd.DataFrame:
    """Create one row per job x inferred initiative for every observed snapshot."""
    h = canonical_snapshots(snapshots).copy()
    if h.empty:
        return pd.DataFrame(columns=[
            "snapshot_date", "job_id", "title", "location",
            "initiative", "matched_terms", "raw_score"
        ])

    # Titles only: see classify.py for why descriptions are excluded.
    text = h["title"].fillna("").str.lower()

    rows: list[dict] = []
    for idx, job in h.iterrows():
        job_text = text.loc[idx]
        for initiative, rule in config.INITIATIVE_RULES.items():
            matches = [term for term in rule["terms"] if matches_any(job_text, (term,))]
            if matches:
                rows.append({
                    "snapshot_date": pd.to_datetime(job["snapshot_date"]),
                    "job_id": str(job["job_id"]),
                    "title": job.get("title", ""),
                    "location": job.get("location", ""),
                    "initiative": initiative,
                    "matched_terms": ", ".join(matches),
                    "raw_score": len(matches) * float(rule.get("weight", 1.0)),
                })
    return pd.DataFrame(rows)


def initiative_history(inferred: pd.DataFrame) -> pd.DataFrame:
    if inferred.empty:
        return pd.DataFrame()
    history = (
        inferred.groupby(["snapshot_date", "initiative"])["job_id"]
        .nunique()
        .unstack(fill_value=0)
        .sort_index()
        .reset_index()
    )
    for initiative in config.INITIATIVE_RULES:
        if initiative not in history:
            history[initiative] = 0
    return history


def initiative_snapshot_table(inferred: pd.DataFrame) -> pd.DataFrame:
    if inferred.empty:
        return pd.DataFrame()
    latest_date = inferred["snapshot_date"].max()
    latest = inferred[inferred["snapshot_date"] == latest_date]
    table = (
        latest.groupby("initiative")
        .agg(
            active_jobs=("job_id", "nunique"),
            weighted_mentions=("raw_score", "sum"),
            locations=("location", "nunique"),
        )
        .reset_index()
    )
    table["historical_percentile"] = np.nan
    hist = initiative_history(inferred)
    for i, row in table.iterrows():
        initiative = row["initiative"]
        if initiative in hist:
            table.loc[i, "historical_percentile"] = historical_percentile(hist[initiative])
    return table.sort_values(
        ["historical_percentile", "active_jobs"],
        ascending=False
    )


def _nearest_prior_value(
    series: pd.Series,
    dates: pd.Series,
    current_date: pd.Timestamp,
    lag_days: int,
    tolerance_days: int,
) -> float:
    target = current_date - pd.Timedelta(days=lag_days)
    eligible = pd.DataFrame({"date": dates, "value": series}).dropna()
    eligible = eligible[
        (eligible["date"] <= target) &
        (eligible["date"] >= target - pd.Timedelta(days=tolerance_days))
    ]
    if eligible.empty:
        return np.nan
    return float(eligible.sort_values("date").iloc[-1]["value"])


def acceleration_table(summary: pd.DataFrame) -> pd.DataFrame:
    """Estimate calendar-aware velocity and acceleration for major hiring series."""
    if summary.empty:
        return pd.DataFrame()

    s = summary.sort_values("snapshot_date").copy()
    s["snapshot_date"] = pd.to_datetime(s["snapshot_date"])
    latest = s.iloc[-1]
    current_date = latest["snapshot_date"]

    series_list = [
        "Total Jobs",
        "Infrastructure Jobs",
        "AI & Machine Learning",
        "Commercial Jobs",
        "Technical Intensity %",
    ]

    rows = []
    for name in series_list:
        current = float(latest.get(name, np.nan))
        prior_30 = _nearest_prior_value(
            s[name], s["snapshot_date"], current_date, 30, 20
        )
        prior_60 = _nearest_prior_value(
            s[name], s["snapshot_date"], current_date, 60, 30
        )
        prior_90 = _nearest_prior_value(
            s[name], s["snapshot_date"], current_date, 90, 45
        )

        velocity_30 = current - prior_30 if pd.notna(prior_30) else np.nan
        previous_velocity_30 = (
            prior_30 - prior_60
            if pd.notna(prior_30) and pd.notna(prior_60)
            else np.nan
        )
        acceleration_30 = (
            velocity_30 - previous_velocity_30
            if pd.notna(velocity_30) and pd.notna(previous_velocity_30)
            else np.nan
        )
        velocity_90 = current - prior_90 if pd.notna(prior_90) else np.nan

        rows.append({
            "Series": name,
            "Current": current,
            "30D Velocity": velocity_30,
            "Prior 30D Velocity": previous_velocity_30,
            "30D Acceleration": acceleration_30,
            "90D Velocity": velocity_90,
            "Historical Percentile": historical_percentile(s[name]),
        })
    return pd.DataFrame(rows)


def geographic_intelligence(snapshots: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    h = canonical_snapshots(snapshots).copy()
    if h.empty:
        return pd.DataFrame(), pd.DataFrame()
    h["snapshot_date"] = pd.to_datetime(h["snapshot_date"])
    dates = sorted(h["snapshot_date"].unique())
    latest = h[h["snapshot_date"] == dates[-1]]
    previous = h[h["snapshot_date"] == dates[-2]] if len(dates) > 1 else h.iloc[0:0]

    latest_counts = latest.groupby("location")["job_id"].nunique()
    previous_counts = previous.groupby("location")["job_id"].nunique()
    locations = sorted(set(latest_counts.index) | set(previous_counts.index))

    comparison = pd.DataFrame({
        "Location": locations,
        "Current Jobs": [int(latest_counts.get(x, 0)) for x in locations],
        "Prior Jobs": [int(previous_counts.get(x, 0)) for x in locations],
    })
    comparison["Change"] = comparison["Current Jobs"] - comparison["Prior Jobs"]
    comparison["Status"] = np.select(
        [
            (comparison["Current Jobs"] > 0) & (comparison["Prior Jobs"] == 0),
            (comparison["Current Jobs"] == 0) & (comparison["Prior Jobs"] > 0),
            comparison["Change"] > 0,
            comparison["Change"] < 0,
        ],
        ["New location", "Exited", "Expanded", "Contracted"],
        default="Unchanged",
    )

    breadth = (
        h.groupby("snapshot_date")["location"]
        .nunique()
        .reset_index(name="Distinct Locations")
        .sort_values("snapshot_date")
    )
    breadth["Breadth Change"] = breadth["Distinct Locations"].diff()
    return comparison.sort_values("Change", ascending=False), breadth


def lead_lag_keyword_return_analysis(
    keyword_history: pd.DataFrame,
    dataset: pd.DataFrame,
) -> pd.DataFrame:
    """Rank keyword levels/changes against forward stock returns."""
    if keyword_history.empty or dataset.empty:
        return pd.DataFrame()

    kw = keyword_history.copy()
    kw["snapshot_date"] = pd.to_datetime(kw["snapshot_date"])
    data = dataset.copy()
    data["snapshot_date"] = pd.to_datetime(data["snapshot_date"])
    merged = data.merge(kw, on="snapshot_date", how="left")

    rows = []
    for keyword in config.KEYWORDS:
        if keyword not in merged:
            continue
        merged[f"{keyword} change"] = merged[keyword].diff()
        for signal_name in (keyword, f"{keyword} change"):
            for window in config.FORWARD_WINDOWS:
                target = f"Forward {window}D Return %"
                sample = merged[[signal_name, target]].replace(
                    [np.inf, -np.inf], np.nan
                ).dropna()
                n = len(sample)
                spearman = np.nan
                pearson = np.nan
                if n >= 5 and sample[signal_name].nunique() > 1:
                    pearson = sample[signal_name].corr(sample[target], method="pearson")
                    spearman = sample[signal_name].corr(sample[target], method="spearman")
                rows.append({
                    "Keyword Signal": signal_name,
                    "Forward Window": f"{window}D",
                    "Observations": n,
                    "Pearson": pearson,
                    "Spearman": spearman,
                    "Absolute Spearman": abs(spearman) if pd.notna(spearman) else np.nan,
                    "Status": (
                        "Preliminary" if 5 <= n < 30
                        else "Research-ready" if n >= 30
                        else "Insufficient"
                    ),
                })
    return pd.DataFrame(rows).sort_values(
        ["Absolute Spearman", "Observations"],
        ascending=False,
        na_position="last",
    )


def event_lead_analysis(
    summary: pd.DataFrame,
    events: pd.DataFrame,
    lead_days: int = 60,
) -> pd.DataFrame:
    """Measure observed hiring change before manually logged events."""
    if summary.empty or events.empty:
        return pd.DataFrame()
    s = summary.sort_values("snapshot_date").copy()
    s["snapshot_date"] = pd.to_datetime(s["snapshot_date"])
    e = events.copy()
    e["event_date"] = pd.to_datetime(e["event_date"])

    rows = []
    for _, event in e.iterrows():
        before = s[s["snapshot_date"] <= event["event_date"]].tail(1)
        baseline = s[
            s["snapshot_date"] <= event["event_date"] - pd.Timedelta(days=lead_days)
        ].tail(1)
        if before.empty or baseline.empty:
            continue
        before_row = before.iloc[0]
        base_row = baseline.iloc[0]
        rows.append({
            "Event Date": event["event_date"],
            "Event Type": event["event_type"],
            "Event": event["title"],
            "Baseline Snapshot": base_row["snapshot_date"],
            "Latest Pre-Event Snapshot": before_row["snapshot_date"],
            "Total Jobs Change": before_row["Total Jobs"] - base_row["Total Jobs"],
            "Infrastructure Change": (
                before_row["Infrastructure Jobs"] - base_row["Infrastructure Jobs"]
            ),
            "AI / ML Change": (
                before_row["AI & Machine Learning"] - base_row["AI & Machine Learning"]
            ),
            "Commercial Change": (
                before_row["Commercial Jobs"] - base_row["Commercial Jobs"]
            ),
        })
    return pd.DataFrame(rows).sort_values("Event Date", ascending=False)


def _score_from_percentile(percentile: float) -> float:
    if pd.isna(percentile):
        return 50.0
    return float(np.clip(percentile, 0, 100))


def confidence_score(
    summary: pd.DataFrame,
    inferred: pd.DataFrame,
    snapshots: pd.DataFrame,
) -> tuple[float, pd.DataFrame, str]:
    """Create a transparent descriptive expansion score, not a trade signal."""
    if summary.empty:
        return np.nan, pd.DataFrame(), "No data"

    accel = acceleration_table(summary)
    latest = summary.iloc[-1]
    geo, breadth = geographic_intelligence(snapshots)
    initiative_table = initiative_snapshot_table(inferred)

    def accel_percentile(series_name: str) -> float:
        row = accel[accel["Series"] == series_name]
        return float(row.iloc[0]["Historical Percentile"]) if len(row) else 50.0

    initiative_percentile = (
        float(initiative_table["historical_percentile"].mean())
        if not initiative_table.empty else 50.0
    )
    breadth_pct = (
        historical_percentile(breadth["Distinct Locations"])
        if not breadth.empty else 50.0
    )

    components = {
        "Hiring acceleration": accel_percentile("Total Jobs"),
        "Infrastructure expansion": accel_percentile("Infrastructure Jobs"),
        "AI / ML expansion": accel_percentile("AI & Machine Learning"),
        "Initiative intensity": initiative_percentile,
        "Geographic expansion": breadth_pct,
        "Commercial expansion": accel_percentile("Commercial Jobs"),
        "Posting breadth": historical_percentile(summary["Total Jobs"]),
    }

    rows = []
    weighted = 0.0
    for component, weight in config.SIGNAL_COMPONENT_WEIGHTS.items():
        score = _score_from_percentile(components.get(component, 50.0))
        contribution = score * weight
        weighted += contribution
        rows.append({
            "Component": component,
            "Score": score,
            "Weight": weight,
            "Weighted Contribution": contribution,
        })

    coverage = len(summary)
    label = (
        "High expansion intensity" if weighted >= 75
        else "Moderate expansion intensity" if weighted >= 60
        else "Balanced / mixed" if weighted >= 40
        else "Low expansion intensity"
    )
    if coverage < 10:
        label += " — low historical confidence"
    elif coverage < 30:
        label += " — preliminary confidence"
    else:
        label += " — stronger historical confidence"
    return weighted, pd.DataFrame(rows), label


def differentiated_questions(
    summary: pd.DataFrame,
    inferred: pd.DataFrame,
    keyword_returns: pd.DataFrame,
    event_leads: pd.DataFrame,
    snapshots: pd.DataFrame,
) -> pd.DataFrame:
    """Create concise answers to the terminal's core research questions."""
    answers = []

    if summary.empty:
        return pd.DataFrame([
            {
                "Question": "Is hiring accelerating?",
                "Answer": "No usable hiring snapshots have been loaded yet.",
                "Evidence Quality": "Insufficient",
            },
            {
                "Question": "Is engineering hiring leading announcements?",
                "Answer": "Collect or import historical snapshots and add events first.",
                "Evidence Quality": "Insufficient",
            },
            {
                "Question": "Which keywords relate to forward returns?",
                "Answer": "Update price history and collect multiple hiring snapshots first.",
                "Evidence Quality": "Insufficient",
            },
            {
                "Question": "Is Nebius building something new?",
                "Answer": "No job-description evidence has been loaded yet.",
                "Evidence Quality": "Insufficient",
            },
            {
                "Question": "Are hiring locations changing?",
                "Answer": "At least two observed snapshots are required.",
                "Evidence Quality": "Insufficient",
            },
        ])

    accel = acceleration_table(summary)
    initiative_table = initiative_snapshot_table(inferred)
    geo, _ = geographic_intelligence(snapshots)

    if accel.empty or "Series" not in accel.columns:
        total = pd.DataFrame()
        infra = pd.DataFrame()
    else:
        total = accel[accel["Series"] == "Total Jobs"]
        infra = accel[accel["Series"] == "Infrastructure Jobs"]

    hiring_answer = "Insufficient history."
    if len(total):
        r = total.iloc[0]
        if pd.notna(r["30D Acceleration"]):
            hiring_answer = (
                f"30-day hiring acceleration is {r['30D Acceleration']:+.1f} roles "
                f"versus the prior 30-day interval."
            )
        else:
            hiring_answer = (
                f"Total hiring is at the {r['Historical Percentile']:.0f}th "
                "historical percentile, but acceleration cannot yet be measured reliably."
            )
    answers.append({
        "Question": "Is hiring accelerating?",
        "Answer": hiring_answer,
        "Evidence Quality": "Descriptive",
    })

    event_answer = (
        "Add customer, earnings, and capacity events in the Events tab to test this."
        if event_leads.empty else
        f"{len(event_leads)} events have usable pre-event hiring comparisons."
    )
    answers.append({
        "Question": "Is engineering hiring leading customer or company announcements?",
        "Answer": event_answer,
        "Evidence Quality": "Event study",
    })

    keyword_answer = "Insufficient matched observations."
    usable = keyword_returns.dropna(subset=["Spearman"])
    if len(usable):
        best = usable.iloc[0]
        keyword_answer = (
            f"Strongest preliminary relationship: {best['Keyword Signal']} versus "
            f"{best['Forward Window']} returns, Spearman {best['Spearman']:.2f} "
            f"across {int(best['Observations'])} observations."
        )
    answers.append({
        "Question": "Which keywords have the strongest historical relationship with returns?",
        "Answer": keyword_answer,
        "Evidence Quality": "Statistical / small sample",
    })

    product_answer = "No inferred initiatives."
    if not initiative_table.empty:
        top = initiative_table.head(3)
        product_answer = "; ".join(
            f"{r['initiative']} ({int(r['active_jobs'])} jobs, "
            f"{r['historical_percentile']:.0f}th percentile)"
            for _, r in top.iterrows()
        )
    answers.append({
        "Question": "Is Nebius building something new before management discusses it?",
        "Answer": f"Most elevated inferred initiatives: {product_answer}",
        "Evidence Quality": "Text classification hypothesis",
    })

    geo_answer = "No location comparison available."
    if not geo.empty:
        notable = geo[geo["Status"].isin(["New location", "Expanded"])].head(3)
        if len(notable):
            geo_answer = "; ".join(
                f"{r['Location']}: {r['Status']} ({int(r['Change']):+d})"
                for _, r in notable.iterrows()
            )
    answers.append({
        "Question": "Are hiring locations changing?",
        "Answer": geo_answer,
        "Evidence Quality": "Observed postings",
    })

    return pd.DataFrame(answers)
