"""Tests for the trade journal (reasons, plan, position, chart, notes)."""
from datetime import date, datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from unittest import mock

import numpy as np
import pandas as pd
import pytest
from rest_framework.test import APIClient

from scanner.tasks import breakout_retest_scanner as bscanner
from signals.journal import breakout, common, daytrade, market, stockfvg
from signals.journal.registry import adapter_for
from signals.models.breakout_retest import BreakoutRetestConfig, BreakoutRetestSetup
from signals.models.daytrade import DayTradePaperTrade, DayTradeSignal
from signals.models.journal import TradeJournalNote
from signals.models.stock_fvg import StockFvgConfig, StockFvgOrder, StockFvgPaperTrade

T0 = datetime(2026, 12, 21, 3, 45, tzinfo=dt_timezone.utc)


def fake_bars(symbol, interval, start, end):
    """Synthetic OHLCV bars on the interval grid between two times."""
    step = market.INTERVAL[interval]
    index = pd.date_range(market.floor_to(start, interval), market.floor_to(end, interval), freq=step)
    base = 100 + 5 * np.sin(np.arange(len(index)) / 15.0)
    return pd.DataFrame({'open': base, 'high': base + 1, 'low': base - 1, 'close': base + 0.3,
                         'volume': 1000 + 100 * np.cos(np.arange(len(index)))}, index=index)


@pytest.fixture
def offline():
    """Market data from synthetic bars and a fixed live price."""
    with mock.patch.object(market, 'crypto_bars', side_effect=fake_bars), \
            mock.patch.object(daytrade, 'crypto_bars', side_effect=fake_bars), \
            mock.patch.object(breakout, 'crypto_bars', side_effect=fake_bars), \
            mock.patch.object(common, 'live_price', return_value=98.0):
        yield


def test_registry_rejects_unknown():
    assert adapter_for('daytrade', 'signal') is daytrade
    assert adapter_for('nope', 'signal') is None
    assert adapter_for('daytrade', 'order') is None


def test_held_text_and_marker():
    assert common.held_text(T0, T0 + timedelta(days=2, hours=3)) == '2d 3h'
    assert common.held_text(T0, T0 + timedelta(minutes=35)) == '35m'
    assert common.marker(None, 'x', 'red', 'aboveBar', 'circle') is None
    assert common.marker(T0, 'x', 'red', 'aboveBar', 'circle')['time'] == int(T0.timestamp())


def test_position_block_open_short_in_profit():
    with mock.patch.object(common, 'live_price', return_value=95.0):
        block = common.position_block({
            'direction': 'SHORT', 'symbol': 'BTCUSDT', 'status': 'OPEN', 'entry': 100.0, 'stop': 103.0,
            'target': 94.0, 'quantity': 2.0, 'risk_amount': 6.0, 'entry_time': T0, 'exit_price': None,
            'exit_time': None, 'profit_loss': 0.0, 'fees': 0.0, 'funding': 0.0})
    assert block['is_open'] and block['pnl'] == pytest.approx(10.0)
    assert block['r_now'] == pytest.approx(10 / 6)
    assert block['to_stop_pct'] == pytest.approx(8 / 95 * 100)


def test_position_block_closed_uses_net_pnl():
    block = common.position_block({
        'direction': 'LONG', 'symbol': 'X', 'status': 'CLOSED_SL', 'entry': 100.0, 'stop': 97.5,
        'target': 105.0, 'quantity': 1.0, 'risk_amount': 2.5, 'entry_time': T0, 'exit_price': 97.4,
        'exit_time': T0 + timedelta(hours=5), 'profit_loss': -2.7, 'fees': 0.1, 'funding': 0.0})
    assert not block['is_open'] and block['pnl'] == -2.7 and block['held'] == '5h 0m'
    assert 'to_stop_pct' not in block


