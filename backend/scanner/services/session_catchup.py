"""Catch-up bookkeeping for the daily stock scans.

The daily stock scans are scheduled every hour instead of once after
the US close. Each run asks which completed US sessions have not been
scanned yet, so a scan missed while the host was asleep or offline is
made up at the next hourly run instead of being lost.
"""
from datetime import date, datetime, time

import pandas as pd
from django.core.cache import cache

from scanner.services.yahoo_daily import DEFAULT_TZ

DONE_KEY = 'daily_scan_done:{name}'
SESSION_CLOSE = time(16, 0)
SCAN_DELAY = pd.Timedelta(minutes=25)


def session_dates(bars):
    """Session dates of daily bars, oldest first.

    Args:
        bars: Daily bars indexed by session date, or None.

    Returns:
        List of ``date`` objects (empty when there are no bars).
    """
    if bars is None or bars.empty:
        return []
    return [ts.date() for ts in bars.index]


def last_done(name):
    """Last session a scan finished, from the cache.

    Args:
        name: Scan name, e.g. ``'stock_fvg'``.

    Returns:
        ``date`` or None when no session is recorded.
    """
    value = cache.get(DONE_KEY.format(name=name))
    return date.fromisoformat(value) if value else None


def mark_done(name, day):
    """Record the last session a scan finished.

    Args:
        name: Scan name.
        day: Session ``date``.

    Side effects:
        Writes a non-expiring cache key.
    """
    cache.set(DONE_KEY.format(name=name), day.isoformat(), timeout=None)


def sessions_to_scan(sessions, done, limit):
    """Completed sessions still waiting for a scan.

    Args:
        sessions: Completed session dates, oldest first.
        done: Last scanned session, or None if unknown.
        limit: Most sessions to catch up on (newest kept).

    Returns:
        Session dates to scan, oldest first. Only the latest session
        when nothing is known yet.
    """
    if not sessions:
        return []
    if done is None:
        return sessions[-1:]
    return [day for day in sessions if day > done][-limit:]


def session_scan_time(day):
    """When the on-time scan for a session would have run.

    Args:
        day: Session ``date``.

    Returns:
        Aware UTC ``datetime``: 25 minutes after the 16:00 New York
        close of that session.
    """
    close = pd.Timestamp(datetime.combine(day, SESSION_CLOSE)).tz_localize(DEFAULT_TZ)
    return (close + SCAN_DELAY).tz_convert('UTC').to_pydatetime()
