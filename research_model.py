from __future__ import annotations
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, r2_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
import config
from quality import clean_counts

def peer_daily_summary(peer_snapshots):
    if peer_snapshots.empty:
        return pd.DataFrame()
    p = peer_snapshots.copy()
    p["snapshot_date"] = pd.to_datetime(p["snapshot_date"])
    rows = []
    for (day, company), group in p.groupby(["snapshot_date", "company"]):
        cleaned = clean_counts(group)
        counts = cleaned.groupby("category")["job_id"].nunique()
        rows.append({
            "snapshot_date": day, "company": company,
            "Total Jobs": int(cleaned["job_id"].nunique()),
            "Infrastructure Jobs": int(
                counts.get("Data Center & Hardware", 0) +
                counts.get("Cloud Infrastructure & SRE", 0)
            ),
            "AI Jobs": int(counts.get("AI & Machine Learning", 0)),
            "Commercial Jobs": int(
                counts.get("Sales & Business Development", 0) +
                counts.get("Customer Success & Solutions", 0)
            ),
        })
    out = pd.DataFrame(rows).sort_values(["company", "snapshot_date"])
    for col in ["Total Jobs", "Infrastructure Jobs", "AI Jobs", "Commercial Jobs"]:
        out[f"{col} Change"] = out.groupby("company")[col].diff()
    return out

def relative_peer_table(peer_summary):
    if peer_summary.empty:
        return pd.DataFrame()
    latest = peer_summary.groupby("company", as_index=False).tail(1).copy()
    for col in ["Total Jobs", "Infrastructure Jobs", "AI Jobs", "Commercial Jobs"]:
        std = float(latest[col].std(ddof=0))
        latest[f"{col} Sector Z"] = (
            (latest[col] - latest[col].mean()) / std if std > 0 else np.nan
        )
    return latest.sort_values("Infrastructure Jobs", ascending=False)

def align_hiring_to_fundamentals(summary, fundamentals, metric="Revenue", lookback_days=90):
    if summary.empty or fundamentals.empty:
        return pd.DataFrame()
    s = summary.copy()
    s["snapshot_date"] = pd.to_datetime(s["snapshot_date"])
    f = fundamentals[fundamentals["metric"] == metric].copy()
    if f.empty:
        return pd.DataFrame()
    f["period_end"] = pd.to_datetime(f["period_end"])
    f = f.sort_values("period_end").drop_duplicates("period_end", keep="last")
    f[f"{metric} Growth %"] = f["value"].pct_change() * 100
    features = [
        "Total Jobs", "Infrastructure Jobs", "AI & Machine Learning",
        "Commercial Jobs", "Technical Intensity %", "Net Change Per 30 Days",
    ]
    rows = []
    for _, period in f.iterrows():
        window = s[
            (s["snapshot_date"] <= period["period_end"]) &
            (s["snapshot_date"] >= period["period_end"] - pd.Timedelta(days=lookback_days))
        ]
        if window.empty:
            continue
        first, last = window.iloc[0], window.iloc[-1]
        row = {
            "period_end": period["period_end"], metric: period["value"],
            f"{metric} Growth %": period[f"{metric} Growth %"],
            "observed_hiring_snapshots": len(window),
        }
        for feature in features:
            row[f"{feature} Change"] = last.get(feature, np.nan) - first.get(feature, np.nan)
        rows.append(row)
    return pd.DataFrame(rows)

