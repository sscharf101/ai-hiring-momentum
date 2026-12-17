from __future__ import annotations
from datetime import datetime
from pathlib import Path
import pandas as pd
import config
from analytics import build_summary
from db import load_snapshots, load_peer_snapshots
from intelligence import infer_initiatives, initiative_snapshot_table
from operating_engine import build_operating_indices, operating_regime, relative_peer_momentum
from research_model import peer_daily_summary


def generate_daily_report() -> tuple[str, str]:
    snapshots = load_snapshots()
    if snapshots.empty:
        return "No data", "No NBIS snapshot exists. Run the pipeline first."

    summary = build_summary(snapshots).sort_values("snapshot_date")
    latest = summary.iloc[-1]
    prior = summary.iloc[-2] if len(summary) > 1 else None
    inferred = infer_initiatives(snapshots)
    initiatives = initiative_snapshot_table(inferred)
    index_history, _ = build_operating_indices(snapshots)
    latest_indices = (
        index_history[index_history["snapshot_date"] == index_history["snapshot_date"].max()]
        if not index_history.empty else pd.DataFrame()
    )
    regime, regime_note = operating_regime(latest_indices)
    peer_momentum = relative_peer_momentum(peer_daily_summary(load_peer_snapshots()))
    nbis_peer = (
        peer_momentum[peer_momentum["company"] == "Nebius"]
        if not peer_momentum.empty else pd.DataFrame()
    )

    report_date = pd.to_datetime(latest["snapshot_date"]).date()
    lines = [
        f"AI INFRASTRUCTURE OPERATING INTELLIGENCE — {report_date}",
        "", "NBIS OPERATING REGIME", regime, regime_note, "",
        "OPERATING INDICES",
    ]
    if latest_indices.empty:
        lines.append("- Unavailable")
    else:
        for _, row in latest_indices.sort_values("index").iterrows():
            lines.append(f"- {row['index']}: {row['score']:.1f}/100")

    lines.extend(["", "HIRING FLOW", f"- Active jobs: {int(latest['Total Jobs'])}"])
    if prior is not None:
        lines.append(
            f"- Change vs prior observed snapshot: "
            f"{int(latest['Total Jobs'] - prior['Total Jobs']):+d}"
        )
        lines.append(f"- Added: {latest.get('Added Since Prior Snapshot', '—')}")
        lines.append(f"- Removed: {latest.get('Removed Since Prior Snapshot', '—')}")

    lines.extend(["", "TOP INFERRED INITIATIVES"])
    if initiatives.empty:
        lines.append("- None inferred")
    else:
        for _, row in initiatives.head(5).iterrows():
            lines.append(
                f"- {row['initiative']}: {int(row['active_jobs'])} jobs; "
                f"{row['historical_percentile']:.0f}th percentile"
            )

    lines.extend(["", "PEER DIVERGENCE"])
    if nbis_peer.empty or nbis_peer.iloc[0].get("Status") != "Observed":
        lines.append("- Need repeated peer snapshots")
    else:
        row = nbis_peer.iloc[0]
        lines.append(
            f"- Infrastructure momentum vs peer median: "
            f"{row['Infrastructure Momentum vs Peer Median']:+.1f} roles / 30 days"
        )
        lines.append(
            f"- Commercial momentum vs peer median: "
            f"{row['Commercial Momentum vs Peer Median']:+.1f} roles / 30 days"
        )

    lines.extend([
        "", "INTERPRETATION", regime_note, "", "DATA DISCIPLINE",
        "Job postings indicate hiring intent, not completed hires, installed capacity, "
        "customer wins, revenue, or a trading recommendation.",
    ])
    return f"{config.EMAIL_SUBJECT_PREFIX} {report_date}", "\n".join(lines)


def save_daily_report() -> Path:
    _, body = generate_daily_report()
    config.REPORT_DIR.mkdir(parents=True, exist_ok=True)
    path = config.REPORT_DIR / f"daily_report_{datetime.now():%Y%m%d_%H%M%S}.txt"
    path.write_text(body, encoding="utf-8")
    return path