@pytest.fixture
def dt_signal(db):
    """A stored day-trade SHORT signal with its paper trade."""
    signal = DayTradeSignal.objects.create(
        symbol='SOLUSDT', direction='SHORT', candle_open_time=T0, entry=Decimal('55.3'),
        stop_loss=Decimal('56.6825'), tp1=Decimal('51.982'), tp2=Decimal('51.982'), atr=Decimal('0.27'),
        confidence=0.7037, score=9.5, meta={'conditions': {'trend': True, 'structure': True, 'macd': True,
                                                           'rsi': True, 'adx': True, 'liquidity_sweep': False}})
    trade = DayTradePaperTrade.objects.create(
        signal=signal, symbol='SOLUSDT', direction='SHORT', entry_price=Decimal('55.3'), entry_time=T0,
        quantity=Decimal('18.08'), remaining_quantity=Decimal('18.08'), atr_at_entry=Decimal('0.27'), initial_stop_loss=Decimal('56.6825'), stop_loss=Decimal('56.6825'),
        tp1_price=Decimal('51.982'), tp2_price=Decimal('51.982'), status='OPEN')
    return signal, trade


@pytest.mark.django_db
def test_daytrade_document(offline, dt_signal):
    signal, trade = dt_signal
    with mock.patch.object(common, 'live_price', return_value=54.0):
        doc = daytrade.document('signal', signal.id)
    labels = {r['label']: r for r in doc['reasons']}
    assert labels['Pullback (+2)']['passed'] is False
    assert labels['MACD momentum (+1.5)']['passed'] is True
    assert labels['Total score']['value'].startswith('9.5 of')
    assert doc['plan']['rr'] == pytest.approx(2.4)
    assert doc['plan']['risk_amount'] == pytest.approx(25.0)
    assert doc['related'] == {'signal_id': signal.id, 'trade_id': trade.id}
    assert doc['position']['is_open'] and doc['position']['pnl'] > 0
    assert [e['label'] for e in doc['timeline']] == ['Signal candle closed', 'Entered']


@pytest.mark.django_db
def test_daytrade_chart(offline, dt_signal):
    _signal, trade = dt_signal
    chart = daytrade.chart('trade', trade.id)
    assert chart['candles'] and len(chart['overlays']) == 5
    assert [p['id'] for p in chart['panes']] == ['rsi', 'macd', 'adx']
    assert {lv['label'] for lv in chart['levels']} == {'Entry', 'Stop', 'Target'}
    assert [m['text'] for m in chart['markers']] == ['Signal', 'Entry']


@pytest.mark.django_db
@pytest.mark.parametrize('tf,overlays', [('5m', 5), ('1h', 5), ('4h', 4), ('1d', 4)])
def test_daytrade_chart_other_timeframes(offline, dt_signal, tf, overlays):
    _signal, trade = dt_signal
    chart = daytrade.chart('trade', trade.id, tf)
    times = [bar['time'] for bar in chart['candles']]
    assert chart['timeframe'] == tf and chart['timeframes'] == ['5m', '15m', '1h', '4h', '1d']
    assert len(times) > 2 and times[1] - times[0] == market.INTERVAL[tf].total_seconds()
    assert len(chart['overlays']) == overlays
    assert all(len(p['series'][0]['data']) for p in chart['panes'])


@pytest.mark.django_db
def test_daytrade_chart_unknown_timeframe_falls_back(offline, dt_signal):
    _signal, trade = dt_signal
    assert daytrade.chart('trade', trade.id, '3m')['timeframe'] == '15m'


@pytest.mark.django_db
def test_daytrade_missing_raises():
    with pytest.raises(common.JournalNotFound):
        daytrade.document('trade', 424242)


def breakout_setup():
    """A filled BTC short breakout setup with its open trade."""
    config = BreakoutRetestConfig.get_active()
    order = {'side': -1, 'start': pd.Timestamp(T0), 'trigger': 99.0, 'stop': 101.0, 'atr': 1.0,
             'breakout_time': pd.Timestamp(T0) - pd.Timedelta(minutes=45), 'level': 99.5}
    setup, _created = bscanner.record_setup('BTCUSDT', order, config)
    bars = [{'t': T0, 'open': 99.2, 'high': 99.3, 'low': 98.9, 'close': 99.0}]
    return setup, bscanner.process_setup(setup, bars, config)


