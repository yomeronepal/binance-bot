"""Record day-trade scan runs and report how many scheduled scans ran.

The scanner is scheduled every 15 minutes (HH:01, :16, :31, :46 UTC).
Each completed scan appends its time to a cache list; the health check
compares the runs in the last window against the slots that were due,
so a sleeping host or a stopped worker shows up as missed scans.
"""
from datetime import datetime, timedelta, timezone

from django.core.cache import cache

RUNS_KEY = 'daytrade_scan_runs'
SLOT = timedelta(minutes=15)
SLOT_OFFSET = timedelta(minutes=1)
KEEP = timedelta(hours=48)
STALE_AFTER = timedelta(minutes=20)
OK_RATIO, WARN_RATIO = 0.95, 0.80


def _runs():
    """Stored scan times as aware datetimes, oldest first."""
    return [datetime.fromtimestamp(t, tz=timezone.utc) for t in cache.get(RUNS_KEY) or []]


def record_scan_run(now):
    """Append a completed scan time and drop entries older than 48h.

    Args:
        now: Aware datetime when the scan finished.
    """
    cutoff = (now - KEEP).timestamp()
    stamps = [t for t in cache.get(RUNS_KEY) or [] if t >= cutoff]
    stamps.append(now.timestamp())
    cache.set(RUNS_KEY, stamps, timeout=int(KEEP.total_seconds()))


def due_slots(start, end):
    """Number of scheduled scan slots strictly after start, up to end.

    Args:
        start: Window start (aware datetime).
        end: Window end (aware datetime).

    Returns:
        Count of HH:01/16/31/46 times in (start, end].
    """
    anchor = start.replace(minute=0, second=0, microsecond=0) + SLOT_OFFSET
    slot = anchor
    while slot <= start:
        slot += SLOT
    count = 0
    while slot <= end:
        count += 1
        slot += SLOT
    return count


def _status(ratio, last_age):
    """Health label from the run ratio and the age of the last run."""
    if last_age is None or last_age > STALE_AFTER:
        return 'stale'
    if ratio >= OK_RATIO:
        return 'ok'
    return 'warning' if ratio >= WARN_RATIO else 'bad'


def _largest_gap(runs, start, end):
    """Longest stretch without a scan inside the window, in minutes."""
    points = [start] + [r for r in runs if r > start] + [end]
    gaps = [(b - a).total_seconds() / 60 for a, b in zip(points, points[1:])]
    return round(max(gaps), 1) if gaps else 0.0


def scan_health(now, hours=24):
    """Scan coverage over the last ``hours``.

    The window starts at the later of now - hours and the first recorded
    run, so a fresh cache does not count slots it never watched.

    Args:
        now: Aware datetime of the check.
        hours: Window length.

    Returns:
        Dict with window, due, ran, ratio, last_run, minutes since the
        last run, largest gap in minutes and a status label.
    """
    runs = _runs()
    start = now - timedelta(hours=hours)
    watched = [r for r in runs if r > start]
    if runs and runs[0] > start:
        start = runs[0] - SLOT
    due = due_slots(start, now)
    ran = min(len(watched), due) if due else len(watched)
    ratio = ran / due if due else 0.0
    last = runs[-1] if runs else None
    age = now - last if last else None
    return {
        'window_hours': hours,
        'due': due,
        'ran': ran,
        'ratio': round(ratio, 3),
        'last_run': last.isoformat() if last else None,
        'minutes_since_last': round(age.total_seconds() / 60, 1) if age else None,
        'largest_gap_minutes': _largest_gap(watched, start, now) if runs else None,
        'status': _status(ratio, age),
    }
