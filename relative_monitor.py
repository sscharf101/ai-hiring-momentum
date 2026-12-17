from __future__ import annotations

from dataclasses import dataclass
import math
import numpy as np
import pandas as pd

import config
from classify import matches_any


CAPACITY_CATEGORIES = {
    "Data Center & Hardware",
    "Cloud Infrastructure & SRE",
}
UTILIZATION_CATEGORIES = {
    "AI & Machine Learning",
    "Cloud Infrastructure & SRE",
    "Customer Success & Solutions",
    "Product & Design",
}
COMMERCIAL_CATEGORIES = {
    "Sales & Business Development",
    "Customer Success & Solutions",
}
INFRASTRUCTURE_CATEGORIES = {
    "Data Center & Hardware",
    "Cloud Infrastructure & SRE",
}


def _contains_any(text: pd.Series, terms: list[str]) -> pd.Series:
    return text.map(lambda value: matches_any(value, terms)).astype(bool)


def add_operating_flags(frame: pd.DataFrame) -> pd.DataFrame:
    if frame.empty:
        return frame.copy()

    out = frame.copy()
    # Titles only: see classify.py for why descriptions are excluded.
    text = out["title"].fillna("").str.lower()

    capacity_terms = (
        config.INITIATIVE_RULES["Data Center Buildout"]["terms"]
        + config.INITIATIVE_RULES["High-Performance Networking"]["terms"]
        + config.INITIATIVE_RULES["GPU Compute Platform"]["terms"]
    )
    utilization_terms = (
        config.INITIATIVE_RULES["Inference Platform"]["terms"]
        + config.INITIATIVE_RULES["Storage & Data Platform"]["terms"]
        + config.INITIATIVE_RULES["Training Platform"]["terms"]
        + config.INITIATIVE_RULES["Cloud Control Plane"]["terms"]
    )
    commercial_terms = config.INITIATIVE_RULES[
        "Enterprise Commercialization"
    ]["terms"]

    out["Capacity"] = (
        out["category"].isin(CAPACITY_CATEGORIES)
        | _contains_any(text, capacity_terms)
    )
    out["Utilization"] = (
        out["category"].isin(UTILIZATION_CATEGORIES)
        | _contains_any(text, utilization_terms)
    )
    out["Commercial"] = (
        out["category"].isin(COMMERCIAL_CATEGORIES)
        | _contains_any(text, commercial_terms)
    )
    out["Infrastructure"] = out["category"].isin(INFRASTRUCTURE_CATEGORIES)
    out["AI / ML"] = out["category"].eq("AI & Machine Learning")
    out["Total"] = True
    return out


def weekly_job_snapshots(peer_snapshots: pd.DataFrame) -> pd.DataFrame:
    """
    Select the latest actual snapshot in each company/week.
    Missing weeks remain missing; no observation is forward-filled.
    """
    if peer_snapshots.empty:
        return pd.DataFrame()

    data = peer_snapshots.copy()
    data["snapshot_date"] = pd.to_datetime(
        data["snapshot_date"], errors="coerce"
    )
    data = data.dropna(subset=["snapshot_date", "company", "job_id"])
    data["week_end"] = (
        data["snapshot_date"].dt.to_period("W-SUN").dt.end_time.dt.normalize()
    )

    latest_dates = (
        data.groupby(["company", "week_end"], as_index=False)["snapshot_date"]
        .max()
        .rename(columns={"snapshot_date": "selected_snapshot_date"})
    )
    data = data.merge(latest_dates, on=["company", "week_end"], how="inner")
    data = data[data["snapshot_date"] == data["selected_snapshot_date"]]

    selected_groups = []
    for (_, _), group in data.groupby(["company", "week_end"], sort=True):
        # Stable ATS job IDs are the primary deduplication key. Separate requisitions
        # can legitimately share the same title, location and department, so the
        # weekly research panel does not collapse distinct IDs by fingerprint.
        selected_groups.append(
            group.drop_duplicates(
                ["snapshot_date", "company", "job_id"],
                keep="last",
            )
        )
    if not selected_groups:
        return pd.DataFrame()
    return add_operating_flags(
        pd.concat(selected_groups, ignore_index=True)
    )