def prepared_rows():
    """Prepared 15m rows around a short breakout at 99.5."""
    ct = [pd.Timestamp(T0) - pd.Timedelta(minutes=15 * k) for k in (3, 2, 1, 0)]
    return pd.DataFrame({'ct': ct, 'open': [100.0, 99.4, 99.7, 99.6], 'high': [100.1, 99.8, 99.9, 99.7],
                         'low': [99.2, 99.3, 99.5, 99.0], 'close': [99.3, 99.6, 99.6, 99.1],
                         'volume': [300.0, 120, 100, 150], 'vavg': [100.0] * 4, 'btc': [-1.0] * 4,
                         'trend': [-1] * 4, 'atr': [1.0] * 4})


@pytest.mark.django_db
def test_breakout_document(offline):
    setup, trade = breakout_setup()
    with mock.patch.object(breakout, 'prepared_bars', return_value=prepared_rows()), \
            mock.patch.object(breakout, '_h1_values', return_value=(98.0, 99.0, 100.0)):
        doc = breakout.document('trade', trade.id)
    labels = {r['label']: r for r in doc['reasons']}
    assert labels['Range breakout']['passed'] is True
    assert labels['Breakout volume']['passed'] is True
    assert labels['1h trend at breakout']['passed'] is True
    assert labels['BTC market gate']['passed'] is None
    assert doc['plan']['rr'] == 2.0 and doc['plan']['risk_amount'] == 50.0
    assert doc['position']['is_open'] and doc['position']['r_now'] > 0
    assert [e['label'] for e in doc['timeline']] == ['Range breakout', 'Retest confirmed', 'Filled']


@pytest.mark.django_db
def test_breakout_chart_and_planned_stop(offline):
    setup, _trade = breakout_setup()
    chart = breakout.chart('signal', setup.id)
    labels = {lv['label'] for lv in chart['levels']}
    assert {'Breakout level', 'Entry', 'Stop', 'Target'} <= labels
    planned = breakout.plan(setup, None, *breakout._config())
    assert planned['stop'] == pytest.approx(99.0 * 1.03)


@pytest.mark.django_db
def test_breakout_chart_hourly(offline):
    setup, _trade = breakout_setup()
    chart = breakout.chart('signal', setup.id, '1h')
    times = [bar['time'] for bar in chart['candles']]
    assert chart['timeframe'] == '1h' and times[1] - times[0] == 3600
    assert [m['text'] for m in chart['markers']][:2] == ['Breakout', 'Confirm']


@pytest.fixture
def fvg_order(db):
    """A variant A gap order skipped by the market filter."""
    configs = {c.name: c for c in StockFvgConfig.ensure_variants()}
    return StockFvgOrder.objects.create(
        config=configs['A'], ticker='TEM', symbol='TEMUSDT', signal_date=date(2026, 12, 18),
        gap_low=Decimal('58.92'), gap_high=Decimal('64.75'), gap_atr=1.17, atr=Decimal('5'),
        limit_price=Decimal('58.92'), signal_close=Decimal('67.71'), status='SKIPPED',
        skip_reason='market_filter', checked_until=T0)


def stock_bars(ticker):
    """Daily bars ending on the signal date, rising steadily."""
    index = pd.bdate_range(end='2026-12-18', periods=260)
    close = np.linspace(40, 68, len(index)) if ticker != 'SPY' else np.linspace(760, 727, len(index))
    return pd.DataFrame({'open': close, 'high': close * 1.01, 'low': close * 0.99, 'close': close,
                         'volume': 1e6}, index=index)


