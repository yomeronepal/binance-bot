"""Tests for the daily stock mean-reversion paper engine."""
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

import numpy as np
import pandas as pd
import pytest

from scanner.services.yahoo_daily import completed_sessions
from scanner.strategies.stock_meanrev_engine import (
    bars_frame,
    entry_signal,
    exit_reason,
    internal_bar_strength,
    rank_candidates,
    sessions_since,
    wilder_rsi,
)
from scanner.tasks import stock_meanrev_scanner as scanner
from signals.models.stock_meanrev import (
    DEFAULT_STOCK_MR_TICKERS,
    StockMeanRevConfig,
    StockMeanRevPaperTrade,
    StockMeanRevSignal,
    perp_symbol,
)

RULES = SimpleNamespace(trend_sma_days=200, rsi_period=2, rsi_entry=5.0,
                        max_ibs=0.25, exit_sma_days=5, max_hold_days=10)


def series(values, end=date(2026, 12, 11)):
    """Business-day close series ending on ``end``."""
    index = pd.bdate_range(end=end, periods=len(values))
    return pd.Series(values, index=index, dtype=float)


def bars(closes, ibs=0.1):
    """Daily bars whose close sits at ``ibs`` of a 2% range."""
    span = closes * 0.02
    low = closes - ibs * span
    return pd.DataFrame({'close': closes, 'high': low + span, 'low': low})


def uptrend_then_dip(drops=(0.97, 0.96)):
    """Rising closes followed by sharp down days."""
    values = list(np.linspace(100, 200, 230))
    for factor in drops:
        values.append(values[-1] * factor)
    return series(values)


def test_rsi_matches_wilder_definition():
    """Two losses after two gains give the textbook 2-day RSI."""
    rsi = wilder_rsi(pd.Series([10, 11, 12, 11, 10], dtype=float), 2)
    assert rsi.iloc[-1] == pytest.approx(25.0)
    assert wilder_rsi(pd.Series([1, 2, 3, 4], dtype=float), 2).iloc[-1] == 100


def test_entry_fires_on_dip_in_uptrend():
    """A sharp dip above the 200-day average is an entry."""
    sig = entry_signal(bars(uptrend_then_dip()), RULES)
    assert sig is not None and sig['rsi'] < 5
    assert sig['date'] == date(2026, 12, 11)
    assert sig['ibs'] == pytest.approx(0.1)


def test_no_entry_when_close_is_high_in_range():
    """A dip that closed well off the day's low is skipped."""
    assert entry_signal(bars(uptrend_then_dip(), ibs=0.6), RULES) is None


def test_ibs_filter_can_be_switched_off():
    """max_ibs 0 takes the dip whatever the close position."""
    rules = SimpleNamespace(**{**vars(RULES), 'max_ibs': 0})
    assert entry_signal(bars(uptrend_then_dip(), ibs=0.9), rules) is not None


def test_internal_bar_strength():
    """IBS is the close's place in the range; flat days are 0.5."""
    bar = {'close': 11.0, 'high': 12.0, 'low': 8.0}
    assert internal_bar_strength(bar) == pytest.approx(0.75)
    assert internal_bar_strength({'close': 5, 'high': 5, 'low': 5}) == 0.5


def test_no_entry_below_trend_average():
    """A dip in a downtrend is ignored."""
    values = list(np.linspace(200, 100, 230)) + [95, 90]
    assert entry_signal(bars(series(values)), RULES) is None


def test_no_entry_without_dip_or_history():
    """No dip, or under 201 sessions, means no entry."""
    assert entry_signal(bars(series(np.linspace(100, 200, 232))), RULES) is None
    assert entry_signal(bars(series([100.0] * 50)), RULES) is None


def test_exit_on_close_above_short_average():
    """A bounce above the 5-day average exits."""
    closes = series([100, 99, 98, 97, 96, 104])
    assert exit_reason(closes, 1, RULES) == 'CLOSED_EXIT'


