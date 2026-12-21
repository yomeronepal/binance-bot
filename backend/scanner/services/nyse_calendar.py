"""US stock market (NYSE) session calendar, offline.

Counts and steps through full trading sessions so the stock FVG
signals page can say how many sessions a resting buy limit has left
before the scan expires it.
"""
from datetime import time, timedelta

import pandas as pd
from pandas.tseries.holiday import (
    AbstractHolidayCalendar,
    GoodFriday,
    Holiday,
    USLaborDay,
    USMartinLutherKingJr,
    USMemorialDay,
    USPresidentsDay,
    USThanksgivingDay,
    nearest_workday,
)
from pandas.tseries.offsets import CustomBusinessDay

EXCHANGE_TZ = 'America/New_York'
SESSION_DONE = time(16, 5)


class NyseHolidays(AbstractHolidayCalendar):
    """Full-day NYSE closures."""

    rules = [
        Holiday('NewYearsDay', month=1, day=1, observance=nearest_workday),
        USMartinLutherKingJr,
        USPresidentsDay,
        GoodFriday,
        USMemorialDay,
        Holiday('Juneteenth', month=6, day=19, start_date='2022-01-01', observance=nearest_workday),
        Holiday('IndependenceDay', month=7, day=4, observance=nearest_workday),
        USLaborDay,
        USThanksgivingDay,
        Holiday('Christmas', month=12, day=25, observance=nearest_workday),
    ]


SESSION = CustomBusinessDay(calendar=NyseHolidays())


def is_session(day):
    """Whether a date is a full NYSE trading day.

    Args:
        day: ``date``.

    Returns:
        True on a trading day.
    """
    return SESSION.is_on_offset(pd.Timestamp(day))


def last_completed_session(now):
    """Latest session whose close has passed.

    Args:
        now: Aware ``datetime``.

    Returns:
        Session ``date``.
    """
    local = pd.Timestamp(now).tz_convert(EXCHANGE_TZ)
    day = local.date()
    if is_session(day) and local.time() >= SESSION_DONE:
        return day
    return (pd.Timestamp(day) - SESSION).date()


def sessions_between(start, end):
    """Sessions dated after ``start`` up to and including ``end``.

    Args:
        start: ``date`` (excluded).
        end: ``date`` (included).

    Returns:
        Number of sessions, zero when ``end`` is not after ``start``.
    """
    if end <= start:
        return 0
    days = pd.date_range(start + timedelta(days=1), end, freq=SESSION)
    return len(days)


def session_after(day, count):
    """The ``count``-th session after ``day``.

    Args:
        day: ``date``.
        count: Sessions to step forward (at least 1).

    Returns:
        Session ``date``.
    """
    return (pd.Timestamp(day) + count * SESSION).date()


def expiry(signal_day, valid_sessions, now):
    """When a resting order from ``signal_day`` expires.

    Args:
        signal_day: Session ``date`` of the signal.
        valid_sessions: Sessions the order rests for.
        now: Aware ``datetime``.

    Returns:
        Tuple (sessions left, last session ``date`` it can fill).
    """
    used = sessions_between(signal_day, last_completed_session(now))
    return max(valid_sessions - used, 0), session_after(signal_day, valid_sessions)
