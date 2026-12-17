from __future__ import annotations

from datetime import date, timedelta
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

import config
from analytics import (
    build_summary,
    change_ledger,
    keyword_history,
    merge_prices,
    backtest_table,
)
from db import (
    add_event,
    init_db,
    load_events,
    load_fundamentals,
    load_peer_snapshots,
    load_pipeline_runs,
    load_prices,
    load_report_deliveries,
    load_snapshots,
    load_source_health,
)
from intelligence import (
    event_lead_analysis,
    infer_initiatives,
    initiative_snapshot_table,
    lead_lag_keyword_return_analysis,
)
from reliability import system_health_report
from relative_monitor import (
    build_anomaly_history,
    build_company_ranking,
    build_metric_panel,
    build_weekly_summary,
    company_takeaways,
    dataset_coverage,
    latest_anomalies,
    latest_metric_panel,
    location_changes,
    operating_thesis,
    sector_regime,
    weekly_change_evidence,
)
from research_model import (
    align_hiring_to_fundamentals,
    fundamental_forecast_table,
    out_of_sample_rule_lab,
)
from trader_reports import monthly_report, weekly_report


st.set_page_config(
    page_title=config.APP_NAME,
    page_icon="◼",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
<style>
.stApp{background:#070b0f;color:#edf2f7}
[data-testid="stHeader"]{background:#070b0f}
[data-testid="stSidebar"]{background:#0b1016;border-right:1px solid #24303d}
.block-container{padding-top:4.5rem;padding-bottom:3rem}
h1,h2,h3{letter-spacing:.025em}
.terminal-title{font-family:Consolas,monospace;font-size:1.62rem;font-weight:800;
color:#ff9f1c;border-bottom:1px solid #344151;padding-bottom:.55rem}
.terminal-subtitle{font-family:Consolas,monospace;color:#90a0b3;font-size:.83rem}
.metric-card{background:#10161d;border:1px solid #2a3745;border-left:3px solid #ff9f1c;
padding:14px 16px;min-height:108px}
.metric-label{color:#91a0b2;font:700 .72rem Consolas,monospace;text-transform:uppercase}
.metric-value{color:#f7fafc;font:800 1.45rem Consolas,monospace;margin-top:7px}
.metric-delta{color:#9fb0c1;font:.77rem Consolas,monospace;margin-top:5px;line-height:1.35}
.callout{background:#0d141b;border:1px solid #263442;padding:15px;
font-family:Consolas,monospace;line-height:1.5}
.positive{border-left:4px solid #3ddc97}
.negative{border-left:4px solid #ff5d73}
.neutral{border-left:4px solid #ffc857}
.small-muted{color:#8f9cab;font-size:.8rem}
</style>
""",
    unsafe_allow_html=True,
)


def metric_card(label, value, delta=""):
    st.markdown(
        f"""<div class="metric-card">
        <div class="metric-label">{label}</div>
        <div class="metric-value">{value}</div>
        <div class="metric-delta">{delta}</div>
        </div>""",
        unsafe_allow_html=True,
    )


def fmt(value, decimals=1, suffix=""):
    if value is None or pd.isna(value):
        return "—"
    return f"{value:,.{decimals}f}{suffix}"


def plot(fig, height=450):
    fig.update_layout(
        template="plotly_dark",
        height=height,
        paper_bgcolor="#070b0f",
        plot_bgcolor="#0d131a",
        font=dict(family="Consolas, monospace", color="#cdd6df"),
        margin=dict(l=25, r=25, t=55, b=30),
        hovermode="x unified",
        legend=dict(orientation="h", y=1.03, x=0),
    )
    fig.update_xaxes(gridcolor="#1d2833")
    fig.update_yaxes(gridcolor="#1d2833")
    st.plotly_chart(
        fig,
        width="stretch",
        config={"displaylogo": False},
    )


@st.cache_data(ttl=60)
def load_data():
    peers = load_peer_snapshots()
    nbis = load_snapshots()
    prices = load_prices()
    events = load_events()
    fundamentals = load_fundamentals()

    weekly = build_weekly_summary(peers)
    panel = build_metric_panel(peers)
    anomaly_history = build_anomaly_history(panel)
    anomalies = latest_anomalies(anomaly_history)
    ranking = build_company_ranking(panel)
    takeaways = company_takeaways(panel)
    regime, regime_note = sector_regime(panel)
    latest_panel = latest_metric_panel(panel)
    coverage = dataset_coverage(peers)

    health = system_health_report()
    pipeline_runs = load_pipeline_runs(100)
    source_health = load_source_health(500)
    deliveries = load_report_deliveries(100)

    nbis_summary = build_summary(nbis)
    nbis_changes = change_ledger(nbis)
    keywords = keyword_history(nbis)
    stock_dataset = merge_prices(nbis_summary, prices)
    correlations = backtest_table(stock_dataset)
    keyword_returns = lead_lag_keyword_return_analysis(
        keywords, stock_dataset
    )
    rules = out_of_sample_rule_lab(stock_dataset)
    initiatives = infer_initiatives(nbis)
    initiative_table = initiative_snapshot_table(initiatives)
    event_leads = event_lead_analysis(nbis_summary, events)

    revenue_aligned = align_hiring_to_fundamentals(
        nbis_summary, fundamentals, "Revenue"
    )
    revenue_predictions, revenue_diagnostics = (
        fundamental_forecast_table(revenue_aligned, "Revenue")
    )

    weekly_subject, weekly_text, _ = weekly_report()
    monthly_subject, monthly_text, _ = monthly_report()

    return locals()


init_db()
D = load_data()

st.markdown(
    f'<div class="terminal-title">{config.APP_NAME.upper()} // V{config.APP_VERSION}</div>',
    unsafe_allow_html=True,
)
st.markdown(
    '<div class="terminal-subtitle">'
    'DAILY COLLECTION • WEEKLY TRADER BRIEF • MONTHLY RESEARCH REVIEW'
    '</div>',
    unsafe_allow_html=True,
)

with st.sidebar:
    st.markdown("### MONITOR SETTINGS")
    companies = (
        sorted(D["peers"]["company"].dropna().unique())
        if not D["peers"].empty
        else []
    )
    selected_company = st.selectbox(
        "Company",
        companies,
        index=companies.index("Nebius")
        if "Nebius" in companies else 0,
    ) if companies else None
    st.caption(
        "Daily collection remains automatic. The dashboard presents "
        "weekly, peer-relative evidence."
    )
    st.markdown("### EMAIL CADENCE")
    st.write("**Weekly:** Monday morning")
    st.write("**Monthly:** First business day")
    st.write("**Immediate:** Collection failures only")

if D["peers"].empty:
    st.warning(
        "No peer snapshots are available. Run `python robust_pipeline.py` "
        "to begin daily collection."
    )

tabs = st.tabs([
    "WEEKLY BRIEF",
    "COMPANY DETAIL",
    "PEER COMPARISON",
    "ANOMALIES",
    "OPERATING THESIS",
    "EVENT STUDIES",
    "DATA HEALTH",
    "RESEARCH LAB",
])

with tabs[0]:
    st.markdown("### TRADER BRIEF")

    top_company = (
        D["ranking"].iloc[0]["company"]
        if not D["ranking"].empty else "History building"
    )
    if D["anomalies"].empty or "Direction" not in D["anomalies"].columns:
        positive = pd.DataFrame()
        negative = pd.DataFrame()
    else:
        positive = D["anomalies"][
            D["anomalies"]["Direction"] == "Positive"
        ]
        negative = D["anomalies"][
            D["anomalies"]["Direction"] == "Negative"
        ]
    positive_label = (
        f"{positive.iloc[0]['company']} — {positive.iloc[0]['metric']}"
        if len(positive) else "No confirmed anomaly"
    )
    negative_label = (
        f"{negative.iloc[0]['company']} — {negative.iloc[0]['metric']}"
        if len(negative) else "No confirmed anomaly"
    )

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        metric_card(
            "Sector regime",
            D["regime"],
            D["regime_note"],
        )
    with c2:
        metric_card(
            "Relative momentum leader",
            str(top_company),
            "Ranks peer-relative operating change, not stock direction.",
        )
    with c3:
        metric_card(
            "Largest positive divergence",
            positive_label,
            "Requires growth, peer divergence, unusualness and persistence.",
        )
    with c4:
        metric_card(
            "Largest negative divergence",
            negative_label,
            "Requires net removals and historically unusual relative weakness.",
        )

    st.markdown("### COMPANY RANKING")
    if D["ranking"].empty:
        st.info(
            "Four weekly observations are required for relative momentum. "
            "Continue daily collection."
        )
    else:
        visible = D["ranking"][[
            "Rank",
            "company",
            "Relative Operating Momentum",
            "Capacity 4W Growth %",
            "Capacity vs Peers pp",
            "Utilization 4W Growth %",
            "Commercial 4W Growth %",
            "Data Confidence",
        ]].rename(columns={"company": "Company"})
        st.dataframe(
            visible.style.format({
                "Relative Operating Momentum": "{:.1f}",
                "Capacity 4W Growth %": "{:+.1f}%",
                "Capacity vs Peers pp": "{:+.1f} pp",
                "Utilization 4W Growth %": "{:+.1f}%",
                "Commercial 4W Growth %": "{:+.1f}%",
                "Data Confidence": "{:.0f}%",
            }),
            width="stretch",
            hide_index=True,
        )

    left, right = st.columns(2)
    with left:
        st.markdown("### POSITIVE DIVERGENCES")
        if positive.empty:
            st.info("No positive move currently passes every anomaly test.")
        else:
            for _, row in positive.head(5).iterrows():
                st.markdown(
                    f"""<div class="callout positive">
                    <strong>{row['company']} — {row['metric']}</strong><br>
                    {row['Anomaly State']}<br>
                    {row['Trigger Explanation']}
                    </div>""",
                    unsafe_allow_html=True,
                )
    with right:
        st.markdown("### NEGATIVE DIVERGENCES")
        if negative.empty:
            st.info("No negative move currently passes every anomaly test.")
        else:
            for _, row in negative.head(5).iterrows():
                st.markdown(
                    f"""<div class="callout negative">
                    <strong>{row['company']} — {row['metric']}</strong><br>
                    {row['Anomaly State']}<br>
                    {row['Trigger Explanation']}
                    </div>""",
                    unsafe_allow_html=True,
                )

    st.markdown("### ONE-SENTENCE COMPANY TAKEAWAYS")
    st.dataframe(
        D["takeaways"],
        width="stretch",
        hide_index=True,
    )

    st.markdown("### DATA CONFIDENCE")
    c1, c2, c3 = st.columns(3)
    with c1:
        metric_card(
            "System health",
            D["health"]["status"].upper(),
            f"{len(D['health']['alerts'])} active alerts",
        )
    with c2:
        metric_card(
            "Tracked companies",
            str(len(D["coverage"])),
            "Comparable public job-board sources",
        )
    with c3:
        minimum_weeks = (
            int(
                D["weekly"].groupby("company")["week_end"].nunique().min()
            )
            if not D["weekly"].empty else 0
        )
        metric_card(
            "Minimum peer history",
            f"{minimum_weeks} weeks",
            "Four weeks enables initial momentum; twelve improves context.",
        )

with tabs[1]:
    st.markdown("### COMPANY DETAIL")
    if not selected_company:
        st.info("No company is available.")
    else:
        rows = D["latest_panel"][
            D["latest_panel"]["company"] == selected_company
        ].copy()
        if rows.empty:
            st.info("No weekly company metrics are available.")
        else:
            summary_columns = [
                "metric",
                "Current",
                "Absolute Change 1W",
                "Growth 4W %",
                "Growth 12W %",
                "Peer Divergence pp",
                "Historical Percentile",
                "Positive Persistence",
                "Negative Persistence",
                "Data Quality Score",
            ]
            st.dataframe(
                rows[summary_columns].style.format({
                    "Current": "{:.0f}",
                    "Absolute Change 1W": "{:+.0f}",
                    "Growth 4W %": "{:+.1f}%",
                    "Growth 12W %": "{:+.1f}%",
                    "Peer Divergence pp": "{:+.1f} pp",
                    "Historical Percentile": "{:.0f}",
                    "Data Quality Score": "{:.0f}%",
                }),
                width="stretch",
                hide_index=True,
            )

            company_history = D["panel"][
                D["panel"]["company"] == selected_company
            ]
            selected_metrics = st.multiselect(
                "Display metrics",
                ["Capacity", "Utilization", "Commercial"],
                default=["Capacity", "Utilization", "Commercial"],
            )
            chart = company_history[
                company_history["metric"].isin(selected_metrics)
            ]
            fig = px.line(
                chart,
                x="week_end",
                y="Growth 4W %",
                color="metric",
                markers=True,
                title=f"{selected_company}: four-week operating momentum",
            )
            fig.add_hline(y=0, line_dash="dot")
            plot(fig)

        st.markdown("### UNDERLYING JOB CHANGES")
        evidence = weekly_change_evidence(
            D["peers"], selected_company
        )
        if evidence.empty:
            st.info("A second weekly snapshot is required.")
        else:
            st.dataframe(
                evidence,
                width="stretch",
                hide_index=True,
                column_config={
                    "absolute_url": st.column_config.LinkColumn("Job page")
                },
            )

        st.markdown("### LOCATION CHANGES")
        locations = location_changes(D["peers"], selected_company)
        st.dataframe(
            locations,
            width="stretch",
            hide_index=True,
        )

with tabs[2]:
    st.markdown("### PEER COMPARISON")
    if D["latest_panel"].empty:
        st.info("No peer-comparison history is available.")
    else:
        metric = st.selectbox(
            "Operating category",
            ["Capacity", "Utilization", "Commercial", "Total"],
            key="peer_metric",
        )
        comparison = D["latest_panel"][
            D["latest_panel"]["metric"] == metric
        ].sort_values("Peer Divergence pp", ascending=False)

        chart = px.bar(
            comparison,
            x="company",
            y="Growth 4W %",
            color="Peer Divergence pp",
            hover_data=[
                "Current",
                "Absolute Change 4W",
                "Historical Percentile",
                "Data Quality Score",
            ],
            title=f"{metric}: four-week growth by company",
        )
        chart.add_hline(
            y=comparison["Peer Median 4W Growth %"].median(),
            line_dash="dot",
            annotation_text="Peer median",
        )
        plot(chart)

        st.dataframe(
            comparison[[
                "company",
                "Current",
                "Absolute Change 4W",
                "Growth 4W %",
                "Normalized 4W Change % of Company",
                "Peer Median 4W Growth %",
                "Peer Divergence pp",
                "Historical Percentile",
                "Data Quality Score",
            ]].style.format({
                "Current": "{:.0f}",
                "Absolute Change 4W": "{:+.0f}",
                "Growth 4W %": "{:+.1f}%",
                "Normalized 4W Change % of Company": "{:+.2f}%",
                "Peer Median 4W Growth %": "{:+.1f}%",
                "Peer Divergence pp": "{:+.1f} pp",
                "Historical Percentile": "{:.0f}",
                "Data Quality Score": "{:.0f}%",
            }),
            width="stretch",
            hide_index=True,
        )

with tabs[3]:
    st.markdown("### PERSISTENT ANOMALY TRACKING")
    if D["anomaly_history"].empty:
        st.info("No anomaly history is available.")
    else:
        states = [
            "New anomaly",
            "Persistent anomaly",
            "Strengthening anomaly",
            "Weakening anomaly",
            "Resolved anomaly",
        ]
        chosen_states = st.multiselect(
            "States",
            states,
            default=states,
        )
        view = D["anomaly_history"][
            D["anomaly_history"]["Anomaly State"].isin(chosen_states)
        ].sort_values(["week_end", "Severity"], ascending=[False, False])

        st.dataframe(
            view[[
                "week_end",
                "company",
                "metric",
                "Direction",
                "Anomaly State",
                "Severity",
                "Growth 4W %",
                "Peer Divergence pp",
                "Historical Percentile",
                "Added",
                "Removed",
                "Trigger Explanation",
            ]].style.format({
                "Severity": "{:.1f}",
                "Growth 4W %": "{:+.1f}%",
                "Peer Divergence pp": "{:+.1f} pp",
                "Historical Percentile": "{:.0f}",
                "Added": "{:.0f}",
                "Removed": "{:.0f}",
            }),
            width="stretch",
            hide_index=True,
        )

with tabs[4]:
    st.markdown("### OPERATING THESIS")
    if not selected_company:
        st.info("No company is available.")
    else:
        thesis = operating_thesis(selected_company, D["panel"])
        c1, c2 = st.columns([1, 2])
        with c1:
            metric_card(
                "Current regime",
                thesis["Regime"],
                "Peer-relative hiring interpretation",
            )
        with c2:
            st.markdown("#### Supporting evidence")
            for item in thesis["Supporting Evidence"]:
                st.write(f"✓ {item}")
            st.markdown("#### Contradicting evidence")
            for item in thesis["Contradicting Evidence"]:
                st.write(f"• {item}")
            st.markdown("#### What would invalidate it")
            for item in thesis["Invalidation"]:
                st.write(f"⚠ {item}")

with tabs[5]:
    st.markdown("### EVENT STUDIES")
    st.caption(
        "Add earnings, capacity, customer, financing and product events. "
        "The system measures observed hiring changes before them."
    )
    with st.expander("Add event"):
        event_date = st.date_input("Event date", key="event_date")
        event_type = st.selectbox(
            "Event type",
            [
                "Earnings",
                "Capacity",
                "Customer",
                "Financing",
                "Product",
                "Management",
                "Other",
            ],
        )
        event_title = st.text_input("Title")
        event_notes = st.text_area("Notes")
        event_url = st.text_input("Source URL")
        if st.button("Save event") and event_title.strip():
            add_event(
                event_date.isoformat(),
                event_type,
                event_title.strip(),
                event_notes,
                event_url,
            )
            load_data.clear()
            st.rerun()

    st.dataframe(D["events"], width="stretch", hide_index=True)
    st.markdown("### PRE-EVENT HIRING CHANGES")
    st.dataframe(
        D["event_leads"],
        width="stretch",
        hide_index=True,
    )

with tabs[6]:
    st.markdown("### DATA HEALTH")
    health = D["health"]
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        metric_card(
            "System status",
            health["status"].upper(),
            health["database_integrity_message"],
        )
    with c2:
        metric_card(
            "Recent successful runs",
            str(health["recent_successful_runs"]),
            "Last 30 recorded runs",
        )
    with c3:
        metric_card(
            "Recent failed runs",
            str(health["recent_failed_runs"]),
            "Last 30 recorded runs",
        )
    with c4:
        metric_card(
            "Active alerts",
            str(len(health["alerts"])),
            "Zero is the target",
        )

    if health["alerts"]:
        st.error("\n".join(f"• {item}" for item in health["alerts"]))
    else:
        st.success("Collection and data-health checks are passing.")

    st.markdown("### DATASET COVERAGE")
    st.dataframe(D["coverage"], width="stretch", hide_index=True)

    st.markdown("### PIPELINE RUNS")
    st.dataframe(
        D["pipeline_runs"],
        width="stretch",
        hide_index=True,
    )
    st.markdown("### REPORT DELIVERIES")
    st.dataframe(
        D["deliveries"],
        width="stretch",
        hide_index=True,
    )
    st.markdown("### SOURCE CHECKS")
    st.dataframe(
        D["source_health"],
        width="stretch",
        hide_index=True,
    )

with tabs[7]:
    st.markdown("### RESEARCH LAB")
    st.caption(
        "Technical statistics are intentionally separated from the trader brief. "
        "They become decision-relevant only with adequate out-of-sample history."
    )

    research_tabs = st.tabs([
        "Weekly/Monthly Email Preview",
        "Fundamental Forecast",
        "Return Tests",
        "Keywords & Projects",
        "Raw Tables",
    ])

    with research_tabs[0]:
        report_choice = st.radio(
            "Report",
            ["Weekly", "Monthly"],
            horizontal=True,
        )
        if report_choice == "Weekly":
            st.text_input("Subject", D["weekly_subject"])
            st.text_area("Body", D["weekly_text"], height=600)
        else:
            st.text_input("Subject", D["monthly_subject"])
            st.text_area("Body", D["monthly_text"], height=600)

    with research_tabs[1]:
        st.dataframe(
            D["revenue_diagnostics"],
            width="stretch",
            hide_index=True,
        )
        st.dataframe(
            D["revenue_predictions"],
            width="stretch",
            hide_index=True,
        )

    with research_tabs[2]:
        st.markdown("#### Correlations")
        st.dataframe(
            D["correlations"],
            width="stretch",
            hide_index=True,
        )
        st.markdown("#### Explicit out-of-sample rules")
        st.dataframe(
            D["rules"],
            width="stretch",
            hide_index=True,
        )
        st.markdown("#### Keyword lead/lag tests")
        st.dataframe(
            D["keyword_returns"],
            width="stretch",
            hide_index=True,
        )

    with research_tabs[3]:
        st.dataframe(
            D["initiative_table"],
            width="stretch",
            hide_index=True,
        )
        st.dataframe(
            D["keywords"],
            width="stretch",
            hide_index=True,
        )

    with research_tabs[4]:
        table_name = st.selectbox(
            "Table",
            [
                "Weekly summary",
                "Metric panel",
                "Anomaly history",
                "NBIS snapshots",
                "Peer snapshots",
                "NBIS change ledger",
            ],
        )
        selected = {
            "Weekly summary": D["weekly"],
            "Metric panel": D["panel"],
            "Anomaly history": D["anomaly_history"],
            "NBIS snapshots": D["nbis"],
            "Peer snapshots": D["peers"],
            "NBIS change ledger": D["nbis_changes"],
        }[table_name]
        st.dataframe(
            selected,
            width="stretch",
            hide_index=True,
        )
