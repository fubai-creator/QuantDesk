"""V3.10 exchange-calendar corrections for next-session labels."""
from __future__ import annotations

from quantdesk import signal_review
from quantdesk.trading_calendar import is_trading_day, next_trading_day, next_session_after


def test_2027_new_year_is_not_a_trading_day():
    assert is_trading_day("2026-12-31") is True
    assert is_trading_day("2027-01-01") is False  # Friday holiday
    assert is_trading_day("2027-01-02") is False  # Saturday
    assert next_trading_day("2026-12-31") == "2027-01-04"
    assert next_trading_day("2026-12-31", include_self=True) == "2026-12-31"
    assert next_trading_day("2027-01-04") == "2027-01-05"


def test_entry_mapping_after_close_skips_holiday():
    sessions = ["2026-12-29", "2026-12-30", "2026-12-31"]
    # After-close snapshot on NYE: first executable session is 2027-01-04.
    assert signal_review.entry_session_for("2026-12-31T15:00:00+08:00", sessions) == "2027-01-04"
    # Pre-open signal on NYE still enters that day's open.
    assert signal_review.entry_session_for("2026-12-31T09:25:00+08:00", sessions) == "2026-12-31"
    # Real session list is authoritative when it extends further.
    assert next_session_after("2026-12-31", sessions + ["2027-01-04"]) == "2027-01-04"


def test_known_holidays_2026_and_2027():
    assert is_trading_day("2026-10-01") is False
    assert is_trading_day("2027-02-05") is False
    assert is_trading_day("2027-02-15") is True
