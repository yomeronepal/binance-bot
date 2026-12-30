"""Tests for the daily stock FVG paper engine."""
from datetime import date, datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

import numpy as np
import pandas as pd
import pytest

from scanner.strategies.stock_fvg_engine import (
    above_trend,
    breakeven_due,
    exit_on_bar,
    fvg_signal,
    limit_fill_price,
    limit_level,
    rank_signals,
    sessions_after,
    stop_for,
    target_for,
    wilder_atr,
)
from scanner.tasks import stock_fvg_scanner as scanner
from signals.models.stock_fvg import StockFvgConfig, StockFvgOrder, StockFvgPaperTrade

RULES = SimpleNamespace(min_gap_atr=0.25, trend_sma_days=200, entry_level='BOTTOM',
                        stop_mode='PCT', stop_pct=2.5, stop_atr=0.75)
T0 = datetime(2026, 12, 14, 15, 0, tzinfo=dt_timezone.utc)


def daily_bars(closes, end=date(2026, 12, 11)):
    """Daily bars with a 1% range above and below each close."""
    closes = np.asarray(closes, dtype=float)
    index = pd.bdate_range(end=end, periods=len(closes))
    return pd.DataFrame({'close': closes, 'high': closes * 1.01, 'low': closes * 0.99}, index=index)


def gap_bars():
    """A steady uptrend that ends with two 2% up days (a bullish gap)."""
    closes = list(np.linspace(100, 200, 250))
    closes += [closes[-1] * 1.02, closes[-1] * 1.02 * 1.02]
    return daily_bars(closes)


def bar(t, o, h, l, c):
    """One 1m bar dict."""
    return {'t': t, 'open': o, 'high': h, 'low': l, 'close': c}


def test_wilder_atr_matches_constant_range():
    bars = daily_bars([100.0] * 50)
    assert wilder_atr(bars).iloc[-1] == pytest.approx(2.0)


def test_above_trend_needs_enough_history():
    closes = pd.Series(np.linspace(1, 10, 10))
    assert above_trend(closes, 5)
    assert not above_trend(closes, 20)
    assert above_trend(closes, 0)


def test_fvg_signal_fires_on_gap_in_uptrend():
    bars = gap_bars()
    sig = fvg_signal(bars, RULES)
    assert sig is not None
    assert sig['gap_low'] == pytest.approx(bars['high'].iloc[-3])
    assert sig['gap_high'] == pytest.approx(bars['low'].iloc[-1])
    assert sig['limit'] == pytest.approx(sig['gap_low'])
    assert sig['gap_atr'] > 0.25
    assert sig['date'] == bars.index[-1].date()


def test_fvg_signal_none_without_gap():
    assert fvg_signal(daily_bars(np.linspace(100, 200, 260)), RULES) is None


def test_fvg_signal_none_below_trend():
    closes = list(np.linspace(300, 150, 250))
    closes += [closes[-1] * 1.02, closes[-1] * 1.02 * 1.02]
    assert fvg_signal(daily_bars(closes), RULES) is None


def test_fvg_signal_none_when_gap_too_small():
    rules = SimpleNamespace(**{**vars(RULES), 'min_gap_atr': 50.0})
    assert fvg_signal(gap_bars(), rules) is None


def test_limit_level_options():
    assert limit_level(10, 12, 'BOTTOM') == 10
    assert limit_level(10, 12, 'MID') == 11
    assert limit_level(10, 12, 'TOP') == 12


def test_stop_and_target():
    assert stop_for(100, 4, RULES) == pytest.approx(97.5)
    atr_rules = SimpleNamespace(**{**vars(RULES), 'stop_mode': 'ATR'})
    assert stop_for(100, 4, atr_rules) == pytest.approx(97.0)
    assert target_for(100, 97.5, 2.0) == pytest.approx(105.0)


def test_breakeven_due():
    assert breakeven_due(100, 97.5, 102.5, 1.0)
    assert not breakeven_due(100, 97.5, 102.4, 1.0)
    assert not breakeven_due(100, 97.5, 110, 0)
    assert not breakeven_due(100, 97.5, None, 1.0)


def test_limit_fill_price():
    assert limit_fill_price(100, bar(T0, 99, 101, 98, 100)) == 99
    assert limit_fill_price(100, bar(T0, 101, 102, 100, 101)) == 100
    assert limit_fill_price(100, bar(T0, 101, 102, 100.5, 101)) is None


