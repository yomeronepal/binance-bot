"""DB tests: overlay meta on persisted signals and the health endpoint."""
from datetime import datetime, timezone

import pytest
from django.core.cache.backends.locmem import LocMemCache
from rest_framework.test import APIClient

from scanner.strategies.daytrade_signal_engine import DayTradeSignalConfig, DayTradeSignalEngine
from scanner.tasks import daytrade_scan_health as health

pytestmark = pytest.mark.django_db


def _result(symbol='SOLUSDT', direction='SHORT', minute=0):
    """An evaluate() result as the engine would produce it."""
    return {
        'symbol': symbol, 'direction': direction, 'entry': 100.0, 'stop_loss': 102.5,
        'tp1': 94.0, 'tp2': 94.0, 'atr': 0.5, 'confidence': 0.8, 'score': 9.0,
        'candle_open_time': datetime(2026, 12, 23, 10, minute, tzinfo=timezone.utc),
        'conditions': {'trend': True},
    }


def _engine(meta):
    """Engine whose annotate hook returns fixed meta."""
    engine = DayTradeSignalEngine(DayTradeSignalConfig())
    engine.annotate = lambda symbol, direction: meta
    return engine


def test_tag_only_signal_stays_active_with_meta():
    signal = _engine({'funding_rule': 'skip', 'funding_3d_pct': -0.004, 'vol_size_mult': 0.8})._persist(_result())
    assert signal.status == 'ACTIVE'
    assert signal.meta['funding_rule'] == 'skip'
    assert signal.meta['vol_size_mult'] == 0.8
    assert signal.meta['conditions'] == {'trend': True}


def test_enforced_skip_is_stored_expired_and_not_returned():
    from signals.models.daytrade import DayTradeSignal
    engine = _engine({'funding_rule': 'skip', 'skip_reason': 'funding_filter'})
    assert engine._persist(_result()) is None
    stored = DayTradeSignal.objects.get(symbol='SOLUSDT')
    assert stored.status == 'EXPIRED'
    assert stored.meta['skip_reason'] == 'funding_filter'


def test_expired_skip_does_not_block_the_next_signal():
    _engine({'skip_reason': 'funding_filter'})._persist(_result(minute=0))
    signal = _engine({'funding_rule': 'pass'})._persist(_result(minute=15))
    assert signal is not None and signal.status == 'ACTIVE'


def test_failing_hook_still_saves_signal():
    engine = DayTradeSignalEngine(DayTradeSignalConfig())

    def broken(symbol, direction):
        """Hook that always fails."""
        raise RuntimeError('boom')
    engine.annotate = broken
    signal = engine._persist(_result())
    assert signal.status == 'ACTIVE'
    assert 'funding_rule' not in signal.meta


def test_scan_health_endpoint_shape(monkeypatch):
    memory = LocMemCache('scan-health-endpoint', {})
    memory.clear()
    monkeypatch.setattr(health, 'cache', memory)
    response = APIClient().get('/api/daytrade/scan-health/?hours=6')
    assert response.status_code == 200
    body = response.json()
    assert body['scan']['window_hours'] == 6
    assert body['scan']['status'] == 'stale'
    assert set(body['funding']) == {'pass', 'skip', 'unknown'}
    assert body['vol_size']['trades'] == 0
