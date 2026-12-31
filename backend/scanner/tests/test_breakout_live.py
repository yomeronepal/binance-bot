"""Tests for live Binance execution of breakout-retest fills."""
from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from unittest import mock

import pandas as pd
import pytest
from django.core.cache import cache
from django.utils import timezone

from scanner.tasks import breakout_live as live
from scanner.tasks import breakout_retest_scanner as bscanner
from scanner.tasks import daytrade_live_recovery as recovery
from scanner.tasks import golden_window_trader as gw
from signals.models.breakout_retest import BreakoutRetestConfig
from signals.models.futures import FuturesTrade, FuturesTradingSettings
from signals.services.futures_trader import OrphanedPositionError

T0 = datetime(2026, 12, 21, 3, 45, tzinfo=dt_timezone.utc)
FILLED = {'order_id': 11, 'sl_order_id': 12, 'tp_order_id': 13, 'quantity': Decimal('1.5'),
          'entry_price': Decimal('98.9'), 'warnings': []}


@pytest.fixture(autouse=True)
def clear_cache():
    """Isolate the local-memory cache between tests."""
    cache.clear()
    yield
    cache.clear()


def live_settings(**fields):
    """Futures settings with breakout live trading switched on."""
    settings = FuturesTradingSettings.get_settings()
    values = {'is_enabled': True, 'breakout_live_enabled': True, **fields}
    for key, value in values.items():
        setattr(settings, key, value)
    settings.save()
    return settings


def short_bar(when):
    """A 1m bar that triggers the short entry stop at 99."""
    return {'t': when, 'open': 99.2, 'high': 99.3, 'low': 98.9, 'close': 99.0}


def paper_fill(when=None):
    """A BTC short setup filled by the monitor at ``when``."""
    when = when or timezone.now().replace(second=0, microsecond=0)
    config = BreakoutRetestConfig.get_active()
    order = {'side': -1, 'start': pd.Timestamp(when), 'trigger': 99.0, 'stop': 101.0, 'atr': 1.0,
             'breakout_time': pd.Timestamp(when) - pd.Timedelta(minutes=45), 'level': 99.5}
    setup, _created = bscanner.record_setup('BTCUSDT', order, config)
    return bscanner.process_setup(setup, [short_bar(when)], config)


def live_row(symbol='ETHUSDT', status='OPEN', note=live.LIVE_NOTE, **fields):
    """A FuturesTrade row as the live executor writes it."""
    return FuturesTrade.objects.create(
        signal=None, symbol=symbol, direction='SHORT', leverage=5, quantity=Decimal('1'),
        entry_price=Decimal('100'), entry_time=timezone.now(), stop_loss=Decimal('103'),
        take_profit=Decimal('94'), position_size_usdt=Decimal('20'), status=status,
        error_message=note, **fields)


@pytest.mark.django_db
def test_switches_are_off_by_default():
    paper = paper_fill()
    settings = FuturesTradingSettings.get_settings()
    assert settings.breakout_live_enabled is False
    assert live._gate_reason(paper, settings, timezone.now()) == 'futures_master_disabled'
    settings.is_enabled = True
    assert live._gate_reason(paper, settings, timezone.now()) == 'breakout_live_disabled'


@pytest.mark.django_db
def test_gates_pass_then_block():
    paper = paper_fill()
    settings = live_settings(breakout_max_live_trades=2, max_concurrent_trades=4)
    now = paper.entry_time + timedelta(minutes=1)
    assert live._gate_reason(paper, settings, now) == ''
    assert live._gate_reason(paper, settings, paper.entry_time + timedelta(minutes=4)) == 'stale_fill'
    live_row('BTCUSDT', status='PENDING')
    assert live._gate_reason(paper, settings, now) == 'existing_position'


@pytest.mark.django_db
def test_strategy_cap_counts_only_breakout_rows():
    paper = paper_fill()
    settings = live_settings(breakout_max_live_trades=1, max_concurrent_trades=4)
    now = paper.entry_time + timedelta(minutes=1)
    live_row('SOLUSDT', note='Day-trade live entry (in-session)')
    assert live._gate_reason(paper, settings, now) == ''
    live_row('ETHUSDT')
    assert live._gate_reason(paper, settings, now) == 'strategy_cap'


@pytest.mark.parametrize('direction,price,ok', [
    ('LONG', 100.4, True), ('LONG', 100.6, False), ('LONG', 96.9, False), ('LONG', 106, False),
    ('SHORT', 99.6, True), ('SHORT', 99.4, False), ('SHORT', 103.1, False), ('SHORT', 94, False),
])
def test_price_guard(direction, price, ok):
    stop, target = (97, 106) if direction == 'LONG' else (103, 94)
    if ok:
        live.price_guard(direction, 100, stop, target, price)
    else:
        with pytest.raises(live.PriceMovedError):
            live.price_guard(direction, 100, stop, target, price)