def test_exit_on_bar_rules():
    assert exit_on_bar(97.5, 105, bar(T0, 97, 98, 96, 97)) == (97, 'SL')
    assert exit_on_bar(97.5, 105, bar(T0, 100, 106, 97, 104)) == (97.5, 'SL')
    assert exit_on_bar(97.5, 105, bar(T0, 100, 106, 99, 104)) == (105, 'TP')
    assert exit_on_bar(97.5, 105, bar(T0, 106, 107, 105, 106)) == (106, 'TP')
    assert exit_on_bar(97.5, 105, bar(T0, 100, 106, 99, 104), allow_target=False) is None


def test_sessions_after_and_ranking():
    dates = pd.bdate_range('2026-12-01', '2026-12-11')
    assert sessions_after(dates, date(2026, 12, 8)) == 3
    ranked = rank_signals([('A', {'gap_atr': 0.5}), ('B', {'gap_atr': 1.5})])
    assert [t for t, _s in ranked] == ['B', 'A']


def test_equity_perps_filters_and_aliases():
    info = {'symbols': [
        {'symbol': 'NVDAUSDT', 'baseAsset': 'NVDA', 'quoteAsset': 'USDT', 'status': 'TRADING',
         'contractType': 'TRADIFI_PERPETUAL', 'underlyingType': 'EQUITY'},
        {'symbol': 'BRKBUSDT', 'baseAsset': 'BRKB', 'quoteAsset': 'USDT', 'status': 'TRADING',
         'contractType': 'TRADIFI_PERPETUAL', 'underlyingType': 'EQUITY'},
        {'symbol': 'BTCUSDT', 'baseAsset': 'BTC', 'quoteAsset': 'USDT', 'status': 'TRADING',
         'contractType': 'PERPETUAL', 'underlyingType': 'COIN'},
        {'symbol': 'OLDUSDT', 'baseAsset': 'OLD', 'quoteAsset': 'USDT', 'status': 'SETTLING',
         'contractType': 'TRADIFI_PERPETUAL', 'underlyingType': 'EQUITY'},
    ]}
    assert scanner.equity_perps(info) == {'NVDA': 'NVDAUSDT', 'BRK-B': 'BRKBUSDT'}


@pytest.fixture
def config_a(db):
    """Variant A, enabled."""
    configs = {c.name: c for c in StockFvgConfig.ensure_variants()}
    config = configs['A']
    config.enabled = True
    config.save()
    return config


def make_order(config, ticker='NVDA', limit='100', atr='4', **extra):
    """A pending buy limit."""
    return StockFvgOrder.objects.create(
        config=config, ticker=ticker, symbol=f'{ticker}USDT', signal_date=extra.get('day', date(2026, 12, 11)),
        gap_low=Decimal(limit), gap_high=Decimal(limit) + 2, gap_atr=extra.get('gap_atr', 1.0),
        atr=Decimal(atr), limit_price=Decimal(limit), signal_close=Decimal(limit) + 3,
        checked_until=T0,
    )


@pytest.mark.django_db
def test_ensure_variants_defaults():
    configs = {c.name: c for c in StockFvgConfig.ensure_variants()}
    assert set(configs) == {'A', 'B'}
    assert configs['A'].stop_mode == 'PCT' and configs['A'].entry_level == 'BOTTOM'
    assert configs['A'].order_valid_days == 20 and configs['A'].rr == 2.0
    assert configs['B'].stop_mode == 'ATR' and configs['B'].rr == 3.0
    assert not configs['A'].enabled and not configs['B'].enabled


@pytest.mark.django_db
def test_new_orders_places_and_skips(config_a):
    bars_by = {'NVDA': gap_bars(), 'AMD': gap_bars()}
    universe = {'NVDA': 'NVDAUSDT', 'AMD': 'AMDUSDT'}
    make_order(config_a, ticker='AMD', day=date(2026, 12, 1))
    placed = scanner.new_orders(config_a, bars_by, universe, True, T0)
    assert placed == 1
    assert StockFvgOrder.objects.get(ticker='NVDA', status='PENDING').limit_price > 0
    assert StockFvgOrder.objects.get(ticker='AMD', signal_date=date(2026, 12, 11)).skip_reason == 'ticker_busy'


@pytest.mark.django_db
def test_new_orders_market_filter(config_a):
    placed = scanner.new_orders(config_a, {'NVDA': gap_bars()}, {'NVDA': 'NVDAUSDT'}, False, T0)
    assert placed == 0
    assert StockFvgOrder.objects.get(ticker='NVDA').skip_reason == 'market_filter'


