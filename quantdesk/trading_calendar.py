"""Small exchange-calendar helper for next-session labels.

The strategy/forward-review code must distinguish "next weekday" from "next
trading session": 2027-01-01 is a Friday but a market holiday, so an after-close
snapshot on 2026-12-31 belongs to 2027-01-04, not 2027-01-01.  The weekday
holiday sets below are derived from the Sina/AkShare exchange calendar
(``calendar_trade_date_hist_sina``; 2026-12-31 fetch).  Dates outside the known
window and future calendar changes fall back to "next weekday"; callers treat
the resulting date as pending until the actual session bars arrive, at which
point the real trading calendar is authoritative again.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

# Weekdays on which the mainland A-share exchanges are closed.
WEEKDAY_HOLIDAYS: frozenset[str] = frozenset({
    # 2026
    "2026-01-01", "2026-01-02", "2026-02-16", "2026-02-17", "2026-02-18",
    "2026-02-19", "2026-02-20", "2026-02-23", "2026-04-06", "2026-05-01",
    "2026-05-04", "2026-05-05", "2026-06-19", "2026-09-25", "2026-10-01",
    "2026-10-02", "2026-10-05", "2026-10-06", "2026-10-07",
    # 2027
    "2027-01-01", "2027-02-05", "2027-02-08", "2027-02-09", "2027-02-10",
    "2027-02-11", "2027-02-12", "2027-04-05", "2027-05-03", "2027-05-04",
    "2027-05-05", "2027-06-09", "2027-09-15", "2027-10-01", "2027-10-04",
    "2027-10-05", "2027-10-06", "2027-10-07",
})

KNOWN_CALENDAR_YEARS = frozenset({2026, 2027})


def _as_date(value: date | datetime | str) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def is_trading_day(value: date | datetime | str) -> bool:
    """Weekday and not a known exchange holiday (known window only)."""

    d = _as_date(value)
    if d.weekday() >= 5:
        return False
    if d.year in KNOWN_CALENDAR_YEARS:
        return d.isoformat() not in WEEKDAY_HOLIDAYS
    return True


def next_trading_day(value: date | datetime | str, *, include_self: bool = False) -> str:
    """Return the next A-share trading day after ``value`` (holiday-aware)."""

    d = _as_date(value)
    if include_self and is_trading_day(d):
        return d.isoformat()
    for _ in range(30):
        d = d + timedelta(days=1)
        if is_trading_day(d):
            return d.isoformat()
    return (d + timedelta(days=1)).isoformat()


def next_session_after(value: date | datetime | str, sessions: list[str] | None = None) -> str | None:
    """Prefer the real index-bar calendar; fall back to the holiday-aware calendar."""

    day = _as_date(value).isoformat()
    for s in sessions or []:
        if s > day:
            return s
    if not sessions:
        return None
    # When the calendar is exhausted, infer the pending next session.  If the
    # calendar simply ends before ``day`` (a future / weekend date), use the
    # holiday-aware helper as well.
    return next_trading_day(day)
