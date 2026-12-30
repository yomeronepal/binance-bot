"""Tests for the breakout-retest paper engine."""
from datetime import timedelta
from decimal import Decimal

import numpy as np
import pandas as pd
import pytest

from scanner.strategies.breakout_retest_engine import (
    BreakoutParams,
    breakout_side,
    exit_on_bar,
    find_setups,
    latest_setups,
    retest,
    stop_fill_price,
    trend_frame,
    widen_stop,
)
from scanner.tasks import breakout_retest_scanner as scanner
from signals.models.breakout_retest import (
    BreakoutRetestConfig,
    BreakoutRetestPaperTrade,
    BreakoutRetestSetup,
)

PARAMS = BreakoutParams()
T0 = pd.Timestamp('2026-12-01 00:00')


def row(i, o, h, l, c, volume=100.0, trend=1, btc=1.0):
    """One prepared 15m bar with a flat 100-101 prior range.

    Args:
        i: Bar number (sets the close time).
        o, h, l, c: Prices.
        volume: Bar volume (average is 100).
        trend: 1h trend state.
        btc: BTC regime.

    Returns:
        Bar dict.
    """
    return {'open': o, 'high': h, 'low': l, 'close': c, 'volume': volume,
            'vavg': 100.0, 'hh': 101.0, 'll': 99.0, 'atr': 1.0,
            'trend': trend, 'btc': btc, 'ct': T0 + pd.Timedelta(minutes=15 * (i + 1))}


def long_setup_rows():
    """Flat bars, a volume breakout above 101, a retest and a green confirm.

    Returns:
        List of bar dicts.
    """
    flat = [row(i, 100.5, 100.9, 100.1, 100.5) for i in range(3)]
    breakout = row(3, 100.8, 102.0, 100.7, 101.8, volume=250)
    pullback = row(4, 101.8, 101.9, 101.05, 101.2)
    confirm = row(5, 101.2, 101.7, 101.1, 101.6)
    return flat + [breakout, pullback, confirm]


def test_trend_frame_states():
    """Rising closes give +1, falling closes give -1."""
    idx = pd.date_range('2026-01-01', periods=400, freq='h')
    up = trend_frame(pd.DataFrame({'close': np.linspace(100, 200, 400)}, index=idx))
    down = trend_frame(pd.DataFrame({'close': np.linspace(200, 100, 400)}, index=idx))
    assert up['trend'].iloc[-1] == 1 and down['trend'].iloc[-1] == -1
    assert up['ct'].iloc[0] == idx[0] + pd.Timedelta(hours=1)


def test_breakout_needs_volume_trend_and_btc():
    """A close above the range counts only with volume, trend and BTC."""
    bar = row(0, 100.8, 102, 100.7, 101.8, volume=250)
    assert breakout_side(bar, PARAMS) == 1
    assert breakout_side(dict(bar, volume=90), PARAMS) == 0
    assert breakout_side(dict(bar, trend=0), PARAMS) == 0
    assert breakout_side(dict(bar, btc=-1.0), PARAMS) == 0
    assert breakout_side(dict(bar, btc=np.nan), PARAMS) == 1


def test_shorts_ignore_btc_gate():
    """A downside breakout trades even when BTC is below its average."""
    bar = row(0, 99.2, 99.3, 98.0, 98.2, volume=250, trend=-1, btc=-1.0)
    assert breakout_side(bar, PARAMS) == -1


def test_long_setup_order_prices():
    """The confirm bar sets the trigger; the stop sits past the retest low."""
    setups = find_setups(pd.DataFrame(long_setup_rows()), PARAMS)
    assert len(setups) == 1
    order = setups[0]
    assert order['side'] == 1 and order['trigger'] == 101.7 and order['level'] == 101.0
    assert order['stop'] == pytest.approx(101.05 - 0.2)
    assert order['start'] == long_setup_rows()[-1]['ct']


def test_latest_setups_only_on_last_bar():
    """A setup confirmed earlier is not returned once newer bars close."""
    rows = long_setup_rows()
    assert len(latest_setups(pd.DataFrame(rows), PARAMS)) == 1
    later = rows + [row(6, 101.6, 101.8, 101.4, 101.7)]
    assert latest_setups(pd.DataFrame(later), PARAMS) == []


def test_retest_fails_on_close_back_through_level():
    """A close 0.5 ATR below the level cancels the long setup."""
    rows = long_setup_rows()[:4] + [row(4, 101.0, 101.1, 100.2, 100.4)]
    order, last = retest(rows, 3, 1, 101.0, PARAMS)
    assert order is None and last == 4


