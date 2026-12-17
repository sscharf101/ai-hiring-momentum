from __future__ import annotations

from datetime import date, datetime, timedelta


def first_business_day(year: int, month: int) -> date:
    current = date(year, month, 1)
    while current.weekday() >= 5:
        current += timedelta(days=1)
    return current


def weekly_period_key(current: date) -> str:
    monday = current - timedelta(days=current.weekday())
    return monday.isoformat()


def monthly_period_key(current: date) -> str:
    return f"{current.year:04d}-{current.month:02d}"


def weekly_due(current: date) -> bool:
    return current.weekday() == 0


def monthly_due(current: date) -> bool:
    return current == first_business_day(current.year, current.month)