@pytest.mark.django_db
def test_expire_orders_after_valid_sessions(config_a):
    order = make_order(config_a, day=date(2026, 11, 1))
    fresh = make_order(config_a, ticker='AMD', day=date(2026, 12, 10))
    bars = daily_bars(np.linspace(100, 110, 60))
    assert scanner.expire_orders(config_a, {'NVDA': bars, 'AMD': bars}) == 1
    order.refresh_from_db()
    fresh.refresh_from_db()
    assert order.status == 'EXPIRED' and fresh.status == 'PENDING'


@pytest.mark.django_db
def test_fill_sizes_with_fixed_margin(config_a):
    order = make_order(config_a)
    bars = [bar(T0, 101, 101.5, 100.5, 101), bar(T0 + timedelta(minutes=1), 100.6, 100.8, 99.8, 100.2)]
    trade = scanner.process_order(order, bars, config_a)
    assert trade is not None
    assert trade.entry_price == Decimal('100')
    assert trade.stop_loss == Decimal('97.5')
    assert trade.take_profit == Decimal('105.0')
    assert trade.risk_amount == Decimal('25.00')
    assert float(trade.quantity) == pytest.approx(10.0)
    assert trade.notional == Decimal('1000.00') and trade.position_size == Decimal('100.00')
    order.refresh_from_db()
    assert order.status == 'FILLED'


@pytest.mark.django_db
def test_fill_skipped_when_slots_full(config_a):
    config_a.max_positions = 1
    config_a.save()
    first = scanner.process_order(make_order(config_a), [bar(T0, 99, 100, 98, 99)], config_a)
    assert first is not None
    second = make_order(config_a, ticker='AMD')
    assert scanner.process_order(second, [bar(T0, 99, 100, 98, 99)], config_a) is None
    second.refresh_from_db()
    assert second.status == 'SKIPPED' and second.skip_reason == 'slots_full'


def filled_trade(config):
    """A trade filled at 100 with a 97.5 stop and 105 target."""
    return scanner.process_order(make_order(config), [bar(T0, 100.5, 100.5, 100, 100.2)], config)


@pytest.mark.django_db
@mock.patch.object(scanner, 'close_trade', wraps=scanner.close_trade)
def test_trade_hits_target_as_maker(close_spy, config_a):
    trade = filled_trade(config_a)
    t1 = T0 + timedelta(minutes=1)
    assert scanner.process_trade(trade, [bar(T0, 100.5, 106, 100, 100.2), bar(t1, 104, 105.5, 103, 105)], config_a)
    trade.refresh_from_db()
    assert trade.status == 'CLOSED_TP'
    assert trade.exit_price == Decimal('105')
    assert close_spy.call_args.kwargs['maker'] is True
    assert float(trade.r_multiple) == pytest.approx(2.0, abs=0.05)


@pytest.mark.django_db
def test_trade_hits_stop_with_slippage(config_a):
    trade = filled_trade(config_a)
    t1 = T0 + timedelta(minutes=1)
    assert scanner.process_trade(trade, [bar(t1, 99, 99.5, 97, 97.2)], config_a)
    trade.refresh_from_db()
    assert trade.status == 'CLOSED_SL'
    assert trade.exit_price == Decimal('97.5') * (1 - config_a.slippage_rate)
    assert float(trade.r_multiple) < -1


@pytest.mark.django_db
def test_breakeven_move_then_breakeven_exit(config_a):
    trade = filled_trade(config_a)
    t1, t2 = T0 + timedelta(minutes=1), T0 + timedelta(minutes=2)
    assert not scanner.process_trade(trade, [bar(t1, 101, 102.6, 100.8, 102)], config_a)
    trade.refresh_from_db()
    assert trade.max_high == Decimal('102.6')
    bars = daily_bars(np.linspace(100, 110, 30), end=date(2026, 12, 15))
    assert scanner.age_trade(trade, config_a, bars, Decimal('101'), T0 + timedelta(days=1)) == 'breakeven'
    trade.refresh_from_db()
    assert trade.breakeven_moved and trade.stop_loss == trade.entry_price
    assert scanner.process_trade(trade, [bar(t2, 100.5, 100.6, 99.9, 100)], config_a)
    trade.refresh_from_db()
    assert trade.status == 'CLOSED_BE'


