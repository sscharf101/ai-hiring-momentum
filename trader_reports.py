from __future__ import annotations

from datetime import datetime, timezone
from html import escape
from pathlib import Path
import numpy as np
import pandas as pd

import config
from db import load_peer_snapshots
from reliability import system_health_report
from relative_monitor import (
    build_metric_panel,
    build_anomaly_history,
    build_company_ranking,
    company_takeaways,
    dataset_coverage,
    latest_anomalies,
    sector_regime,
)


def _fmt(value, decimals=1, suffix=""):
    if value is None or pd.isna(value):
        return "—"
    return f"{value:,.{decimals}f}{suffix}"


def _context() -> dict:
    peers = load_peer_snapshots()
    panel = build_metric_panel(peers)
    anomalies = build_anomaly_history(panel)
    ranking = build_company_ranking(panel)
    takeaways = company_takeaways(panel)
    current_anomalies = latest_anomalies(anomalies)
    regime, regime_note = sector_regime(panel)
    health = system_health_report()
    coverage = dataset_coverage(peers)
    latest_week = (
        pd.to_datetime(panel["week_end"].max()).date()
        if not panel.empty else None
    )
    return locals()


def _ranking_text(ranking: pd.DataFrame) -> list[str]:
    if ranking.empty:
        return ["Peer momentum is not available yet; four weekly observations are required."]
    lines = []
    for _, row in ranking.iterrows():
        lines.append(
            f"{int(row['Rank'])}. {row['company']} — "
            f"Relative Operating Momentum {_fmt(row['Relative Operating Momentum'])}; "
            f"Capacity {_fmt(row.get('Capacity 4W Growth %'), suffix='%')} "
            f"({_fmt(row.get('Capacity vs Peers pp'), suffix=' pp')} vs peers); "
            f"Utilization {_fmt(row.get('Utilization 4W Growth %'), suffix='%')}; "
            f"Commercial {_fmt(row.get('Commercial 4W Growth %'), suffix='%')}."
        )
    return lines


def _anomaly_text(anomalies: pd.DataFrame, direction: str) -> list[str]:
    if anomalies.empty or "Direction" not in anomalies.columns:
        return ["None meeting the multi-factor anomaly threshold."]
    subset = anomalies[anomalies["Direction"] == direction].head(5)
    if subset.empty:
        return ["None meeting the multi-factor anomaly threshold."]
    return [
        (
            f"{row['company']} — {row['metric']}: "
            f"{row['Anomaly State']}; {row['Trigger Explanation']}"
        )
        for _, row in subset.iterrows()
    ]


