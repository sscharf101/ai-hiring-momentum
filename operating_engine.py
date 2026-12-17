from __future__ import annotations
import numpy as np
import pandas as pd
import config
from analytics import canonical_snapshots
from intelligence import infer_initiatives, initiative_history


def _percentile_series(series: pd.Series) -> pd.Series:
    def rank(values):
        latest = values.iloc[-1]
        return 100.0 * (values <= latest).mean()
    return series.expanding().apply(rank, raw=False)


def build_operating_indices(snapshots: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    if snapshots.empty:
        return pd.DataFrame(), pd.DataFrame()

    h = canonical_snapshots(snapshots).copy()
    h["snapshot_date"] = pd.to_datetime(h["snapshot_date"])
    categories = (
        h.groupby(["snapshot_date", "category"])["job_id"]
        .nunique().unstack(fill_value=0).sort_index()
    )
    total = h.groupby("snapshot_date")["job_id"].nunique().sort_index()

    inferred = infer_initiatives(snapshots)
    initiatives = initiative_history(inferred)
    if not initiatives.empty:
        initiatives = initiatives.set_index("snapshot_date")
        initiatives.index = pd.to_datetime(initiatives.index)

    history_rows, component_rows = [], []
    for index_name, spec in config.OPERATING_INDEX_RULES.items():
        score = pd.Series(0.0, index=total.index)
        weight_total = 0.0
        components = []

        for category, weight in spec.get("categories", {}).items():
            raw = categories[category] if category in categories else pd.Series(0, index=total.index)
            share = raw.reindex(total.index, fill_value=0) / total.replace(0, np.nan) * 100
            components.append((f"Category: {category}", share, weight))

        for initiative, weight in spec.get("initiatives", {}).items():
            raw = (
                initiatives[initiative]
                if not initiatives.empty and initiative in initiatives
                else pd.Series(0, index=total.index)
            )
            share = raw.reindex(total.index, fill_value=0) / total.replace(0, np.nan) * 100
            components.append((f"Initiative: {initiative}", share, weight))

        for name, share, weight in components:
            percentile = _percentile_series(share.fillna(0))
            score = score.add(percentile * weight, fill_value=0)
            weight_total += weight
            component_rows.append({
                "Index": index_name,
                "Component": name,
                "Current Share %": float(share.iloc[-1]) if len(share) else np.nan,
                "Historical Percentile": float(percentile.iloc[-1]) if len(percentile) else np.nan,
                "Weight": weight,
                "Weighted Contribution": float(percentile.iloc[-1] * weight) if len(percentile) else np.nan,
            })

        score = score / weight_total if weight_total else 50.0
        for day, value in score.items():
            history_rows.append({
                "snapshot_date": day,
                "index": index_name,
                "score": float(np.clip(value, 0, 100)),
            })

    return (
        pd.DataFrame(history_rows).sort_values(["snapshot_date", "index"]),
        pd.DataFrame(component_rows),
    )


def operating_regime(latest: pd.DataFrame) -> tuple[str, str]:
    if latest.empty:
        return "Insufficient data", "No operating indices are available."
    scores = latest.set_index("index")["score"]
    capacity = scores.get("Capacity Buildout", np.nan)
    utilization = scores.get("Utilization Enablement", np.nan)
    commercial = scores.get("Commercialization", np.nan)
    if any(pd.isna(v) for v in [capacity, utilization, commercial]):
        return "Incomplete", "At least one operating layer is unavailable."
    if capacity >= 70 and capacity - commercial >= 15:
        return "Buildout-led expansion", "Capacity signals are elevated relative to commercialization."
    if commercial >= 70 and utilization >= 60:
        return "Commercial scaling", "Monetization and customer-enablement signals are elevated."
    if capacity < 40 and commercial < 40:
        return "Low expansion intensity", "Capacity and commercialization signals are both subdued."
    return "Balanced / mixed", "No operating layer clearly dominates."


def relative_peer_momentum(peer_summary: pd.DataFrame) -> pd.DataFrame:
    if peer_summary.empty:
        return pd.DataFrame()
    rows = []
    for company, group in peer_summary.groupby("company"):
        group = group.sort_values("snapshot_date")
        if len(group) < 2:
            rows.append({"company": company, "Status": "Need 2+ snapshots"})
            continue
        current, prior = group.iloc[-1], group.iloc[-2]
        days = max(
            (pd.to_datetime(current["snapshot_date"]) -
             pd.to_datetime(prior["snapshot_date"])).days,
            1,
        )
        rows.append({
            "company": company,
            "Status": "Observed",
            "Total Momentum": (current["Total Jobs"] - prior["Total Jobs"]) / days * 30,
            "Infrastructure Momentum": (
                current["Infrastructure Jobs"] - prior["Infrastructure Jobs"]
            ) / days * 30,
            "AI Momentum": (current["AI Jobs"] - prior["AI Jobs"]) / days * 30,
            "Commercial Momentum": (
                current["Commercial Jobs"] - prior["Commercial Jobs"]
            ) / days * 30,
        })
    out = pd.DataFrame(rows)
    observed = out[out["Status"] == "Observed"]
    for col in ["Total Momentum", "Infrastructure Momentum", "AI Momentum", "Commercial Momentum"]:
        median = observed[col].median() if len(observed) and col in observed else np.nan
        out[f"{col} vs Peer Median"] = out.get(col, np.nan) - median
    return out


def load_expectations(path) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame(columns=[
            "as_of_date", "period_end", "company", "metric",
            "consensus_value", "source_note"
        ])
    df = pd.read_csv(path)
    for col in ["as_of_date", "period_end"]:
        df[col] = pd.to_datetime(df[col], errors="coerce")
    return df