@pytest.mark.django_db
def test_time_exit_after_max_sessions(config_a):
    trade = filled_trade(config_a)
    bars = daily_bars(np.linspace(100, 110, 60), end=date(2027, 1, 20))
    now = datetime(2027, 1, 20, 21, 25, tzinfo=dt_timezone.utc)
    assert scanner.age_trade(trade, config_a, bars, Decimal('102'), now) == 'closed'
    trade.refresh_from_db()
    assert trade.status == 'CLOSED_TIME' and trade.sessions_held >= 20


@pytest.mark.django_db
def test_close_trade_costs(config_a):
    trade = filled_trade(config_a)
    exit_time = T0 + timedelta(hours=16)
    scanner.close_trade(trade, Decimal('105'), 'CLOSED_TP', config_a, exit_time, maker=True)
    gross = (Decimal('105') - trade.entry_price) * trade.quantity
    fees = trade.notional * config_a.maker_fee + trade.quantity * Decimal('105') * config_a.maker_fee
    funding = trade.notional * config_a.funding_rate_8h * 2
    assert trade.profit_loss == pytest.approx(gross - fees - funding, abs=Decimal('1e-6'))


@pytest.mark.django_db
def test_scan_skips_when_disabled():
    assert scanner.run_scan() == {'skipped': 'disabled'}


@pytest.mark.django_db
def test_summary_endpoints(client, config_a):
    with mock.patch.object(scanner, 'fetch_prices', return_value={}):
        ok = client.get('/api/stock-fvg/A/summary/')
        missing = client.get('/api/stock-fvg/Z/summary/')
        orders = client.get('/api/stock-fvg/orders/')
    assert ok.status_code == 200 and ok.json()['variant'] == 'A'
    assert missing.status_code == 404
    assert orders.status_code == 200


@pytest.mark.django_db
def test_signals_endpoint_groups_variants(client, config_a):
    config_b = StockFvgConfig.get_variant('B')
    make_order(config_a)
    make_order(config_b)
    StockFvgOrder.objects.filter(config=config_b).update(status='SKIPPED', skip_reason='market_filter')
    with mock.patch.object(scanner, 'fetch_prices', return_value={'NVDAUSDT': Decimal('104')}):
        res = client.get('/api/stock-fvg/signals/').json()
    assert res['count'] == 1 and res['market_ok'] is False
    assert res['market_filter'] == {'A': True, 'B': True}
    row = res['signals'][0]
    assert row['ticker'] == 'NVDA' and row['price'] == 104.0
    assert row['to_gap_pct'] == pytest.approx(-3.85, abs=0.01)
    assert row['variants']['A']['stop'] == pytest.approx(97.5)
    assert row['variants']['A']['target'] == pytest.approx(105.0)
    assert row['variants']['B']['stop'] == pytest.approx(97.0)
    assert row['variants']['B']['target'] == pytest.approx(109.0)


@pytest.mark.django_db
def test_signals_endpoint_empty(client):
    res = client.get('/api/stock-fvg/signals/').json()
    assert res['count'] == 0 and res['date'] is None and res['mode'] == 'active'


@pytest.mark.django_db
def test_active_signals_hide_filled_and_expired(client, config_a):
    make_order(config_a, ticker='NVDA', day=date(2026, 12, 18))
    make_order(config_a, ticker='AMD', day=date(2026, 12, 17))
    make_order(config_a, ticker='MU', day=date(2026, 12, 18))
    StockFvgOrder.objects.filter(ticker='AMD').update(status='EXPIRED')
    StockFvgOrder.objects.filter(ticker='MU').update(status='FILLED')
    now = datetime(2026, 12, 21, 17, 0, tzinfo=dt_timezone.utc)
    with mock.patch.object(scanner, 'fetch_prices', return_value={}), \
            mock.patch('signals.views.stock_fvg.timezone.now', return_value=now):
        active = client.get('/api/stock-fvg/signals/').json()
        history = client.get('/api/stock-fvg/signals/?date=2026-12-18').json()
    assert [r['ticker'] for r in active['signals']] == ['NVDA']
    plan = active['signals'][0]['variants']['A']
    assert plan['sessions_left'] == 20 and plan['expires_on'] == '2027-01-20'
    assert history['mode'] == 'day' and {r['ticker'] for r in history['signals']} == {'NVDA', 'MU'}
    filled = next(r for r in history['signals'] if r['ticker'] == 'MU')['variants']['A']
    assert filled['sessions_left'] is None


@pytest.fixture
def memory_cache(monkeypatch):
    """Keep scan bookkeeping out of the shared Redis cache."""
    from django.core.cache.backends.locmem import LocMemCache
    from scanner.services import session_catchup
    monkeypatch.setattr(session_catchup, 'cache', LocMemCache('fvg-catchup-test', {}))