def fundamental_forecast_table(aligned, metric="Revenue"):
    target = f"{metric} Growth %"
    if aligned.empty or target not in aligned:
        return pd.DataFrame(), pd.DataFrame([{
            "Status": "Insufficient", "Observations": 0,
            "Comment": "No aligned hiring/fundamental periods."
        }])
    features = [c for c in aligned if c.endswith(" Change") and c != target]
    model_df = aligned[["period_end", target] + features].replace(
        [np.inf, -np.inf], np.nan
    ).dropna()
    if len(model_df) < 6:
        return pd.DataFrame(), pd.DataFrame([{
            "Status": "Insufficient", "Observations": len(model_df),
            "Required minimum": 6,
            "Comment": "More quarterly periods are required."
        }])
    split = max(4, int(len(model_df) * config.TRAIN_FRACTION))
    split = min(split, len(model_df) - 2)
    train, test = model_df.iloc[:split], model_df.iloc[split:]
    model = Pipeline([("scale", StandardScaler()), ("ridge", Ridge(alpha=2.0))])
    model.fit(train[features], train[target])
    pred = model.predict(test[features])
    predictions = test[["period_end", target]].copy()
    predictions["Predicted Growth %"] = pred
    predictions["Error"] = pred - predictions[target]
    diagnostics = pd.DataFrame([{
        "Status": "Preliminary" if len(model_df) < 20 else "Research-ready",
        "Observations": len(model_df), "Train": len(train), "Test": len(test),
        "Out-of-sample MAE": mean_absolute_error(test[target], pred),
        "Out-of-sample R²": r2_score(test[target], pred) if len(test) >= 2 else np.nan,
        "Comment": "Chronological holdout; no shuffled leakage.",
    }])
    return predictions, diagnostics

def _performance(sample, signal, target, threshold, direction):
    events = sample[
        sample[signal] >= threshold
        if direction == "above" else sample[signal] <= threshold
    ]
    if events.empty:
        return 0, np.nan, np.nan
    return len(events), events[target].mean(), (events[target] > 0).mean() * 100

def out_of_sample_rule_lab(dataset):
    if dataset.empty:
        return pd.DataFrame()
    rows = []
    ordered = dataset.sort_values("snapshot_date")
    for name, rule in config.RULE_HYPOTHESES.items():
        signal = rule["signal"]
        target = f"Forward {rule['horizon']}D Return %"
        if signal not in ordered or target not in ordered:
            continue
        sample = ordered[["snapshot_date", signal, target]].replace(
            [np.inf, -np.inf], np.nan
        ).dropna()
        if len(sample) < config.MIN_TRAIN_EVENTS + config.MIN_TEST_EVENTS:
            rows.append({
                "Rule": name, "Signal": signal, "Horizon": rule["horizon"],
                "Selected Threshold": np.nan, "Train Events": 0, "Test Events": 0,
                "Train Avg Return %": np.nan, "Test Avg Return %": np.nan,
                "Test Hit Rate %": np.nan, "Status": "Insufficient",
            })
            continue
        split = max(config.MIN_TRAIN_EVENTS, int(len(sample) * config.TRAIN_FRACTION))
        split = min(split, len(sample) - config.MIN_TEST_EVENTS)
        train, test = sample.iloc[:split], sample.iloc[split:]
        candidates = []
        for threshold in rule["threshold_grid"]:
            events, avg, hit = _performance(
                train, signal, target, threshold, rule["direction"]
            )
            if events >= config.MIN_TRAIN_EVENTS:
                candidates.append((avg, threshold, events, hit))
        if not candidates:
            rows.append({
                "Rule": name, "Signal": signal, "Horizon": rule["horizon"],
                "Selected Threshold": np.nan, "Train Events": 0, "Test Events": 0,
                "Train Avg Return %": np.nan, "Test Avg Return %": np.nan,
                "Test Hit Rate %": np.nan, "Status": "No trainable threshold",
            })
            continue
        train_avg, threshold, train_events, _ = max(candidates, key=lambda x: x[0])
        test_events, test_avg, test_hit = _performance(
            test, signal, target, threshold, rule["direction"]
        )
        rows.append({
            "Rule": name, "Signal": signal, "Horizon": rule["horizon"],
            "Selected Threshold": threshold, "Train Events": train_events,
            "Test Events": test_events, "Train Avg Return %": train_avg,
            "Test Avg Return %": test_avg, "Test Hit Rate %": test_hit,
            "Status": (
                "Out-of-sample observed"
                if test_events >= config.MIN_TEST_EVENTS else "Too few test events"
            ),
        })
    return pd.DataFrame(rows)
