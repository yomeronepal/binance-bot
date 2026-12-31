"""Tests for the day-trade volatility pause."""
import statistics
from datetime import datetime, timezone

import pytest

from scanner.strategies import daytrade_overlays as ov
from scanner.strategies.daytrade_signal_engine import DayTradeSignalConfig
from signals.strategy_guide import daytrade as guide

NOW = datetime(2026, 12, 31, 12, 1, tzinfo=timezone.utc)


def _closes(moves):
    """Close series from simple daily returns."""
    closes = [100.0]
    for r in moves:
        closes.append(closes[-1] * (1 + r))
    return closes


def _calm():
    """Closes with about 19% annual volatility."""
    return _closes([0.01, -0.01] * 20)


def _wild():
    """Closes with about 96% annual volatility."""
    return _closes([0.05, -0.05] * 20)


def test_vol30_matches_sample_std_of_last_30_returns():
    closes = _closes([0.002 * (i % 7 - 3) for i in range(60)])
    returns = [b / a - 1 for a, b in zip(closes[-31:], closes[-30:])]
    expected = statistics.stdev(returns) * 365 ** 0.5 * 100
    assert ov.btc_vol30_pct(closes) == pytest.approx(expected)


def test_vol30_needs_31_closes():
    assert ov.btc_vol30_pct(_closes([0.01] * 29)) is None
    assert ov.btc_vol30_pct([]) is None


@pytest.mark.parametrize('vol,limit,expected', [
    (60.0, 55.0, True), (55.0, 55.0, False), (40.0, 55.0, False),
    (None, 55.0, False), (90.0, None, False), (90.0, 0, False),
])
def test_vol_paused(vol, limit, expected):
    assert ov.vol_paused(vol, limit) is expected


def test_overlay_meta_skips_when_volatility_is_high():
    meta = ov.overlay_meta('SHORT', [], _wild(), NOW, vol_pause_max_pct=55.0)
    assert meta['vol_paused'] is True
    assert meta['btc_vol30_pct'] > 55
    assert meta['skip_reason'] == 'vol_pause'


def test_overlay_meta_trades_when_volatility_is_normal():
    meta = ov.overlay_meta('SHORT', [], _calm(), NOW, vol_pause_max_pct=55.0)
    assert meta['vol_paused'] is False
    assert 'skip_reason' not in meta


def test_vol_pause_wins_over_funding_skip():
    funding = [{'fundingTime': NOW.timestamp() * 1000 - 3600e3, 'fundingRate': '-0.0001'}]
    meta = ov.overlay_meta('SHORT', funding, _wild(), NOW, enforce_funding=True,
                           vol_pause_max_pct=55.0)
    assert meta['skip_reason'] == 'vol_pause'


def test_missing_btc_data_never_pauses():
    meta = ov.overlay_meta('LONG', [], [], NOW, vol_pause_max_pct=55.0)
    assert meta['btc_vol30_pct'] is None
    assert 'skip_reason' not in meta


def test_pause_off_records_no_pause_fields():
    meta = ov.overlay_meta('SHORT', [], _wild(), NOW)
    assert 'vol_paused' not in meta and 'skip_reason' not in meta


def test_config_reads_pause_settings_from_db_row():
    from signals.models.daytrade import DayTradeStrategyConfig
    row = DayTradeStrategyConfig(vol_pause_max_pct=60.0)
    cfg = DayTradeSignalConfig.from_db(row)
    assert cfg.vol_pause_enabled is True
    assert cfg.vol_pause_max_pct == 60.0
    row.vol_pause_enabled = False
    assert DayTradeSignalConfig.from_db(row).vol_pause_enabled is False


def test_guide_bullet_mentions_the_limit():
    cfg = DayTradeSignalConfig(vol_pause_enabled=True, vol_pause_max_pct=55.0)
    assert '55% a year' in guide._vol_pause_item(cfg)
    assert guide._vol_pause_item(DayTradeSignalConfig()) == ''


@pytest.mark.django_db
def test_paused_signal_is_stored_expired():
    from scanner.strategies.daytrade_signal_engine import DayTradeSignalEngine
    from signals.models.daytrade import DayTradeSignal
    engine = DayTradeSignalEngine(DayTradeSignalConfig())
    engine.annotate = lambda symbol, direction: ov.overlay_meta(
        direction, [], _wild(), NOW, vol_pause_max_pct=55.0)
    result = {
        'symbol': 'SOLUSDT', 'direction': 'SHORT', 'entry': 100.0, 'stop_loss': 102.5,
        'tp1': 94.0, 'tp2': 94.0, 'atr': 0.5, 'confidence': 0.8, 'score': 10.0,
        'candle_open_time': NOW, 'conditions': {'trend': True},
    }
    assert engine._persist(result) is None
    stored = DayTradeSignal.objects.get(symbol='SOLUSDT')
    assert stored.status == 'EXPIRED'
    assert stored.meta['skip_reason'] == 'vol_pause'


@pytest.fixture
def memory_caches(monkeypatch):
    """Keep the endpoint's cache reads off the shared Redis cache."""
    from django.core.cache.backends.locmem import LocMemCache
    from scanner.tasks import daytrade_scan_health as health
    from signals.views import daytrade_health as view
    memory = LocMemCache('vol-pause-endpoint', {})
    memory.clear()
    monkeypatch.setattr(health, 'cache', memory)
    monkeypatch.setattr(view, 'cache', memory)
    return memory


@pytest.mark.django_db
def test_scan_health_reports_pause_and_skips(memory_caches):
    from rest_framework.test import APIClient
    from scanner.services.overlay_inputs import BTC_CLOSES_KEY
    from signals.models.daytrade import DayTradeSignal
    memory_caches.set(BTC_CLOSES_KEY, _wild())
    DayTradeSignal.objects.create(
        symbol='SOLUSDT', direction='SHORT', entry_timeframe='15m', trend_timeframe='1h',
        candle_open_time=NOW, entry=100, stop_loss=102.5, tp1=94, tp2=94, atr=0.5,
        confidence=0.8, score=10, status='EXPIRED', expires_at=NOW,
        meta={'skip_reason': 'vol_pause', 'btc_vol30_pct': 96.0})
    body = APIClient().get('/api/daytrade/scan-health/').json()['vol_pause']
    assert body['enabled'] is True and body['max_pct'] == 55.0
    assert body['paused'] is True and body['btc_vol30_pct'] > 55
    assert body['source'] == 'btc_daily_closes'
    assert body['skipped_30d']['count'] == 1
    assert body['backtest']['pnl_with'] == 8931


@pytest.mark.django_db
def test_scan_health_falls_back_to_last_signal_reading(memory_caches):
    from rest_framework.test import APIClient
    from signals.models.daytrade import DayTradeSignal
    DayTradeSignal.objects.create(
        symbol='ETHUSDT', direction='LONG', entry_timeframe='15m', trend_timeframe='1h',
        candle_open_time=NOW, entry=100, stop_loss=97.5, tp1=106, tp2=106, atr=0.5,
        confidence=0.8, score=10, status='ACTIVE', expires_at=NOW,
        meta={'btc_vol30_pct': 40.0})
    body = APIClient().get('/api/daytrade/scan-health/').json()['vol_pause']
    assert body['btc_vol30_pct'] == 40.0 and body['source'] == 'last_signal'
    assert body['paused'] is False
