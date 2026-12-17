from __future__ import annotations
import json
from reliability import system_health_report, write_health_report


if __name__ == "__main__":
    path = write_health_report()
    report = system_health_report()
    print(json.dumps(report, indent=2, default=str))
    print(f"\nSaved: {path}")
    raise SystemExit(0 if report["status"] == "healthy" else 1)