def _metric_job_ids(group: pd.DataFrame, metric: str) -> set[str]:
    if metric == "Total":
        selected = group
    else:
        selected = group[group[metric]]
    return set(selected["job_id"].astype(str))


def build_weekly_summary(peer_snapshots: pd.DataFrame) -> pd.DataFrame:
    jobs = weekly_job_snapshots(peer_snapshots)
    if jobs.empty:
        return pd.DataFrame()

    rows = []
    metrics = config.TRADER_METRICS
    for (company, week_end), group in jobs.groupby(
        ["company", "week_end"], sort=True
    ):
        row = {
            "company": company,
            "week_end": pd.to_datetime(week_end),
            "snapshot_date": group["snapshot_date"].max(),
            "Distinct Locations": int(
                group["location"].replace("", np.nan).nunique()
            ),
        }
        for metric in metrics:
            row[metric] = len(_metric_job_ids(group, metric))
        rows.append(row)

    return pd.DataFrame(rows).sort_values(["company", "week_end"])


def build_weekly_flows(peer_snapshots: pd.DataFrame) -> pd.DataFrame:
    jobs = weekly_job_snapshots(peer_snapshots)
    if jobs.empty:
        return pd.DataFrame()

    rows = []
    for company, company_jobs in jobs.groupby("company"):
        weeks = sorted(company_jobs["week_end"].unique())
        for position, week_end in enumerate(weeks):
            current = company_jobs[company_jobs["week_end"] == week_end]
            prior = (
                company_jobs[
                    company_jobs["week_end"] == weeks[position - 1]
                ]
                if position > 0
                else current.iloc[0:0]
            )
            for metric in config.TRADER_METRICS:
                current_ids = _metric_job_ids(current, metric)
                prior_ids = _metric_job_ids(prior, metric)
                rows.append({
                    "company": company,
                    "week_end": pd.to_datetime(week_end),
                    "metric": metric,
                    "Added": len(current_ids - prior_ids)
                    if position > 0 else np.nan,
                    "Removed": len(prior_ids - current_ids)
                    if position > 0 else np.nan,
                    "Net Flow": (
                        len(current_ids - prior_ids)
                        - len(prior_ids - current_ids)
                    ) if position > 0 else np.nan,
                })
    return pd.DataFrame(rows)


def _valid_lag(
    group: pd.DataFrame,
    value_column: str,
    periods: int,
    min_days: int,
    max_days: int,
) -> tuple[pd.Series, pd.Series]:
    lag_value = group[value_column].shift(periods)
    lag_date = group["week_end"].shift(periods)
    day_gap = (group["week_end"] - lag_date).dt.days
    valid = day_gap.between(min_days, max_days)
    return lag_value.where(valid), day_gap.where(valid)


def _expanding_percentile(series: pd.Series) -> pd.Series:
    values = pd.to_numeric(series, errors="coerce")
    output = []
    history = []
    for value in values:
        if pd.isna(value):
            output.append(np.nan)
            continue
        history.append(float(value))
        output.append(
            100.0 * sum(item <= value for item in history) / len(history)
        )
    return pd.Series(output, index=series.index, dtype=float)