@pytest.mark.django_db(transaction=True)
def test_fill_opens_live_trade_once():
    paper = paper_fill()
    live_settings(leverage=5)

    async def submit(trade, entry):
        return FILLED

    with mock.patch.object(live, '_submit', submit):
        trade = live.maybe_execute_live_breakout(paper)
        again = live.maybe_execute_live_breakout(paper)
    paper.refresh_from_db()
    assert trade.status == 'OPEN' and trade.leverage == 5 and paper.live_trade_id == trade.id
    assert trade.stop_loss == paper.stop_loss and trade.take_profit == paper.take_profit
    assert trade.error_message == live.LIVE_NOTE and live.is_breakout_live(trade)
    assert again is None and FuturesTrade.objects.count() == 1


@pytest.mark.django_db(transaction=True)
def test_moved_price_cancels_without_order():
    paper = paper_fill()
    live_settings()

    async def submit(trade, entry):
        raise live.PriceMovedError('price 99.9 is outside stop')

    with mock.patch.object(live, '_submit', submit):
        assert live.maybe_execute_live_breakout(paper) is None
    row = FuturesTrade.objects.get()
    assert row.status == 'CANCELLED' and row.error_message.startswith(f'{live.LIVE_NOTE} | no position')


@pytest.mark.django_db
def test_orphan_is_failed_and_alerted():
    trade = live_row(status='PENDING', note=live.PENDING_NOTE)
    orphan = OrphanedPositionError('ETHUSDT', 'SHORT', Decimal('2'), Decimal('100'), 'SL rejected')
    with mock.patch('scanner.tasks.daytrade_live.alert_operator') as alert:
        live.record_outcome(trade, None, orphan)
    trade.refresh_from_db()
    assert trade.status == 'FAILED' and 'ORPHANED' in trade.error_message
    alert.assert_called_once()


@pytest.mark.django_db
def test_missing_stop_is_flagged():
    trade = live_row(status='PENDING', note=live.PENDING_NOTE)
    live.record_outcome(trade, {**FILLED, 'sl_order_id': None}, None)
    trade.refresh_from_db()
    assert trade.status == 'OPEN' and 'no SL order' in trade.error_message


@pytest.mark.django_db
def test_time_stop_closes_live_position():
    paper = paper_fill()
    trade = live_row('BTCUSDT')
    paper.live_trade_id = trade.id
    with mock.patch.object(gw, '_close_futures_position', return_value=Decimal('101')):
        assert live.close_live_on_time_stop(paper) is True
    trade.refresh_from_db()
    assert trade.status == 'CLOSED_MANUAL' and trade.error_message.startswith(live.LIVE_NOTE)


@pytest.mark.django_db
def test_failed_time_stop_close_alerts():
    paper = paper_fill()
    paper.live_trade_id = live_row('BTCUSDT').id
    with mock.patch.object(gw, '_close_futures_position', return_value=None), \
            mock.patch('scanner.tasks.daytrade_live.alert_operator') as alert:
        assert live.close_live_on_time_stop(paper) is False
    alert.assert_called_once()


@pytest.mark.django_db
def test_monitor_sends_fresh_fills_live():
    config = BreakoutRetestConfig.get_active()
    when = timezone.now().replace(second=0, microsecond=0)
    order = {'side': -1, 'start': pd.Timestamp(when), 'trigger': 99.0, 'stop': 101.0, 'atr': 1.0,
             'breakout_time': pd.Timestamp(when) - pd.Timedelta(minutes=45), 'level': 99.5}
    bscanner.record_setup('BTCUSDT', order, config)
    with mock.patch.object(bscanner, 'minute_bars', return_value=[short_bar(when)]), \
            mock.patch.object(live, 'maybe_execute_live_breakout') as execute:
        assert bscanner.monitor_symbol('BTCUSDT', config, when + timedelta(minutes=1)) == (1, 0)
    execute.assert_called_once()


@pytest.mark.django_db
def test_recovery_handles_breakout_claims():
    trade = live_row(status='PENDING', note=live.PENDING_NOTE)
    FuturesTrade.objects.filter(pk=trade.pk).update(entry_time=timezone.now() - timedelta(minutes=20))
    assert list(recovery.stale_pending_trades()) == [FuturesTrade.objects.get(pk=trade.pk)]
    recovery.cancel_claim(trade, 'worker stopped')
    assert trade.error_message.startswith(f'{live.LIVE_NOTE} | no position')


@pytest.mark.django_db
def test_opposite_exit_ignores_breakout_trades():
    settings = live_settings(opposite_exit_enabled=True)
    trade = live_row('BTCUSDT')
    with mock.patch.object(gw, '_has_opposite_daytrade_signal') as check:
        assert gw.check_and_execute_opposite_exit(trade, Decimal('-5'), settings) is None
    check.assert_not_called()