def test_retest_rejects_extended_trigger():
    """A confirm candle more than 1 ATR above the level is not traded."""
    rows = long_setup_rows()[:5] + [row(5, 101.2, 102.2, 101.1, 101.9)]
    order, _last = retest(rows, 3, 1, 101.0, PARAMS)
    assert order is None


def test_stop_fill_price_gaps_and_misses():
    """Stops fill at the trigger, or at the open when it gaps through."""
    assert stop_fill_price(1, 101.7, {'open': 101.5, 'high': 101.8, 'low': 101.4}) == 101.7
    assert stop_fill_price(1, 101.7, {'open': 101.9, 'high': 102.0, 'low': 101.8}) == 101.9
    assert stop_fill_price(1, 101.7, {'open': 101.5, 'high': 101.6, 'low': 101.4}) is None
    assert stop_fill_price(-1, 98.0, {'open': 98.5, 'high': 98.6, 'low': 97.9}) == 98.0


def test_widen_stop_keeps_the_wider_stop():
    """The stop is at least 3% from entry, wider structure stops stay."""
    assert widen_stop(1, 100.0, 99.0, 3.0) == pytest.approx(97.0)
    assert widen_stop(1, 100.0, 95.0, 3.0) == 95.0
    assert widen_stop(-1, 100.0, 101.0, 3.0) == pytest.approx(103.0)


def test_exit_on_bar_rules():
    """Stop wins a tie, gaps fill at the open, no target on the fill bar."""
    both = {'open': 100, 'high': 107, 'low': 96}
    assert exit_on_bar(1, 97, 106, both, True) == (97, 'SL')
    assert exit_on_bar(1, 97, 106, {'open': 95, 'high': 96, 'low': 94}, True) == (95, 'SL')
    assert exit_on_bar(1, 97, 106, {'open': 100, 'high': 107, 'low': 99}, False) is None
    assert exit_on_bar(1, 97, 106, {'open': 100, 'high': 107, 'low': 99}, True) == (106, 'TP')
    assert exit_on_bar(-1, 103, 94, {'open': 100, 'high': 101, 'low': 93}, True) == (94, 'TP')


@pytest.fixture
def config(db):
    """Enabled config with default rules."""
    cfg = BreakoutRetestConfig.get_active()
    cfg.enabled = True
    cfg.save()
    return cfg


def order_dict(start=T0):
    """A long stop order as produced by the engine.

    Args:
        start: Confirmation bar close time.

    Returns:
        Order dict.
    """
    return {'side': 1, 'start': start, 'trigger': 100.0, 'stop': 99.0,
            'atr': 1.0, 'breakout_time': start - pd.Timedelta(minutes=30), 'level': 99.5}


def bar(minute, o, h, l, c):
    """A 1m bar starting ``minute`` minutes after T0.

    Args:
        minute: Offset in minutes.
        o, h, l, c: Prices.

    Returns:
        Bar dict with an aware open time.
    """
    return {'t': scanner.aware(T0 + pd.Timedelta(minutes=minute)),
            'open': o, 'high': h, 'low': l, 'close': c}


def test_record_setup_is_pending_once(config):
    """A setup is stored once per breakout; reruns do not duplicate it."""
    setup, created = scanner.record_setup('SOLUSDT', order_dict(), config)
    assert created and setup.status == 'PENDING'
    assert setup.valid_until - setup.confirm_time == timedelta(hours=1)
    _again, created_again = scanner.record_setup('SOLUSDT', order_dict(), config)
    assert not created_again and BreakoutRetestSetup.objects.count() == 1


def test_record_setup_skipped_while_pending(config):
    """A second setup on a symbol with a pending order is skipped."""
    scanner.record_setup('SOLUSDT', order_dict(), config)
    later = order_dict(T0 + pd.Timedelta(hours=2))
    setup, _created = scanner.record_setup('SOLUSDT', later, config)
    assert setup.status == 'SKIPPED' and setup.skip_reason == 'pending_exists'