def build_metric_panel(peer_snapshots: pd.DataFrame) -> pd.DataFrame:
    weekly = build_weekly_summary(peer_snapshots)
    flows = build_weekly_flows(peer_snapshots)
    if weekly.empty:
        return pd.DataFrame()

    long = weekly.melt(
        id_vars=[
            "company", "week_end", "snapshot_date", "Distinct Locations"
        ],
        value_vars=config.TRADER_METRICS,
        var_name="metric",
        value_name="Current",
    ).sort_values(["company", "metric", "week_end"])

    panels = []
    for (_, _), group in long.groupby(
        ["company", "metric"], sort=False
    ):
        group = group.copy().sort_values("week_end")
        group["Lag 1W"], _ = _valid_lag(
            group, "Current", 1, 4, 10
        )
        group["Lag 4W"], _ = _valid_lag(
            group, "Current", 4, 21, 35
        )
        group["Lag 12W"], _ = _valid_lag(
            group, "Current", 12, 70, 98
        )

        for label, lag in [
            ("1W", "Lag 1W"),
            ("4W", "Lag 4W"),
            ("12W", "Lag 12W"),
        ]:
            group[f"Absolute Change {label}"] = group["Current"] - group[lag]
            group[f"Growth {label} %"] = (
                group["Current"] / group[lag].replace(0, np.nan) - 1
            ) * 100

        group["Previous 4W Growth %"] = group["Growth 4W %"].shift(1)
        group["4W Acceleration pp"] = (
            group["Growth 4W %"] - group["Previous 4W Growth %"]
        )
        group["Historical Percentile"] = _expanding_percentile(
            group["Growth 4W %"]
        )
        group["Growth Readings"] = group["Growth 4W %"].notna().cumsum()
        group["Acceleration Percentile"] = _expanding_percentile(
            group["4W Acceleration pp"]
        )
        panels.append(group)

    panel = pd.concat(panels, ignore_index=True)
    panel = panel.merge(
        flows,
        on=["company", "week_end", "metric"],
        how="left",
    )

    total_lag = (
        panel[panel["metric"] == "Total"][
            ["company", "week_end", "Lag 4W"]
        ]
        .rename(columns={"Lag 4W": "Company Total 4W Ago"})
    )
    panel = panel.merge(
        total_lag, on=["company", "week_end"], how="left"
    )
    panel["Normalized 4W Change % of Company"] = (
        panel["Absolute Change 4W"]
        / panel["Company Total 4W Ago"].replace(0, np.nan)
        * 100
    )

    # Company-specific divergence uses a leave-one-out peer median. Including
    # the subject company in its own benchmark would mechanically dilute the
    # divergence we are trying to measure.
    peer_medians = []
    for (_, _), group in panel.groupby(["week_end", "metric"], sort=False):
        for index, row in group.iterrows():
            peers_only = group.loc[
                group["company"] != row["company"], "Growth 4W %"
            ].dropna()
            peer_medians.append((
                index,
                float(peers_only.median()) if len(peers_only) else np.nan,
            ))
    peer_frame = pd.DataFrame(
        peer_medians,
        columns=["index", "Peer Median 4W Growth %"],
    ).set_index("index")
    panel = panel.join(peer_frame)
    panel["Peer Divergence pp"] = (
        panel["Growth 4W %"] - panel["Peer Median 4W Growth %"]
    )

    panel["Data Quality Score"] = 100.0
    panel.loc[panel["Lag 1W"].isna(), "Data Quality Score"] -= 20
    panel.loc[panel["Lag 4W"].isna(), "Data Quality Score"] -= 45
    panel.loc[
        panel["Company Total 4W Ago"].isna(), "Data Quality Score"
    ] -= 15
    panel["Data Quality Score"] = panel["Data Quality Score"].clip(0, 100)

    persistence_values = []
    for (_, _), group in panel.groupby(["company", "metric"], sort=False):
        positive_run = 0
        negative_run = 0
        for _, row in group.sort_values("week_end").iterrows():
            divergence = row["Peer Divergence pp"]
            growth = row["Growth 4W %"]
            if pd.notna(divergence) and pd.notna(growth):
                if divergence > 0 and growth > 0:
                    positive_run += 1
                    negative_run = 0
                    persistence_values.append(
                        (row.name, positive_run, 0)
                    )
                elif divergence < 0 and growth < 0:
                    negative_run += 1
                    positive_run = 0
                    persistence_values.append(
                        (row.name, 0, negative_run)
                    )
                else:
                    positive_run = negative_run = 0
                    persistence_values.append((row.name, 0, 0))
            else:
                positive_run = negative_run = 0
                persistence_values.append((row.name, 0, 0))

    persistence = pd.DataFrame(
        persistence_values,
        columns=["index", "Positive Persistence", "Negative Persistence"],
    ).set_index("index")
    panel = panel.join(persistence)

    return panel.sort_values(["week_end", "company", "metric"])


