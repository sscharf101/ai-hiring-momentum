from __future__ import annotations

from datetime import date, timedelta
import pandas as pd

import config
from classify import categorize, matches_any
from relative_monitor import (
    build_metric_panel,
    build_company_ranking,
    build_anomaly_history,
)


def synthetic_peer_data():
    rows = []
    start = date(2026, 1, 4)
    companies = ["Nebius", "Lambda", "Crusoe"]

    for week in range(16):
        day = start + timedelta(days=7 * week)
        for company in companies:
            base = {"Nebius": 80, "Lambda": 60, "Crusoe": 50}[company]
            extra = (
                week * 4
                if company == "Nebius" and week >= 8
                else week
                if company == "Lambda"
                else 0
            )
            count = base + extra
            for job in range(count):
                if job < int(count * 0.45):
                    category = "Cloud Infrastructure & SRE"
                    title = "Infrastructure Engineer"
                elif job < int(count * 0.70):
                    category = "AI & Machine Learning"
                    title = "Machine Learning Engineer"
                elif job < int(count * 0.86):
                    category = "Sales & Business Development"
                    title = "Account Executive"
                else:
                    category = "Corporate"
                    title = "Operations Analyst"
                rows.append({
                    "snapshot_date": day.isoformat(),
                    "company": company,
                    "ats": "synthetic",
                    "job_id": f"{company}-{week}-{job}",
                    "title": title,
                    "category": category,
                    "location": "Test City",
                    "departments": category,
                    "absolute_url": "",
                    "description": title,
                    "normalized_fingerprint": f"{company}-{week}-{job}",
                })
    return pd.DataFrame(rows)


def check_classifier():
    # Boilerplate in a description must not decide the category.
    assert categorize("Legal Intern", "Legal") == "Corporate"
    assert categorize("Data Center Technician", "") == "Data Center & Hardware"
    assert categorize("Enterprise Account Executive", "") == (
        "Sales & Business Development"
    )
    assert categorize("Painter", "") == "Other"
    assert matches_any("recruiter", ("recruit",))
    assert not matches_any("array processing", ("ray",))


def check_minimum_history(anomalies):
    flagged = anomalies[anomalies["Flagged"]]
    assert not flagged.empty
    assert (
        flagged["Growth Readings"] >= config.ANOMALY_MIN_GROWTH_READINGS
    ).all()


if __name__ == "__main__":
    check_classifier()
    data = synthetic_peer_data()
    panel = build_metric_panel(data)
    assert not panel.empty
    assert {"Growth 4W %", "Peer Divergence pp"}.issubset(panel.columns)

    ranking = build_company_ranking(panel)
    assert not ranking.empty
    assert ranking.iloc[0]["company"] == "Nebius"

    anomalies = build_anomaly_history(panel)
    assert "Anomaly State" in anomalies.columns
    check_minimum_history(anomalies)

    print("Synthetic self-test passed.")
    print(ranking[["Rank", "company", "Relative Operating Momentum"]])