def test_fill_sizes_risk_and_widens_stop(config):
    """A trigger fills with slippage, a 3% stop, 2R target, $100 x 10x."""
    setup, _created = scanner.record_setup('SOLUSDT', order_dict(), config)
    bars = [bar(0, 99.5, 99.8, 99.4, 99.6), bar(1, 99.9, 100.2, 99.8, 100.1)]
    trade = scanner.process_setup(setup, bars, config)
    entry = Decimal('100.0') * Decimal('1.0002')
    assert trade.entry_price == entry
    assert trade.stop_loss == pytest.approx(entry * Decimal('0.97'), rel=Decimal('1e-9'))
    assert trade.take_profit == pytest.approx(entry + 2 * (entry - trade.stop_loss), rel=Decimal('1e-9'))
    assert trade.risk_amount == Decimal('30.00')
    assert trade.position_size == Decimal('100.00') and trade.notional == Decimal('1000.00')
    setup.refresh_from_db()
    assert setup.status == 'FILLED'


def test_setup_expires_after_entry_window(config):
    """No trigger within four 15m bars expires the order."""
    setup, _created = scanner.record_setup('SOLUSDT', order_dict(), config)
    bars = [bar(m, 99.5, 99.8, 99.4, 99.6) for m in range(0, 61)]
    assert scanner.process_setup(setup, bars, config) is None
    setup.refresh_from_db()
    assert setup.status == 'EXPIRED'


def open_long(config):
    """Fill a long at the first bar and return the trade.

    Args:
        config: Config fixture.

    Returns:
        Open trade.
    """
    setup, _created = scanner.record_setup('SOLUSDT', order_dict(), config)
    return scanner.process_setup(setup, [bar(0, 100.0, 100.1, 99.9, 100.0)], config)


def test_target_closes_with_maker_fee(config):
    """A later bar through the target closes at the target, net of costs."""
    trade = open_long(config)
    target = float(trade.take_profit)
    assert scanner.process_trade(trade, [bar(0, 100, 100, 100, 100), bar(30, 105, target + 1, 104, 106)], config)
    trade.refresh_from_db()
    assert trade.status == 'CLOSED_TP' and trade.exit_price == trade.take_profit
    expected_fees = trade.notional * config.taker_fee + trade.quantity * trade.exit_price * config.maker_fee
    assert trade.fees_paid == pytest.approx(expected_fees, abs=Decimal('1e-7'))
    assert 1.8 < float(trade.r_multiple) < 2.0


def test_stop_closes_at_about_minus_one_r(config):
    """A stop hit loses a little more than 1R after costs."""
    trade = open_long(config)
    stop = float(trade.stop_loss)
    scanner.process_trade(trade, [bar(5, 99, 99.5, stop - 0.5, 97)], config)
    trade.refresh_from_db()
    assert trade.status == 'CLOSED_SL'
    assert -1.1 < float(trade.r_multiple) < -1.0


def test_time_exit_after_max_hold(config):
    """A trade still open after 5 days closes at that bar's close."""
    trade = open_long(config)
    quiet = bar(5 * 24 * 60, 100.2, 100.3, 100.1, 100.25)
    scanner.process_trade(trade, [quiet], config)
    trade.refresh_from_db()
    assert trade.status == 'CLOSED_TIME'


def test_daily_stop_after_three_losses(config):
    """Three losses in a row today block new fills."""
    now = scanner.aware(T0 + pd.Timedelta(hours=20))
    for i in range(3):
        trade = open_long(config)
        trade.status, trade.r_multiple = 'CLOSED_SL', Decimal('-1.02')
        trade.exit_time = now - timedelta(hours=3 - i)
        trade.save()
        BreakoutRetestSetup.objects.all().delete()
    assert scanner.daily_stop_hit(config, now)


def test_disabled_config_does_nothing(db):
    """The scan is a no-op while the switch is off."""
    assert scanner.run_scan() == {'skipped': 'disabled'}
    assert BreakoutRetestPaperTrade.objects.count() == 0


def test_open_positions_card_fields(monkeypatch):
    """Open positions carry futures tag, move and P/L percent."""
    from signals.views import breakout_retest as views
    monkeypatch.setattr(
        views, '_live_prices', lambda symbols: {'BTCUSDT': Decimal('44784.2')},
    )
    position = {
        'id': 1, 'symbol': 'BTCUSDT', 'direction': 'SHORT',
        'entry_price': '45537.59', 'quantity': '0.0366',
        'position_size': '166.67',
    }
    positions, total = views._attach_live_pnl([position])
    out = positions[0]
    assert out['market_type'] == 'FUTURES'
    assert round(float(total), 2) == 27.57
    assert round(out['unrealized_pnl_pct'], 1) == 16.5
    assert out['profit_loss_percentage'] == out['unrealized_pnl_pct']
    assert round(out['price_change_pct'], 2) == -1.65