def _severity(row: pd.Series, direction: str) -> float:
    quality = float(row.get("Data Quality Score", 0) or 0)
    if direction == "positive":
        magnitude = np.clip(
            (row["Growth 4W %"] - config.ANOMALY_POSITIVE_GROWTH_PCT)
            / 30 * 100,
            0,
            100,
        )
        relative = np.clip(
            (
                row["Peer Divergence pp"]
                - config.ANOMALY_POSITIVE_PEER_DIVERGENCE_PP
            )
            / 30 * 100,
            0,
            100,
        )
        unusual = row["Historical Percentile"]
        persistence = min(
            float(row.get("Positive Persistence", 0)) / 4 * 100,
            100,
        )
    else:
        magnitude = np.clip(
            (
                config.ANOMALY_NEGATIVE_GROWTH_PCT
                - row["Growth 4W %"]
            )
            / 30 * 100,
            0,
            100,
        )
        relative = np.clip(
            (
                config.ANOMALY_NEGATIVE_PEER_DIVERGENCE_PP
                - row["Peer Divergence pp"]
            )
            / 30 * 100,
            0,
            100,
        )
        unusual = 100 - row["Historical Percentile"]
        persistence = min(
            float(row.get("Negative Persistence", 0)) / 4 * 100,
            100,
        )

    return float(
        0.30 * magnitude
        + 0.30 * relative
        + 0.20 * unusual
        + 0.10 * persistence
        + 0.10 * quality
    )


def build_anomaly_history(metric_panel: pd.DataFrame) -> pd.DataFrame:
    if metric_panel.empty:
        return pd.DataFrame()

    panel = metric_panel.copy()
    # An expanding percentile means nothing on a few readings: the first one
    # is always the 100th. Apply the same minimum history in both directions.
    enough_history = (
        panel["Growth Readings"] >= config.ANOMALY_MIN_GROWTH_READINGS
    )
    positive = (
        enough_history
        & (panel["Growth 4W %"] > config.ANOMALY_POSITIVE_GROWTH_PCT)
        & (
            panel["Peer Divergence pp"]
            > config.ANOMALY_POSITIVE_PEER_DIVERGENCE_PP
        )
        & (
            panel["Historical Percentile"]
            >= config.ANOMALY_HISTORICAL_PERCENTILE_HIGH
        )
        & (panel["Positive Persistence"] >= 2)
        & (
            panel["Data Quality Score"]
            >= config.ANOMALY_MIN_DATA_QUALITY
        )
    )
    negative = (
        enough_history
        & (panel["Removed"] > panel["Added"])
        & (panel["Growth 4W %"] < config.ANOMALY_NEGATIVE_GROWTH_PCT)
        & (
            panel["Peer Divergence pp"]
            < config.ANOMALY_NEGATIVE_PEER_DIVERGENCE_PP
        )
        & (
            panel["Historical Percentile"]
            <= config.ANOMALY_HISTORICAL_PERCENTILE_LOW
        )
        & (
            panel["Data Quality Score"]
            >= config.ANOMALY_MIN_DATA_QUALITY
        )
    )

    panel["Direction"] = np.select(
        [positive, negative],
        ["Positive", "Negative"],
        default="None",
    )
    panel["Flagged"] = panel["Direction"] != "None"
    panel["Severity"] = [
        _severity(row, row["Direction"].lower())
        if row["Direction"] != "None"
        else 0.0
        for _, row in panel.iterrows()
    ]

    states = []
    for (_, _), group in panel.groupby(["company", "metric"], sort=False):
        prior_flagged = False
        prior_severity = 0.0
        prior_direction = "None"
        for index, row in group.sort_values("week_end").iterrows():
            current_flagged = bool(row["Flagged"])
            if current_flagged and not prior_flagged:
                state = "New anomaly"
            elif current_flagged and prior_flagged:
                if row["Direction"] != prior_direction:
                    state = "New anomaly"
                elif row["Severity"] > prior_severity + 7:
                    state = "Strengthening anomaly"
                elif row["Severity"] < prior_severity - 7:
                    state = "Weakening anomaly"
                else:
                    state = "Persistent anomaly"
            elif not current_flagged and prior_flagged:
                state = "Resolved anomaly"
            else:
                state = "Normal"

            states.append((index, state))
            prior_flagged = current_flagged
            prior_severity = float(row["Severity"])
            prior_direction = row["Direction"]

    state_frame = pd.DataFrame(
        states, columns=["index", "Anomaly State"]
    ).set_index("index")
    panel = panel.join(state_frame)

    panel["Trigger Explanation"] = panel.apply(
        lambda row: (
            f"{row['Growth 4W %']:+.1f}% over four weeks; "
            f"{row['Peer Divergence pp']:+.1f} pp versus peer median; "
            f"{row['Historical Percentile']:.0f}th historical percentile; "
            f"added {row['Added']:.0f}, removed {row['Removed']:.0f}."
        )
        if row["Anomaly State"] != "Normal"
        and pd.notna(row["Growth 4W %"])
        else "",
        axis=1,
    )
    return panel