@pytest.fixture
def scan_inputs(monkeypatch):
    """Offline SPY, universe, stock bars and prices for run_scan."""
    monkeypatch.setattr(scanner, 'fetch_stock', lambda ticker: (daily_bars(np.linspace(300, 400, 250)), 'ETF'))
    monkeypatch.setattr(scanner, 'load_universe', lambda tickers: {'NVDA': 'NVDAUSDT'})
    monkeypatch.setattr(scanner, 'load_stocks', lambda tickers: {'NVDA': gap_bars()})
    monkeypatch.setattr(scanner, 'fetch_prices', lambda symbols: {})


@pytest.mark.django_db
def test_scan_runs_once_per_session(config_a, memory_cache, scan_inputs):
    assert scanner.run_scan()['sessions'] == ['2026-12-11']
    order = StockFvgOrder.objects.get(config=config_a, ticker='NVDA')
    assert order.status == 'PENDING'
    assert order.checked_until == datetime(2026, 12, 11, 21, 25, tzinfo=dt_timezone.utc)
    assert scanner.run_scan() == {'skipped': 'up_to_date'}


@pytest.mark.django_db
def test_scan_catches_up_missed_sessions(config_a, memory_cache, scan_inputs):
    from scanner.services.session_catchup import last_done, mark_done
    mark_done('stock_fvg', date(2026, 12, 8))
    assert scanner.run_scan()['sessions'] == ['2026-12-09', '2026-12-10', '2026-12-11']
    assert last_done('stock_fvg') == date(2026, 12, 11)


@pytest.mark.django_db
def test_scan_falls_back_to_newest_order_date(config_a, memory_cache, scan_inputs):
    make_order(config_a, ticker='AMD', day=date(2026, 12, 11))
    assert scanner.run_scan() == {'skipped': 'up_to_date'}


def test_session_bars_drop_stocks_without_that_session():
    bars_by = {'NVDA': gap_bars(), 'OLD': daily_bars(np.linspace(1, 2, 30), end=date(2026, 12, 9))}
    cut = scanner.session_bars(bars_by, date(2026, 12, 10))
    assert list(cut) == ['NVDA']
    assert cut['NVDA'].index[-1].date() == date(2026, 12, 10)


@pytest.mark.django_db
def test_forced_scan_rechecks_latest_session(config_a, memory_cache, scan_inputs):
    make_order(config_a, ticker='AMD', day=date(2026, 12, 11))
    result = scanner.run_scan(force=True)
    assert result['sessions'] == ['2026-12-11']
    assert StockFvgOrder.objects.filter(config=config_a, ticker='NVDA').count() == 1
    scanner.run_scan(force=True)
    assert StockFvgOrder.objects.filter(config=config_a, ticker='NVDA').count() == 1


@pytest.fixture
def scan_cache(monkeypatch):
    """In-memory cache for the scan lock, queue flag and last result."""
    from django.core.cache.backends.locmem import LocMemCache
    memory = LocMemCache('fvg-scan-state-test', {})
    monkeypatch.setattr(scanner, 'cache', memory)
    return memory


@pytest.mark.django_db
def test_manual_scan_endpoints(django_user_model, scan_cache):
    from rest_framework.test import APIClient
    client = APIClient()
    url = '/api/stock-fvg/scan/run/'
    assert client.get('/api/stock-fvg/scan/').json() == {'running': False, 'last': None}
    assert client.post(url).status_code in (401, 403)
    user = django_user_model.objects.create_user(username='u', email='u@example.com', password='x')
    client.force_authenticate(user)
    assert client.post(url).status_code == 403
    user.is_staff = True
    user.save()
    with mock.patch.object(scanner.scan_stock_fvg, 'delay') as delay:
        assert client.post(url).status_code == 202
        assert client.post(url).status_code == 409
    delay.assert_called_once_with(force=True)
    assert client.get('/api/stock-fvg/scan/').json()['running'] is True


@pytest.mark.django_db
def test_task_records_result_and_clears_queue(scan_cache):
    scan_cache.set(scanner.SCAN_QUEUED_KEY, '1')
    with mock.patch.object(scanner, 'run_scan', return_value={'sessions': ['2026-12-11'], 'variants': []}):
        scanner.scan_stock_fvg.run(force=True)
    state = scanner.scan_state()
    assert state['running'] is False
    assert state['last']['manual'] is True and state['last']['result']['sessions'] == ['2026-12-11']
