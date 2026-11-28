"""Minimal cron expression evaluator for BBS forward scheduling.

Supports the five-field standard cron format::

    <minute> <hour> <dom> <month> <dow>

Each field accepts:
  *       — any value
  n       — exact value
  */n     — every n (step from 0)
  n-m     — range (inclusive)
  n,m,... — list of values

Designed for the common BBS forwarding patterns:
  ``0 0,2,4 * * *`` — midnight, 2 a.m., and 4 a.m. in the selected timezone
  ``*/15 * * * *``  — every 15 minutes
  ``0 6,18 * * *``  — 06:00 and 18:00 UTC
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def valid(expr: str) -> bool:
    """Check the five-field syntax this scheduler supports."""
    parts = expr.strip().split()
    if len(parts) != 5:
        return False
    for spec, lo, hi in zip(parts, (0, 0, 1, 1, 0), (59, 23, 31, 12, 6)):
        if spec == "*":
            continue
        for item in spec.split(","):
            if re.fullmatch(r"\*/[0-9]+", item):
                if int(item[2:]) < 1:
                    return False
            elif re.fullmatch(r"[0-9]+-[0-9]+", item):
                start, end = map(int, item.split("-"))
                if not lo <= start <= end <= hi:
                    return False
            elif re.fullmatch(r"[0-9]+", item):
                if not lo <= int(item) <= hi:
                    return False
            else:
                return False
    return True


def valid_timezone(name: str) -> bool:
    try:
        ZoneInfo(name)
        return True
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        return False


def matches(expr: str, dt: datetime | None = None, *, timezone_name: str = "UTC") -> bool:
    """Match a UTC instant against a schedule in its configured timezone."""
    if not valid(expr) or not valid_timezone(timezone_name):
        return False
    if dt is None:
        dt = datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return _matches(expr, dt.astimezone(ZoneInfo(timezone_name)))


def _matches(expr: str, dt: datetime) -> bool:
    parts = expr.strip().split()
    if len(parts) != 5:
        return False

    minute, hour, dom, month, dow = parts
    return (
        _field(minute, dt.minute, 0, 59)
        and _field(hour,   dt.hour,   0, 23)
        and _field(dom,    dt.day,    1, 31)
        and _field(month,  dt.month,  1, 12)
        and _field(dow,    dt.weekday(), 0, 6)   # 0=Monday per Python
    )


def _field(spec: str, value: int, lo: int, hi: int) -> bool:
    if spec == "*":
        return True

    for part in spec.split(","):
        part = part.strip()
        # */n  — step
        if part.startswith("*/"):
            step = int(part[2:])
            if step > 0 and (value - lo) % step == 0:
                return True
        # n-m  — range
        elif "-" in part and not part.startswith("-"):
            a, _, b = part.partition("-")
            if int(a) <= value <= int(b):
                return True
        # n    — exact
        else:
            if int(part) == value:
                return True

    return False


def next_run_minutes(
    expr: str, from_dt: datetime | None = None, *, timezone_name: str = "UTC"
) -> int | None:
    """Return minutes until the next matching time (max scan: 1 week).

    Returns None if no match is found within the scan window (should never
    happen for valid expressions).
    """
    if not valid(expr) or not valid_timezone(timezone_name):
        return None
    if from_dt is None:
        from_dt = datetime.now(timezone.utc)
    from datetime import timedelta
    dt = from_dt.replace(second=0, microsecond=0) + timedelta(minutes=1)
    for _ in range(60 * 24 * 7):  # scan up to 1 week
        if matches(expr, dt, timezone_name=timezone_name):
            delta = dt - from_dt
            return int(delta.total_seconds() // 60)
        dt += timedelta(minutes=1)
    return None
