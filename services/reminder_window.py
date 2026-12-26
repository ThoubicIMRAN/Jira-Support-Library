"""Business-hours rule for recording reminders: weekdays, between start and end hour, in one zone.

Pure functions, so they can be tested without a clock or a database.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo


def _zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except Exception:  # noqa: BLE001 - an unknown zone falls back to UTC
        return ZoneInfo("UTC")


def in_window(now: datetime, tz_name: str, start_hour: int, end_hour: int) -> bool:
    """True when ``now`` is a weekday between start_hour (inclusive) and end_hour (exclusive)."""
    local = now.astimezone(_zone(tz_name)) if now.tzinfo else now.replace(tzinfo=_zone(tz_name))
    if local.weekday() >= 5:
        return False
    return start_hour <= local.hour < end_hour


def next_window_start(now: datetime, tz_name: str, start_hour: int, end_hour: int) -> datetime:
    """The next moment the window opens, in the given zone."""
    zone = _zone(tz_name)
    local = now.astimezone(zone) if now.tzinfo else now.replace(tzinfo=zone)
    candidate = local.replace(hour=start_hour, minute=0, second=0, microsecond=0)
    if candidate <= local or candidate.weekday() >= 5 or local.hour >= end_hour:
        candidate = candidate + timedelta(days=1)
    while candidate.weekday() >= 5:
        candidate = candidate + timedelta(days=1)
    return candidate
