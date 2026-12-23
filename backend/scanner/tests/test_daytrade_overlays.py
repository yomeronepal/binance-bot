"""Tests for the day-trade research overlays, scan health and maker fee."""
import math
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest
from django.core.cache.backends.locmem import LocMemCache

from scanner.strategies import daytrade_overlays as ov
from scanner.tasks import daytrade_scan_health as health
from scanner.tasks.daytrade_executor import _trade_cost
from signals.views.daytrade_health import funding_tally, vol_tally

NOW = datetime(2026, 12, 23, 12, 5, tzinfo=timezone.utc)


def _event(hours_ago, rate):
    """One fundingRate row settled ``hours_ago`` before NOW."""
    return {'fundingTime': (NOW - timedelta(hours=hours_ago)).timestamp() * 1000, 'fundingRate': str(rate)}


@pytest.fixture
def memory_cache(monkeypatch):
    """Keep scan bookkeeping out of the shared Redis cache."""
    memory = LocMemCache('scan-health-test', {})
    memory.clear()
    monkeypatch.setattr(health, 'cache', memory)


def test_funding_average_uses_last_three_days_only():
    events = [_event(100, 0.01), _event(40, 0.0001), _event(8, 0.0003)]
    assert ov.funding_3d_pct(events, NOW) == pytest.approx(0.02)


def test_funding_average_none_without_recent_events():
    assert ov.funding_3d_pct([_event(100, 0.001)], NOW) is None
    assert ov.funding_3d_pct([], NOW) is None


@pytest.mark.parametrize('direction,funding,expected', [
    ('SHORT', -0.001, 'skip'), ('SHORT', 0.0, 'pass'), ('SHORT', 0.02, 'pass'),
    ('LONG', 0.011, 'skip'), ('LONG', 0.01, 'pass'), ('LONG', -0.05, 'pass'),
    ('LONG', None, 'unknown'),
])
def test_funding_rule(direction, funding, expected):
    assert ov.funding_rule(direction, funding) == expected


def _closes(daily_moves):
    """Close series from a list of daily log returns."""
    closes = [100.0]
    for r in daily_moves:
        closes.append(closes[-1] * math.exp(r))
    return closes


def test_vol_multiplier_needs_history():
    assert ov.vol_size_multiplier(_closes([0.01, -0.01] * 50)) is None


def test_vol_multiplier_steady_market_near_one():
    out = ov.vol_size_multiplier(_closes([0.02, -0.02] * 200))
    assert out['vol_size_mult'] == pytest.approx(1.0, abs=0.02)


def test_vol_multiplier_shrinks_after_a_spike_and_is_clipped():
    out = ov.vol_size_multiplier(_closes([0.01, -0.01] * 200 + [0.2, -0.2] * 5))
    assert out['vol_size_mult'] == ov.SIZE_MIN
    assert out['btc_vol_pct'] > out['btc_vol_median_pct']


def test_vol_multiplier_grows_when_calm_and_is_clipped():
    out = ov.vol_size_multiplier(_closes([0.04, -0.04] * 200 + [0.001, -0.001] * 40))
    assert out['vol_size_mult'] == ov.SIZE_MAX


def test_overlay_meta_tags_without_enforcing():
    meta = ov.overlay_meta('SHORT', [_event(8, -0.0001)], [], NOW)
    assert meta['funding_rule'] == 'skip'
    assert meta['funding_enforced'] is False
    assert 'skip_reason' not in meta
    assert meta['vol_size_mult'] is None


def test_overlay_meta_enforced_skip_sets_reason():
    meta = ov.overlay_meta('SHORT', [_event(8, -0.0001)], [], NOW, enforce_funding=True)
    assert meta['skip_reason'] == 'funding_filter'
    passing = ov.overlay_meta('SHORT', [_event(8, 0.0001)], [], NOW, enforce_funding=True)
    assert 'skip_reason' not in passing


def test_due_slots_counts_quarter_hour_scans():
    start = datetime(2026, 12, 23, 0, 0, tzinfo=timezone.utc)
    assert health.due_slots(start, start + timedelta(hours=24)) == 96
    assert health.due_slots(start, start + timedelta(minutes=1)) == 1
    assert health.due_slots(start + timedelta(minutes=1), start + timedelta(minutes=15)) == 0


def test_scan_health_full_coverage(memory_cache):
    first = NOW - timedelta(hours=24)
    slot = first.replace(minute=1, second=0, microsecond=0)
    while slot <= NOW:
        health.record_scan_run(slot + timedelta(seconds=20))
        slot += timedelta(minutes=15)
    out = health.scan_health(NOW, 24)
    assert out['status'] == 'ok'
    assert out['ratio'] >= 0.95
    assert out['minutes_since_last'] < 20


def test_scan_health_flags_missed_scans(memory_cache):
    slot = (NOW - timedelta(hours=24)).replace(minute=1, second=0, microsecond=0)
    n = 0
    while slot <= NOW:
        if n % 4:
            health.record_scan_run(slot)
        slot += timedelta(minutes=15)
        n += 1
    health.record_scan_run(NOW - timedelta(minutes=4))
    out = health.scan_health(NOW, 24)
    assert out['status'] == 'bad'
    assert 0.7 < out['ratio'] < 0.8
    assert out['largest_gap_minutes'] >= 30


def test_scan_health_stale_when_no_recent_run(memory_cache):
    health.record_scan_run(NOW - timedelta(hours=2))
    assert health.scan_health(NOW, 24)['status'] == 'stale'
    assert health.scan_health(NOW, 24)['minutes_since_last'] == pytest.approx(120)


def test_scan_health_empty_cache_is_stale(memory_cache):
    out = health.scan_health(NOW, 24)
    assert out['status'] == 'stale'
    assert out['last_run'] is None


def test_maker_exit_halves_exit_fee_and_drops_slippage():
    trade = SimpleNamespace(quantity=Decimal('10'), entry_price=Decimal('100'), entry_time=NOW)
    assert _trade_cost(trade, Decimal('100'), NOW) == Decimal('1.2000')
    assert _trade_cost(trade, Decimal('100'), NOW, maker_exit=True) == Decimal('0.8000')


def test_tallies_group_trades_by_tag():
    trades = [(57.0, {'funding_rule': 'pass', 'vol_size_mult': 1.5}),
              (-26.0, {'funding_rule': 'skip', 'vol_size_mult': 0.5}),
              (-26.0, {'funding_rule': 'skip'})]
    tally = funding_tally(trades)
    assert tally['pass'] == {'trades': 1, 'wins': 1, 'win_rate': 100.0, 'pnl': 57.0}
    assert tally['skip']['trades'] == 2 and tally['skip']['pnl'] == -52.0
    assert tally['unknown']['win_rate'] is None
    assert vol_tally(trades) == {'trades': 3, 'pnl': 5.0, 'sized_pnl': 46.5}
