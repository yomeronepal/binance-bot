"""Tests for the offline NYSE session calendar."""
from datetime import date, datetime, timezone as dt_timezone

from scanner.services.nyse_calendar import (
    expiry,
    is_session,
    last_completed_session,
    session_after,
    sessions_between,
)


def utc(*args):
    """Aware UTC datetime."""
    return datetime(*args, tzinfo=dt_timezone.utc)


def test_holidays_and_weekends_are_not_sessions():
    assert not is_session(date(2026, 12, 25))
    assert not is_session(date(2027, 1, 1))
    assert not is_session(date(2026, 12, 19))
    assert is_session(date(2026, 12, 24))


def test_last_completed_session_waits_for_the_close():
    assert last_completed_session(utc(2026, 12, 21, 17, 0)) == date(2026, 12, 18)
    assert last_completed_session(utc(2026, 12, 21, 21, 10)) == date(2026, 12, 21)
    assert last_completed_session(utc(2026, 12, 26, 12, 0)) == date(2026, 12, 24)


def test_counting_and_stepping_skip_holidays():
    assert sessions_between(date(2026, 12, 18), date(2026, 12, 29)) == 6
    assert sessions_between(date(2026, 12, 18), date(2026, 12, 18)) == 0
    assert session_after(date(2026, 12, 18), 10) == date(2027, 1, 5)


def test_expiry_counts_down():
    assert expiry(date(2026, 12, 18), 10, utc(2026, 12, 21, 17, 0)) == (10, date(2027, 1, 5))
    assert expiry(date(2026, 12, 18), 10, utc(2026, 12, 22, 22, 0)) == (8, date(2027, 1, 5))
    assert expiry(date(2026, 12, 1), 10, utc(2026, 12, 22, 22, 0))[0] == 0