def test_exit_after_max_hold():
    """Ten sessions without a bounce exit on time."""
    closes = series(list(range(120, 100, -1)))
    assert exit_reason(closes, 9, RULES) == ''
    assert exit_reason(closes, 10, RULES) == 'CLOSED_TIME'


def test_no_exit_on_signal_session():
    """The signal session itself never exits."""
    assert exit_reason(series([100, 99, 98, 97, 96, 104]), 0, RULES) == ''


def test_sessions_since_counts_later_sessions():
    """Only sessions after the signal date count."""
    closes = series([1, 2, 3, 4], end=date(2026, 12, 11))
    assert sessions_since(closes, date(2026, 12, 9)) == 2


def test_candidates_ranked_by_rsi():
    """The deepest dip is taken first."""
    ranked = rank_candidates([('A', {'rsi': 4.0}), ('B', {'rsi': 1.0})])
    assert [t for t, _ in ranked] == ['B', 'A']


def test_bars_frame_uses_exchange_dates():
    """Timestamps map to New York session dates, gaps dropped."""
    ts = [1797001800, 1797088200]
    quote = {'close': [10.0, None], 'high': [11.0, 12.0], 'low': [9.0, 8.0], 'open': [9.5, 9.0]}
    frame = bars_frame(ts, quote, 'America/New_York')
    assert list(frame['close']) == [10.0] and list(frame.columns) == ['close', 'high', 'low']
    assert frame.index[0] == pd.Timestamp('2026-12-11')


def test_forming_session_dropped_before_close():
    """Today's bar is ignored until the market has closed."""
    closes = series([1, 2, 3], end=date(2026, 12, 11))
    before = pd.Timestamp('2026-12-11 15:00', tz='America/New_York')
    after = pd.Timestamp('2026-12-11 16:30', tz='America/New_York')
    assert len(completed_sessions(closes, before)) == 2
    assert len(completed_sessions(closes, after)) == 3


def test_perp_symbol_mapping():
    """Tickers map to Binance stock perpetual symbols."""
    assert perp_symbol('NVDA') == 'NVDAUSDT'
    assert perp_symbol('BRK-B') == 'BRKBUSDT'
    assert len(DEFAULT_STOCK_MR_TICKERS) == 22


def test_position_size_uses_fixed_margin():
    """100 USDT margin at 10x buys a 1,000 USDT position."""
    config = SimpleNamespace(max_positions=5, leverage=10, margin_per_trade=Decimal('100'))
    qty, notional, margin = scanner.position_size(config, Decimal('100'))
    assert qty == Decimal('10') and notional == Decimal('1000') and margin == Decimal('100')
    assert scanner.position_size(config, Decimal('0')) is None


@pytest.fixture
def config(db):
    """Enabled config with two tickers and two slots."""
    cfg = StockMeanRevConfig.get_active()
    cfg.enabled = True
    cfg.tickers = ['NVDA', 'AAPL', 'MSFT']
    cfg.max_positions = 2
    cfg.save()
    return cfg


def test_entries_fill_free_slots_deepest_first(config):
    """Two slots take the two deepest dips; the third is skipped."""
    closes = {'NVDA': bars(uptrend_then_dip((0.97, 0.96))),
              'AAPL': bars(uptrend_then_dip((0.95, 0.94))),
              'MSFT': bars(uptrend_then_dip((0.98, 0.975)))}
    prices = {'NVDAUSDT': Decimal('190'), 'AAPLUSDT': Decimal('180'), 'MSFTUSDT': Decimal('195')}
    assert scanner.run_entries(config, closes, prices) == 2
    opened = set(StockMeanRevPaperTrade.objects.values_list('ticker', flat=True))
    skipped = StockMeanRevSignal.objects.get(status='SKIPPED')
    assert len(opened) == 2 and skipped.ticker not in opened
    assert skipped.skip_reason == 'slots_full'