def latest_metric_panel(metric_panel: pd.DataFrame) -> pd.DataFrame:
    if metric_panel.empty:
        return pd.DataFrame()
    latest_week = metric_panel["week_end"].max()
    return metric_panel[metric_panel["week_end"] == latest_week].copy()


def _peer_rank_percentile(series: pd.Series) -> pd.Series:
    if series.notna().sum() <= 1:
        return pd.Series(50.0, index=series.index)
    return series.rank(pct=True, method="average") * 100


def build_company_ranking(metric_panel: pd.DataFrame) -> pd.DataFrame:
    latest = latest_metric_panel(metric_panel)
    if latest.empty:
        return pd.DataFrame()

    operating = latest[
        latest["metric"].isin(config.OPERATING_METRIC_WEIGHTS)
    ].copy()
    if operating.empty:
        return pd.DataFrame()

    # Do not publish a ranking before the four-week comparison exists.
    # At least two companies must have all three operating-layer growth rates.
    valid_counts = (
        operating.dropna(subset=["Growth 4W %", "Peer Divergence pp"])
        .groupby("company")["metric"]
        .nunique()
    )
    eligible = valid_counts[
        valid_counts >= len(config.OPERATING_METRIC_WEIGHTS)
    ].index
    operating = operating[operating["company"].isin(eligible)].copy()
    if operating["company"].nunique() < 2:
        return pd.DataFrame()

    operating["Peer Relative Score"] = (
        operating.groupby("metric")["Peer Divergence pp"]
        .transform(_peer_rank_percentile)
    )
    operating["Historical Score"] = operating[
        "Historical Percentile"
    ].fillna(50)
    operating["Acceleration Score"] = operating[
        "Acceleration Percentile"
    ].fillna(50)
    operating["Persistence Score"] = (
        operating["Positive Persistence"].clip(0, 4) / 4 * 100
    )

    weights = config.RELATIVE_MOMENTUM_WEIGHTS
    operating["Metric Momentum Score"] = (
        weights["peer_relative_growth"]
        * operating["Peer Relative Score"]
        + weights["historical_percentile"]
        * operating["Historical Score"]
        + weights["acceleration"]
        * operating["Acceleration Score"]
        + weights["persistence"]
        * operating["Persistence Score"]
        + weights["data_quality"]
        * operating["Data Quality Score"]
    )

    operating["Operating Weight"] = operating["metric"].map(
        config.OPERATING_METRIC_WEIGHTS
    )
    operating["Weighted Score"] = (
        operating["Metric Momentum Score"]
        * operating["Operating Weight"]
    )

    ranking = (
        operating.groupby("company", as_index=False)
        .agg(
            **{
                "Relative Operating Momentum": (
                    "Weighted Score", "sum"
                ),
                "Data Confidence": ("Data Quality Score", "mean"),
            }
        )
    )

    for metric in config.OPERATING_METRIC_WEIGHTS:
        metric_rows = operating[operating["metric"] == metric][
            [
                "company",
                "Growth 4W %",
                "Peer Divergence pp",
                "Historical Percentile",
                "Metric Momentum Score",
            ]
        ].rename(
            columns={
                "Growth 4W %": f"{metric} 4W Growth %",
                "Peer Divergence pp": f"{metric} vs Peers pp",
                "Historical Percentile": f"{metric} Historical Percentile",
                "Metric Momentum Score": f"{metric} Score",
            }
        )
        ranking = ranking.merge(metric_rows, on="company", how="left")

    ranking = ranking.sort_values(
        "Relative Operating Momentum", ascending=False
    ).reset_index(drop=True)
    ranking.insert(0, "Rank", np.arange(1, len(ranking) + 1))
    return ranking


