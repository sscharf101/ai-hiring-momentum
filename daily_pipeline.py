from __future__ import annotations
from jobs import collect_live
from prices import update_prices
from ats import collect_peers
from daily_report import save_daily_report
from email_report import send_daily_email


def run(send_email=True):
    failures = []
    print("AI Infrastructure Operating Intelligence — Daily Pipeline")
    print("=" * 62)
    for label, fn in [
        ("Collect live NBIS jobs", collect_live),
        ("Update NBIS prices", update_prices),
        ("Collect peer boards", collect_peers),
    ]:
        try:
            print(f"[OK] {label}: {fn()}")
        except Exception as exc:
            failures.append(f"{label}: {exc}")
            print(f"[ERROR] {label}: {exc}")

    try:
        print(f"[OK] Report saved: {save_daily_report()}")
    except Exception as exc:
        failures.append(f"Generate report: {exc}")
        print(f"[ERROR] Generate report: {exc}")

    if send_email:
        try:
            send_daily_email()
            print("[OK] Email sent")
        except Exception as exc:
            failures.append(f"Send email: {exc}")
            print(f"[ERROR] Send email: {exc}")

    if failures:
        print("\nCompleted with issues:")
        for failure in failures:
            print(f" - {failure}")
        return 1
    print("\nPipeline completed successfully.")
    return 0


if __name__ == "__main__":
    raise SystemExit(run(send_email=True))
