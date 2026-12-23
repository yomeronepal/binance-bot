"""Breakout-retest funding and volatility tags, and the shared inputs."""
import asyncio
from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest
from django.core.cache.backends.locmem import LocMemCache
from rest_framework.test import APIClient

from scanner.services import overlay_inputs
from scanner.tasks import breakout_retest_scanner as scanner
from signals.models.breakout_retest import BreakoutRetestConfig, BreakoutRetestPaperTrade, BreakoutRetestSetup

T0 = pd.Timestamp('2026-12-01 00:00')
NOW = datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc)
SKIP_TAGS = {'funding_rule': 'skip', 'funding_enforced': True, 'skip_reason': 'funding_filter'}


@pytest.fixture
def config(db):
    """Enabled config with default rules."""
    cfg = BreakoutRetestConfig.get_active()
    cfg.enabled = True
    cfg.save()
    return cfg


@pytest.fixture
def memory_cache(monkeypatch):
    """Keep overlay inputs out of the shared Redis cache."""
    memory = LocMemCache('overlay-inputs-test', {})
    memory.clear()
    monkeypatch.setattr(overlay_inputs, 'cache', memory)
    return memory


def order_dict(start=T0, side=-1):
    """A stop order as produced by the engine."""
    return {'side': side, 'start': start, 'trigger': 100.0, 'stop': 101.0,
            'atr': 1.0, 'breakout_time': start - pd.Timedelta(minutes=30), 'level': 100.5}


def inputs(rate):
    """Overlay inputs with one recent funding event for SOLUSDT."""
    event = {'fundingTime': (NOW - timedelta(hours=8)).timestamp() * 1000, 'fundingRate': str(rate)}
    return {'btc_closes': [], 'funding': {'SOLUSDT': [event]}}


def test_tag_only_setup_stays_pending_with_meta(config):
    tags = scanner.overlay_tags('SOLUSDT', 'SHORT', inputs(-0.0001), config, NOW)
    assert tags['funding_rule'] == 'skip' and 'skip_reason' not in tags
    setup, _created = scanner.record_setup('SOLUSDT', order_dict(), config, tags)
    assert setup.status == 'PENDING'
    assert setup.meta['funding_rule'] == 'skip'


def test_enforced_filter_skips_setup(config):
    config.funding_filter_enabled = True
    tags = scanner.overlay_tags('SOLUSDT', 'SHORT', inputs(-0.0001), config, NOW)
    setup, _created = scanner.record_setup('SOLUSDT', order_dict(), config, tags)
    assert setup.status == 'SKIPPED' and setup.skip_reason == 'funding_filter'


def test_enforced_filter_passes_long_with_negative_funding(config):
    config.funding_filter_enabled = True
    tags = scanner.overlay_tags('SOLUSDT', 'LONG', inputs(-0.0001), config, NOW)
    setup, _created = scanner.record_setup('SOLUSDT', order_dict(side=1), config, tags)
    assert setup.status == 'PENDING' and setup.meta['funding_rule'] == 'pass'


def test_existing_skip_reason_wins(config):
    scanner.record_setup('SOLUSDT', order_dict(), config)
    later = order_dict(T0 + pd.Timedelta(hours=2))
    setup, _created = scanner.record_setup('SOLUSDT', later, config, SKIP_TAGS)
    assert setup.skip_reason == 'pending_exists'


def test_bad_inputs_give_empty_tags(config):
    assert scanner.overlay_tags('SOLUSDT', 'LONG', {}, config, NOW) == {}
    setup, _created = scanner.record_setup('SOLUSDT', order_dict(), config, {})
    assert setup.status == 'PENDING' and setup.meta == {}


class FakeClient:
    """Counts calls and returns fixed klines and funding rows."""

    def __init__(self):
        self.calls = 0

    async def get_klines(self, symbol, interval, limit):
        """Three daily klines; the last one is still forming."""
        self.calls += 1
        return [[0, 0, 0, 0, str(close)] for close in (100, 101, 102)]

    async def get_funding_history(self, symbol, limit):
        """One funding row."""
        self.calls += 1
        return [{'fundingTime': 0, 'fundingRate': '0.0001'}]


def test_inputs_drop_forming_candle_and_cache(memory_cache):
    client = FakeClient()
    assert asyncio.run(overlay_inputs.btc_daily_closes(client)) == [100.0, 101.0]
    asyncio.run(overlay_inputs.btc_daily_closes(client))
    funding = asyncio.run(overlay_inputs.funding_events(client, ['SOLUSDT', 'ETHUSDT']))
    asyncio.run(overlay_inputs.funding_events(client, ['SOLUSDT']))
    assert set(funding) == {'SOLUSDT', 'ETHUSDT'}
    assert client.calls == 3


def test_failed_fetch_is_not_cached(memory_cache):
    class Broken(FakeClient):
        """Client whose kline call fails."""

        async def get_klines(self, symbol, interval, limit):
            """Always fail."""
            raise RuntimeError('down')
    assert asyncio.run(overlay_inputs.btc_daily_closes(Broken())) == []
    assert memory_cache.get(overlay_inputs.BTC_CLOSES_KEY) is None


def test_overlay_stats_endpoint(config):
    setup, _created = scanner.record_setup('SOLUSDT', order_dict(), config,
                                           {'funding_rule': 'skip', 'vol_size_mult': 0.5})
    BreakoutRetestPaperTrade.objects.create(
        setup=setup, symbol='SOLUSDT', direction='SHORT', entry_price=100, stop_loss=103,
        take_profit=94, stop_pct=3, quantity=1, notional=100, position_size=10, risk_amount=3,
        entry_time=NOW, checked_until=NOW, status='CLOSED_SL', profit_loss=-3,
    )
    body = APIClient().get('/api/breakout-retest/overlay-stats/').json()
    assert body['funding']['skip'] == {'trades': 1, 'wins': 0, 'win_rate': 0.0, 'pnl': -3.0}
    assert body['vol_size'] == {'trades': 1, 'pnl': -3.0, 'sized_pnl': -1.5}
    assert BreakoutRetestSetup.objects.count() == 1