def weekly_report() -> tuple[str, str, str]:
    c = _context()
    report_date = c["latest_week"] or datetime.now(timezone.utc).date()
    ranking = c["ranking"]
    anomalies = c["current_anomalies"]

    leader = ranking.iloc[0]["company"] if not ranking.empty else "history building"
    if anomalies.empty or "Direction" not in anomalies.columns:
        positive = pd.DataFrame()
        negative = pd.DataFrame()
    else:
        positive = anomalies[anomalies["Direction"] == "Positive"]
        negative = anomalies[anomalies["Direction"] == "Negative"]
    positive_headline = (
        f"{positive.iloc[0]['company']} {positive.iloc[0]['metric']} spike"
        if not positive.empty else "no confirmed positive anomaly"
    )
    negative_headline = (
        f"{negative.iloc[0]['company']} {negative.iloc[0]['metric']} weakness"
        if not negative.empty else "no confirmed negative anomaly"
    )

    subject = (
        f"AI Infra Weekly: {leader} leads relative momentum; "
        f"{positive_headline}"
    )

    lines = [
        f"AI INFRASTRUCTURE WEEKLY MONITOR — {report_date}",
        "",
        "MARKET-WIDE VIEW",
        f"{c['regime']}: {c['regime_note']}",
        "",
        "COMPANY RANKING",
        *_ranking_text(ranking),
        "",
        "LARGEST POSITIVE DIVERGENCES",
        *_anomaly_text(anomalies, "Positive"),
        "",
        "LARGEST NEGATIVE DIVERGENCES",
        *_anomaly_text(anomalies, "Negative"),
        "",
        "COMPANY TAKEAWAYS",
    ]
    if c["takeaways"].empty:
        lines.append("No peer-relative takeaways are available yet.")
    else:
        for _, row in c["takeaways"].iterrows():
            lines.append(
                f"{row['Company']}: {row['Trader Takeaway']}"
            )

    lines.extend([
        "",
        "DATA CONFIDENCE",
        f"System status: {c['health']['status']}",
        f"Active collection alerts: {len(c['health']['alerts'])}",
        f"Companies tracked: {len(c['coverage'])}",
        "",
        "INTERPRETATION DISCIPLINE",
        "The monitor identifies unusual public hiring behavior relative to peers. "
        "It does not treat a posting as a completed hire, installed capacity, "
        "revenue, or a direct trading recommendation.",
    ])
    text = "\n".join(lines)

    ranking_rows = ""
    for _, row in ranking.iterrows():
        ranking_rows += (
            "<tr>"
            f"<td>{int(row['Rank'])}</td>"
            f"<td><strong>{escape(str(row['company']))}</strong></td>"
            f"<td>{_fmt(row['Relative Operating Momentum'])}</td>"
            f"<td>{_fmt(row.get('Capacity 4W Growth %'), suffix='%')}</td>"
            f"<td>{_fmt(row.get('Capacity vs Peers pp'), suffix=' pp')}</td>"
            f"<td>{_fmt(row.get('Utilization 4W Growth %'), suffix='%')}</td>"
            f"<td>{_fmt(row.get('Commercial 4W Growth %'), suffix='%')}</td>"
            "</tr>"
        )

    def anomaly_cards(direction):
        if anomalies.empty or "Direction" not in anomalies.columns:
            return "<p>None meeting the multi-factor threshold.</p>"
        subset = anomalies[anomalies["Direction"] == direction].head(5)
        if subset.empty:
            return "<p>None meeting the multi-factor threshold.</p>"
        return "".join(
            (
                "<div class='card'>"
                f"<strong>{escape(str(row['company']))} — "
                f"{escape(str(row['metric']))}</strong><br>"
                f"{escape(str(row['Anomaly State']))}<br>"
                f"{escape(str(row['Trigger Explanation']))}"
                "</div>"
            )
            for _, row in subset.iterrows()
        )

    takeaway_html = "".join(
        f"<li><strong>{escape(str(row['Company']))}:</strong> "
        f"{escape(str(row['Trader Takeaway']))}</li>"
        for _, row in c["takeaways"].iterrows()
    ) or "<li>History is still building.</li>"

    html = f"""
    <html><head><style>
    body{{font-family:Arial,sans-serif;background:#0b1016;color:#e7edf4;padding:24px}}
    h1,h2{{color:#ff9f1c}}
    .sub{{color:#9eabba}}
    .card{{background:#121a23;border-left:4px solid #ff9f1c;padding:12px;margin:8px 0}}
    table{{border-collapse:collapse;width:100%;background:#10161d}}
    th,td{{padding:9px;border:1px solid #2a3745;text-align:left}}
    th{{color:#ffbf69}}
    .footer{{margin-top:24px;color:#9eabba;font-size:12px}}
    </style></head><body>
    <h1>AI Infrastructure Weekly Monitor</h1>
    <p class="sub">{report_date}</p>
    <div class="card"><strong>Sector regime:</strong> {escape(c['regime'])}<br>
    {escape(c['regime_note'])}</div>
    <h2>Relative Operating Momentum</h2>
    <table><tr><th>Rank</th><th>Company</th><th>Momentum</th>
    <th>Capacity 4W</th><th>vs Peers</th><th>Utilization 4W</th>
    <th>Commercial 4W</th></tr>{ranking_rows}</table>
    <h2>Positive Divergences</h2>{anomaly_cards("Positive")}
    <h2>Negative Divergences</h2>{anomaly_cards("Negative")}
    <h2>Trader Takeaways</h2><ul>{takeaway_html}</ul>
    <h2>Data Confidence</h2>
    <p>System status: {escape(c['health']['status'])}<br>
    Active alerts: {len(c['health']['alerts'])}<br>
    Tracked companies: {len(c['coverage'])}</p>
    <p class="footer">Hiring data indicates public hiring intent. It is not a
    completed hire, capacity installation, revenue observation, or trading advice.</p>
    </body></html>
    """
    return subject, text, html