def sector_regime(metric_panel: pd.DataFrame) -> tuple[str, str]:
    if metric_panel.empty or "metric" not in metric_panel.columns:
        return (
            "History building",
            "Four weeks of comparable peer observations are required.",
        )
    latest = latest_metric_panel(metric_panel)
    if latest.empty or "metric" not in latest.columns:
        return (
            "History building",
            "Four weeks of comparable peer observations are required.",
        )
    total = latest[latest["metric"] == "Total"]
    if total.empty or total["Growth 4W %"].notna().sum() < 2:
        return (
            "History building",
            "Four weeks of comparable peer observations are required.",
        )

    median_growth = total["Growth 4W %"].median()
    positive_share = (total["Growth 4W %"] > 0).mean()

    if median_growth >= 5 and positive_share >= 0.60:
        return (
            "Broad sector expansion",
            f"Peer median four-week hiring growth is {median_growth:+.1f}%.",
        )
    if median_growth <= -5 and positive_share <= 0.40:
        return (
            "Broad sector contraction",
            f"Peer median four-week hiring growth is {median_growth:+.1f}%.",
        )
    return (
        "Mixed sector regime",
        f"Peer median four-week hiring growth is {median_growth:+.1f}%.",
    )


def company_takeaways(metric_panel: pd.DataFrame) -> pd.DataFrame:
    latest = latest_metric_panel(metric_panel)
    if latest.empty:
        return pd.DataFrame()

    rows = []
    for company, group in latest.groupby("company"):
        usable = group.dropna(subset=["Peer Divergence pp", "Growth 4W %"])
        if usable.empty:
            takeaway = (
                "History is still being collected; no four-week "
                "relative-momentum conclusion is available."
            )
            driver = "Insufficient history"
        else:
            strongest = usable.loc[
                usable["Peer Divergence pp"].abs().idxmax()
            ]
            direction = (
                "accelerated faster than peers"
                if strongest["Peer Divergence pp"] > 0
                else "weakened relative to peers"
            )
            takeaway = (
                f"{strongest['metric']} hiring {direction}: "
                f"{strongest['Growth 4W %']:+.1f}% over four weeks, "
                f"{strongest['Peer Divergence pp']:+.1f} pp versus "
                "the peer median."
            )
            driver = strongest["metric"]
        rows.append({
            "Company": company,
            "Primary Driver": driver,
            "Trader Takeaway": takeaway,
        })
    return pd.DataFrame(rows)


def latest_anomalies(anomaly_history: pd.DataFrame) -> pd.DataFrame:
    if anomaly_history.empty:
        return pd.DataFrame()
    latest_week = anomaly_history["week_end"].max()
    return anomaly_history[
        (anomaly_history["week_end"] == latest_week)
        & (anomaly_history["Anomaly State"] != "Normal")
    ].sort_values("Severity", ascending=False)


def weekly_change_evidence(
    peer_snapshots: pd.DataFrame,
    company: str,
) -> pd.DataFrame:
    jobs = weekly_job_snapshots(peer_snapshots)
    company_jobs = jobs[jobs["company"] == company]
    if company_jobs.empty:
        return pd.DataFrame()
    weeks = sorted(company_jobs["week_end"].unique())
    if len(weeks) < 2:
        return pd.DataFrame()

    current = company_jobs[company_jobs["week_end"] == weeks[-1]]
    prior = company_jobs[company_jobs["week_end"] == weeks[-2]]
    current_ids = set(current["job_id"].astype(str))
    prior_ids = set(prior["job_id"].astype(str))

    added = current[current["job_id"].astype(str).isin(current_ids - prior_ids)]
    removed = prior[prior["job_id"].astype(str).isin(prior_ids - current_ids)]

    added = added.assign(Change="Added")
    removed = removed.assign(Change="Removed")
    columns = [
        "Change", "title", "category", "location",
        "departments", "absolute_url"
    ]
    return pd.concat(
        [added[columns], removed[columns]],
        ignore_index=True,
    )


