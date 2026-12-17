from __future__ import annotations

from datetime import datetime, timezone
import uuid

from alerts import (
    email_is_configured,
    send_email,
    send_failure_alert,
)
from collectors import run_core_collectors
from daily_report import save_daily_report
from db import (
    begin_pipeline_run,
    finish_pipeline_run,
    record_report_delivery,
    report_delivery_exists,
)
from reliability import (
    backup_database,
    export_research_tables,
    pipeline_lock,
    system_health_report,
    write_health_report,
)
from report_cadence import (
    monthly_due,
    monthly_period_key,
    weekly_due,
    weekly_period_key,
)
from trader_reports import (
    monthly_report,
    save_report,
    weekly_report,
)


def _deliver_scheduled_report(current_date) -> str:
    if not email_is_configured():
        return "not configured"

    if monthly_due(current_date):
        report_type = "monthly"
        period_key = monthly_period_key(current_date)
        generator = monthly_report
    elif weekly_due(current_date):
        report_type = "weekly"
        period_key = weekly_period_key(current_date)
        generator = weekly_report
    else:
        return "not due"

    if report_delivery_exists(report_type, period_key):
        return f"{report_type} already sent"

    subject, text, html = generator()
    try:
        send_email(subject, text, html)
        save_report(report_type)
        record_report_delivery(
            report_type,
            period_key,
            datetime.now(timezone.utc).isoformat(),
            subject,
            "sent",
        )
        return f"{report_type} sent"
    except Exception as exc:
        record_report_delivery(
            report_type,
            period_key,
            datetime.now(timezone.utc).isoformat(),
            subject,
            "failed",
            str(exc),
        )
        raise


def run(send_scheduled_email: bool = True) -> int:
    run_id = (
        datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        + "-"
        + uuid.uuid4().hex[:6]
    )
    started = datetime.now(timezone.utc).isoformat()
    begin_pipeline_run(run_id, started)

    status = "failed"
    email_status = "not attempted"
    report_path = ""
    notes = []
    results = []

    with pipeline_lock():
        try:
            backup = backup_database()
            if backup:
                print(f"[OK] Database backup: {backup}")

            results = run_core_collectors()
            for result in results:
                print(
                    f"[{result['status'].upper()}] {result['source']}: "
                    f"{result['rows']} rows"
                    + (
                        f" — {result['error']}"
                        if result["error"] else ""
                    )
                )

            report_path = str(save_daily_report())
            print(f"[OK] Internal daily audit report: {report_path}")

            exports = export_research_tables()
            print(f"[OK] Exported {len(exports)} research tables")

            health_path = write_health_report()
            print(f"[OK] Health report: {health_path}")

            health = system_health_report()
            failed = [r for r in results if r["status"] == "failed"]
            warnings = [r for r in results if r["status"] == "warning"]
            issues = [
                r["error"] for r in failed + warnings if r["error"]
            ]
            issues.extend(health["alerts"])

            if failed:
                status = "partial"
            elif issues:
                status = "warning"
            else:
                status = "success"

            if send_scheduled_email:
                email_status = _deliver_scheduled_report(
                    datetime.now().date()
                )
                print(f"[EMAIL] {email_status}")
            else:
                email_status = "disabled for this run"

            # Immediate email is reserved for operational failures/warnings.
            if issues and email_is_configured():
                try:
                    send_failure_alert(run_id, issues)
                    print("[OK] Failure/warning alert sent")
                except Exception as alert_exc:
                    notes.append(
                        f"Alert email failed: {alert_exc}"
                    )

            finish_pipeline_run(
                run_id=run_id,
                finished_at=datetime.now(timezone.utc).isoformat(),
                status=status,
                successful_sources=sum(
                    r["status"] == "success" for r in results
                ),
                failed_sources=sum(
                    r["status"] == "failed" for r in results
                ),
                warning_count=sum(
                    r["status"] == "warning" for r in results
                ) + len(health["alerts"]),
                snapshot_rows=sum(r["rows"] for r in results),
                report_path=report_path,
                email_status=email_status,
                notes=" | ".join(notes + issues[:20]),
            )
            print(f"\nPipeline status: {status}")
            return 0 if status in {"success", "warning"} else 1

        except Exception as exc:
            notes.append(f"{type(exc).__name__}: {exc}")
            finish_pipeline_run(
                run_id=run_id,
                finished_at=datetime.now(timezone.utc).isoformat(),
                status="failed",
                successful_sources=sum(
                    r["status"] == "success" for r in results
                ),
                failed_sources=sum(
                    r["status"] == "failed" for r in results
                ),
                warning_count=0,
                snapshot_rows=sum(r["rows"] for r in results),
                report_path=report_path,
                email_status=email_status,
                notes=" | ".join(notes),
            )
            if email_is_configured():
                try:
                    send_failure_alert(run_id, notes)
                except Exception:
                    pass
            raise


if __name__ == "__main__":
    raise SystemExit(run(send_scheduled_email=True))