def test_entries_not_repeated_for_same_session(config):
    """A rerun on the same session opens nothing new."""
    closes = {'NVDA': bars(uptrend_then_dip())}
    prices = {'NVDAUSDT': Decimal('190')}
    scanner.run_entries(config, closes, prices)
    StockMeanRevPaperTrade.objects.update(status='CLOSED_EXIT')
    assert scanner.run_entries(config, closes, prices) == 0


def _open_trade(signal_date, entry='100'):
    """Create an open trade for NVDA."""
    return StockMeanRevPaperTrade.objects.create(
        ticker='NVDA', symbol='NVDAUSDT', signal_date=signal_date,
        entry_price=Decimal(entry), quantity=Decimal('10'),
        notional=Decimal('1000'), position_size=Decimal('1000'),
        entry_time=pd.Timestamp('2026-12-08 21:20', tz='UTC').to_pydatetime(),
    )


def test_exit_closes_net_of_costs_and_funding(config):
    """A bounce closes the trade with fees and funding deducted."""
    trade = _open_trade(date(2026, 12, 9))
    closes = series([100, 99, 98, 97, 96, 110])
    with mock.patch.object(scanner, 'funding_paid', return_value=Decimal('0.5')):
        assert scanner.run_exits(config, {'NVDA': bars(closes)}, {'NVDAUSDT': Decimal('110')}) == 1
    trade.refresh_from_db()
    assert trade.status == 'CLOSED_EXIT' and trade.sessions_held == 2
    assert trade.fees_paid == Decimal('1.26')
    assert trade.profit_loss == Decimal('100') - Decimal('1.26') - Decimal('0.5')


def test_open_trade_kept_without_exit(config):
    """No bounce and under max hold keeps the trade open."""
    trade = _open_trade(date(2026, 12, 9))
    closes = series([110, 108, 106, 104, 102, 100])
    assert scanner.run_exits(config, {'NVDA': bars(closes)}, {'NVDAUSDT': Decimal('100')}) == 0
    trade.refresh_from_db()
    assert trade.status == 'OPEN'


def test_disabled_config_does_nothing(db):
    """The scan is a no-op while the switch is off."""
    assert scanner.run_scan() == {'skipped': 'disabled'}


def test_funding_failure_counts_as_zero(config):
    """A failed funding lookup never blocks a close."""
    trade = _open_trade(date(2026, 12, 9))
    with mock.patch.object(scanner, '_funding_async', mock.Mock()), \
            mock.patch.object(scanner.asyncio, 'run', side_effect=RuntimeError('down')):
        assert scanner.funding_paid(trade, trade.entry_time + timedelta(days=2)) == 0


@pytest.fixture
def memory_cache(monkeypatch):
    """Keep scan bookkeeping out of the shared Redis cache."""
    from django.core.cache.backends.locmem import LocMemCache
    from scanner.services import session_catchup
    monkeypatch.setattr(session_catchup, 'cache', LocMemCache('mr-catchup-test', {}))


def test_scan_runs_once_per_session(config, memory_cache, monkeypatch):
    """A second pass on the same session does nothing."""
    spy = bars(series(np.linspace(300, 400, 30)))
    spy.index = series(np.linspace(300, 400, 30)).index
    monkeypatch.setattr(scanner, 'fetch_bars', lambda ticker, now=None: spy)
    monkeypatch.setattr(scanner, 'load_bars', lambda tickers: {})
    monkeypatch.setattr(scanner, 'fetch_prices', lambda symbols: {})
    assert scanner.run_scan()['session'] == '2026-12-11'
    assert scanner.run_scan() == {'skipped': 'up_to_date'}


def test_scan_waits_when_spy_unavailable(config, memory_cache, monkeypatch):
    """No SPY bars means no session to scan yet."""
    monkeypatch.setattr(scanner, 'fetch_bars', lambda ticker, now=None: None)
    assert scanner.run_scan() == {'skipped': 'up_to_date'}