@pytest.mark.django_db
def test_stockfvg_document_and_chart(fvg_order):
    with mock.patch.object(stockfvg, 'daily_bars', side_effect=stock_bars):
        doc = stockfvg.document('signal', fvg_order.id)
        chart = stockfvg.chart('signal', fvg_order.id)
    labels = {r['label']: r for r in doc['reasons']}
    assert labels['Stock uptrend']['passed'] is True
    assert labels['Market filter (SPY)']['passed'] is False
    assert labels['Order placed']['passed'] is False
    assert doc['plan']['stop'] == pytest.approx(58.92 * 0.975)
    assert doc['plan']['targets'][0]['price'] == pytest.approx(58.92 + 2 * 58.92 * 0.025)
    assert doc['position'] is None
    assert chart['zones'][0]['low'] == pytest.approx(58.92)
    assert [p['id'] for p in chart['panes']] == ['atr', 'spy']


@pytest.mark.django_db
def test_stockfvg_breakeven_levels(fvg_order):
    trade = StockFvgPaperTrade.objects.create(
        config=fvg_order.config, order=fvg_order, ticker='TEM', symbol='TEMUSDT', signal_date=fvg_order.signal_date,
        entry_price=Decimal('58.92'), initial_stop=Decimal('57.447'), stop_loss=Decimal('58.92'),
        take_profit=Decimal('61.866'), breakeven_moved=True, stop_pct=Decimal('2.5'), quantity=Decimal('33.9'),
        notional=Decimal('2000'), position_size=Decimal('1000'), risk_amount=Decimal('50'), leverage=2,
        entry_time=T0, checked_until=T0)
    with mock.patch.object(stockfvg, 'daily_bars', side_effect=stock_bars), \
            mock.patch.object(common, 'live_price', return_value=60.0):
        levels = {lv['label'] for lv in stockfvg.chart('trade', trade.id)['levels']}
        doc = stockfvg.document('trade', trade.id)
    assert {'Initial stop', 'Stop (breakeven)', 'Entry', 'Target'} <= levels
    assert 'Stop moved to entry' in [e['label'] for e in doc['timeline']]


@pytest.mark.django_db
def test_journal_endpoints(client, fvg_order):
    with mock.patch.object(stockfvg, 'daily_bars', side_effect=stock_bars):
        ok = client.get(f'/api/journal/stockfvg/signal/{fvg_order.id}/')
        chart = client.get(f'/api/journal/stockfvg/signal/{fvg_order.id}/chart/')
    assert ok.status_code == 200 and ok.json()['symbol'] == 'TEM'
    assert chart.status_code == 200 and chart.json()['candles']
    assert client.get('/api/journal/nope/signal/1/').status_code == 404
    assert client.get('/api/journal/stockfvg/trade/999/').status_code == 404


@pytest.mark.django_db
def test_chart_endpoint_timeframe(client, offline, dt_signal, fvg_order):
    _signal, trade = dt_signal
    url = f'/api/journal/daytrade/trade/{trade.id}/chart/'
    hourly = client.get(url, {'tf': '1h'})
    assert hourly.status_code == 200 and hourly.json()['timeframe'] == '1h'
    assert client.get(url).json()['timeframe'] == '15m'
    assert client.get(url, {'tf': '3m'}).status_code == 400
    stock = f'/api/journal/stockfvg/signal/{fvg_order.id}/chart/'
    assert client.get(stock, {'tf': '1h'}).status_code == 400


@pytest.mark.django_db
def test_notes_need_login_and_are_per_user(django_user_model, fvg_order):
    client = APIClient()
    url = f'/api/journal/stockfvg/signal/{fvg_order.id}/note/'
    assert client.get(url).status_code in (401, 403)
    alice = django_user_model.objects.create_user(username='alice', email='alice@example.com', password='pw')
    bob = django_user_model.objects.create_user(username='bob', email='bob@example.com', password='pw')
    client.force_authenticate(alice)
    saved = client.put(url, {'text': 'waited for SPY', 'tags': ['skipped', 'bogus', 'skipped']}, format='json')
    assert saved.status_code == 200 and saved.json()['tags'] == ['skipped']
    client.force_authenticate(bob)
    assert client.get(url).json()['text'] == ''
    assert TradeJournalNote.objects.get(user=alice).text == 'waited for SPY'