def monthly_report() -> tuple[str, str, str]:
    c = _context()
    today = datetime.now(timezone.utc).date()
    subject = f"AI Infra Monthly Research Review — {today:%B %Y}"
    weekly_subject, weekly_text, weekly_html = weekly_report()

    coverage_lines = [
        (
            f"{row['Company']}: {row['Observed Days']} observed days across "
            f"{row['Calendar Span Days']} calendar days "
            f"({_fmt(row['Coverage %'], suffix='%')} coverage)."
        )
        for _, row in c["coverage"].iterrows()
    ] or ["No peer coverage is available."]

    panel = c["panel"]
    trend_lines = []
    if not panel.empty:
        latest = panel[panel["week_end"] == panel["week_end"].max()]
        for company, group in latest.groupby("company"):
            for metric in ["Capacity", "Utilization", "Commercial"]:
                row = group[group["metric"] == metric]
                if len(row):
                    value = row.iloc[0]
                    trend_lines.append(
                        f"{company} {metric}: "
                        f"1W {_fmt(value['Growth 1W %'], suffix='%')}; "
                        f"4W {_fmt(value['Growth 4W %'], suffix='%')}; "
                        f"12W {_fmt(value['Growth 12W %'], suffix='%')}; "
                        f"peer divergence {_fmt(value['Peer Divergence pp'], suffix=' pp')}."
                    )

    text = "\n".join([
        f"AI INFRASTRUCTURE MONTHLY RESEARCH REVIEW — {today:%B %Y}",
        "",
        weekly_text,
        "",
        "MULTI-HORIZON OPERATING TRENDS",
        *(trend_lines or ["Not enough multi-horizon history yet."]),
        "",
        "DATASET COVERAGE",
        *coverage_lines,
        "",
        "MONTH-END RESEARCH QUESTIONS",
        "- Did any anomaly persist for multiple weekly observations?",
        "- Was the divergence sector-wide or company-specific?",
        "- Which underlying jobs and locations explain the move?",
        "- Did any operating announcement validate or contradict the prior thesis?",
        "- What evidence would invalidate the current operating interpretation?",
    ])

    coverage_html = "".join(
        f"<li>{escape(line)}</li>" for line in coverage_lines
    )
    trends_html = "".join(
        f"<li>{escape(line)}</li>" for line in trend_lines
    ) or "<li>Not enough multi-horizon history yet.</li>"

    html = weekly_html.replace(
        "</body>",
        f"""
        <h2>Monthly Multi-Horizon Review</h2><ul>{trends_html}</ul>
        <h2>Dataset Coverage</h2><ul>{coverage_html}</ul>
        <h2>Research Questions</h2>
        <ul>
        <li>Did any anomaly persist for multiple weekly observations?</li>
        <li>Was the divergence sector-wide or company-specific?</li>
        <li>Which underlying jobs and locations explain the move?</li>
        <li>Did public operating events validate the prior thesis?</li>
        <li>What would invalidate the current interpretation?</li>
        </ul></body>
        """,
    )
    return subject, text, html


def save_report(report_type: str) -> Path:
    if report_type == "weekly":
        subject, text, _ = weekly_report()
        directory = config.WEEKLY_REPORT_DIR
    elif report_type == "monthly":
        subject, text, _ = monthly_report()
        directory = config.MONTHLY_REPORT_DIR
    else:
        raise ValueError("report_type must be weekly or monthly")

    directory.mkdir(parents=True, exist_ok=True)
    path = directory / (
        f"{report_type}_{datetime.now(timezone.utc):%Y%m%d_%H%M%S}.txt"
    )
    path.write_text(text, encoding="utf-8")
    return path
