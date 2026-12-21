"""Tests for the daily stock scans' missed-session catch-up."""
from datetime import date, datetime, timezone as dt_timezone

import pytest
from django.core.cache.backends.locmem import LocMemCache

from scanner.services import session_catchup
from scanner.services.session_catchup import (
    last_done,
    mark_done,
    session_scan_time,
    sessions_to_scan,
)

DAYS = [date(2026, 12, d) for d in (7, 8, 9, 10, 11)]


@pytest.fixture
def memory_cache(monkeypatch):
    """Keep scan bookkeeping out of the shared Redis cache."""
    monkeypatch.setattr(session_catchup, 'cache', LocMemCache('catchup-test', {}))


def test_only_latest_session_when_nothing_recorded():
    assert sessions_to_scan(DAYS, None, 5) == [date(2026, 12, 11)]


def test_sessions_after_last_done():
    assert sessions_to_scan(DAYS, date(2026, 12, 9), 5) == DAYS[3:]


def test_up_to_date_and_empty():
    assert sessions_to_scan(DAYS, date(2026, 12, 11), 5) == []
    assert sessions_to_scan([], None, 5) == []


def test_catch_up_keeps_newest_sessions():
    assert sessions_to_scan(DAYS, date(2026, 11, 1), 2) == DAYS[3:]


def test_scan_time_follows_new_york_close():
    assert session_scan_time(date(2026, 12, 18)) == datetime(2026, 12, 18, 21, 25, tzinfo=dt_timezone.utc)
    assert session_scan_time(date(2026, 7, 1)) == datetime(2026, 7, 1, 20, 25, tzinfo=dt_timezone.utc)


def test_mark_and_read_done(memory_cache):
    assert last_done('x') is None
    mark_done('x', date(2026, 12, 11))
    assert last_done('x') == date(2026, 12, 11)