def location_changes(
    peer_snapshots: pd.DataFrame,
    company: str,
) -> pd.DataFrame:
    jobs = weekly_job_snapshots(peer_snapshots)
    company_jobs = jobs[jobs["company"] == company]
    if company_jobs.empty:
        return pd.DataFrame()
    weeks = sorted(company_jobs["week_end"].unique())
    if len(weeks) < 2:
        return pd.DataFrame()

    current = company_jobs[company_jobs["week_end"] == weeks[-1]]
    comparison_week = weeks[-5] if len(weeks) >= 5 else weeks[0]
    prior = company_jobs[company_jobs["week_end"] == comparison_week]

    current_counts = current.groupby("location")["job_id"].nunique()
    prior_counts = prior.groupby("location")["job_id"].nunique()
    locations = sorted(set(current_counts.index) | set(prior_counts.index))
    rows = []
    for location in locations:
        current_value = int(current_counts.get(location, 0))
        prior_value = int(prior_counts.get(location, 0))
        rows.append({
            "Location": location or "Unspecified",
            "Current Jobs": current_value,
            "Comparison Jobs": prior_value,
            "Change": current_value - prior_value,
            "Status": (
                "New location"
                if current_value > 0 and prior_value == 0
                else "Exited"
                if current_value == 0 and prior_value > 0
                else "Expanded"
                if current_value > prior_value
                else "Contracted"
                if current_value < prior_value
                else "Unchanged"
            ),
        })
    return pd.DataFrame(rows).sort_values("Change", ascending=False)


def operating_thesis(
    company: str,
    metric_panel: pd.DataFrame,
) -> dict:
    latest = latest_metric_panel(metric_panel)
    company_rows = latest[latest["company"] == company]
    if company_rows.empty:
        return {
            "Regime": "Insufficient history",
            "Supporting Evidence": [],
            "Contradicting Evidence": [],
            "Invalidation": [
                "Collect at least four weekly peer-comparable observations."
            ],
        }

    rows = company_rows.set_index("metric")
    evidence = []
    contradicting = []

    for metric in ["Capacity", "Utilization", "Commercial"]:
        if metric not in rows.index:
            continue
        row = rows.loc[metric]
        divergence = row["Peer Divergence pp"]
        growth = row["Growth 4W %"]
        if pd.notna(divergence) and divergence >= 5:
            evidence.append(
                f"{metric} growth is {growth:+.1f}% over four weeks and "
                f"{divergence:+.1f} pp above the peer median."
            )
        elif pd.notna(divergence) and divergence <= -5:
            contradicting.append(
                f"{metric} growth is {growth:+.1f}% over four weeks and "
                f"{divergence:+.1f} pp below the peer median."
            )

    capacity = rows.loc["Capacity"]["Peer Divergence pp"] if "Capacity" in rows.index else np.nan
    commercial = rows.loc["Commercial"]["Peer Divergence pp"] if "Commercial" in rows.index else np.nan

    if pd.notna(capacity) and pd.notna(commercial) and capacity - commercial >= 10:
        regime = "Buildout ahead of commercialization"
        invalidation = [
            "Capacity four-week growth falls below the peer median for two consecutive weeks.",
            "Commercial hiring accelerates enough to eliminate the capacity-commercial divergence.",
        ]
    elif pd.notna(commercial) and commercial >= 8:
        regime = "Commercial scaling"
        invalidation = [
            "Commercial four-week growth falls below the peer median for two consecutive weeks.",
            "Sales and customer-success removals exceed additions.",
        ]
    else:
        regime = "Mixed / no dominant divergence"
        invalidation = [
            "A persistent two-week anomaly emerges in Capacity, Utilization, or Commercial hiring."
        ]

    return {
        "Regime": regime,
        "Supporting Evidence": evidence or [
            "No operating layer currently exceeds the peer median by at least five percentage points."
        ],
        "Contradicting Evidence": contradicting or [
            "No major contradictory peer-relative signal is currently present."
        ],
        "Invalidation": invalidation,
    }


def dataset_coverage(peer_snapshots: pd.DataFrame) -> pd.DataFrame:
    if peer_snapshots.empty:
        return pd.DataFrame()
    data = peer_snapshots.copy()
    data["snapshot_date"] = pd.to_datetime(data["snapshot_date"])
    rows = []
    for company, group in data.groupby("company"):
        first = group["snapshot_date"].min()
        latest = group["snapshot_date"].max()
        observed = group["snapshot_date"].dt.date.nunique()
        span = max((latest - first).days + 1, 1)
        rows.append({
            "Company": company,
            "First Observation": first.date().isoformat(),
            "Latest Observation": latest.date().isoformat(),
            "Observed Days": observed,
            "Calendar Span Days": span,
            "Coverage %": observed / span * 100,
            "Distinct Jobs": group["job_id"].nunique(),
        })
    return pd.DataFrame(rows).sort_values("Company")
