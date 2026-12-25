"""Journal adapter for the daily stock FVG bots (variants A and B)."""
import pandas as pd
import requests
from django.core.cache import cache

from scanner.services.yahoo_daily import DEFAULT_TZ, _chart, completed_sessions

from scanner.strategies.stock_fvg_engine import stop_for, target_for, wilder_atr

from . import common as c
from .market import candles, line, now_utc, utc, volume

BOT, LABEL = 'stockfvg', 'Stock FVG (daily)'
BARS_TTL = 600
TIMEFRAMES = ('1D',)
CHART_BEFORE, CHART_AFTER = 160, 10
SKIPS = {'market_filter': 'SPY closed below its 200-day average', 'ticker_busy': 'An order or trade was already open in this stock',
         'slots_full': 'All position slots were full when the limit filled', 'bad_stop': 'The stop was invalid'}


def load(kind, pk):
    """Order and paper trade for a journal request.

    Args:
        kind: 'signal' (order) or 'trade'.
        pk: Primary key.

    Returns:
        (order, trade or None).

    Raises:
        JournalNotFound: When the object does not exist.
    """
    from signals.models.stock_fvg import StockFvgOrder, StockFvgPaperTrade
    if kind == 'signal':
        order = StockFvgOrder.objects.filter(pk=pk).select_related('config').first()
        if order is None:
            raise c.JournalNotFound()
        return order, StockFvgPaperTrade.objects.filter(order=order).first()
    trade = StockFvgPaperTrade.objects.filter(pk=pk).select_related('order', 'config').first()
    if trade is None:
        raise c.JournalNotFound()
    return trade.order, trade


def yahoo_frame(result):
    """Completed OHLCV sessions from a Yahoo chart result.

    Args:
        result: ``chart.result[0]`` dict.

    Returns:
        DataFrame indexed by naive session date.
    """
    tz = result['meta'].get('exchangeTimezoneName') or DEFAULT_TZ
    quote = result['indicators']['quote'][0]
    index = pd.to_datetime(result['timestamp'], unit='s', utc=True).tz_convert(tz).tz_localize(None).normalize()
    frame = pd.DataFrame({k: quote[k] for k in ('open', 'high', 'low', 'close', 'volume')}, index=index, dtype=float)
    frame = frame.dropna(subset=['open', 'high', 'low', 'close']).fillna({'volume': 0.0})
    frame = frame[~frame.index.duplicated(keep='last')]
    return completed_sessions(frame, now_utc().tz_convert(tz))


def daily_bars(ticker):
    """Two years of completed daily bars, cached.

    Args:
        ticker: Yahoo ticker.

    Returns:
        DataFrame indexed by session date, or None.
    """
    key = f'journal:ohlcv:{ticker}'
    bars = cache.get(key)
    if bars is None:
        try:
            bars = yahoo_frame(_chart(ticker))
        except (requests.RequestException, KeyError, IndexError, TypeError):
            return None
        cache.set(key, bars, BARS_TTL)
    return bars


def _upto(bars, day):
    """Bars through a session date.

    Args:
        bars: Daily bars.
        day: Session date.

    Returns:
        Filtered bars.
    """
    return bars[bars.index <= pd.Timestamp(day)]


def _sma_check(bars, day, days):
    """Close and SMA on a session.

    Args:
        bars: Daily bars.
        day: Session date.
        days: SMA length.

    Returns:
        (close, sma) or (None, None) without enough data.
    """
    upto = _upto(bars, day)['close'] if bars is not None else pd.Series(dtype=float)
    if len(upto) < days:
        return None, None
    return float(upto.iloc[-1]), float(upto.iloc[-days:].mean())


def _rank(order):
    """Gap-size rank of the order among the same day's signals.

    Args:
        order: StockFvgOrder.

    Returns:
        (rank, total).
    """
    same = order.config.orders.filter(signal_date=order.signal_date)
    return same.filter(gap_atr__gt=order.gap_atr).count() + 1, same.count()


def _gap_reasons(order, cfg):
    """Gap shape and size checks.

    Args:
        order: StockFvgOrder.
        cfg: StockFvgConfig.

    Returns:
        List of reason dicts.
    """
    return [
        c.reason('Fair value gap', True, f'Low {c.fmt(order.gap_high)} above the high two days earlier {c.fmt(order.gap_low)}',
                 "Today's low sits above the high of two sessions ago (price jumped and left a gap)", 'gate'),
        c.reason('Gap size', order.gap_atr >= cfg.min_gap_atr, f'{order.gap_atr:.2f} ATR (ATR {c.fmt(order.atr)})',
                 f'At least {cfg.min_gap_atr:g} × ATR(14)', 'gate'),
    ]


def _trend_reasons(order, cfg):
    """Stock and SPY trend checks on the signal day.

    Args:
        order: StockFvgOrder.
        cfg: StockFvgConfig.

    Returns:
        List of reason dicts.
    """
    days = cfg.trend_sma_days
    close, sma = _sma_check(daily_bars(order.ticker), order.signal_date, days)
    spy, spy_sma = _sma_check(daily_bars('SPY'), order.signal_date, 200)
    spy_ok = None if spy is None else spy > spy_sma
    if order.skip_reason == 'market_filter':
        spy_ok = False
    return [
        c.reason('Stock uptrend', None if close is None else close > sma,
                 f'Close {c.fmt(close)} vs {days}-day SMA {c.fmt(sma)}', f'Close above its {days}-day average', 'gate'),
        c.reason('Market filter (SPY)', spy_ok, f'SPY {c.fmt(spy)} vs 200-day SMA {c.fmt(spy_sma)}',
                 'New orders only while SPY closes above its 200-day average', 'gate'),
    ]


def reasons(order):
    """Every check behind the signal and whether the bot acted.

    Args:
        order: StockFvgOrder.

    Returns:
        List of reason dicts.
    """
    cfg = order.config
    rank, total = _rank(order)
    items = _gap_reasons(order, cfg) + _trend_reasons(order, cfg)
    items.append(c.reason('Gap rank that day', None, f'#{rank} of {total} signals',
                          'Deepest gaps get the first orders and slots', 'info'))
    if order.skip_reason:
        items.append(c.reason('Order placed', False, SKIPS.get(order.skip_reason, order.skip_reason), 'Signal recorded but not traded', 'info'))
    return items


def summary(order):
    """One-sentence explanation.

    Args:
        order: StockFvgOrder.

    Returns:
        Text.
    """
    cfg = order.config
    return (f'{order.ticker} gapped up on {order.signal_date}: the session low ({c.fmt(order.gap_high)}) stayed above the high '
            f'two sessions earlier ({c.fmt(order.gap_low)}), leaving an unfilled gap of {order.gap_atr:.2f} ATR while the stock '
            f'was above its {cfg.trend_sma_days}-day average. Bot {cfg.name} rests a buy limit inside that gap, betting that a dip '
            f'back into it gets bought.')


def plan(order, trade):
    """How the variant trades this gap.

    Args:
        order: StockFvgOrder.
        trade: Paper trade or None.

    Returns:
        Plan dict.
    """
    cfg = order.config
    entry = c.num(trade.entry_price) if trade else float(order.limit_price)
    stop = c.num(trade.initial_stop) if trade else stop_for(entry, float(order.atr), cfg)
    target = c.num(trade.take_profit) if trade else target_for(entry, stop, cfg.rr)
    stop_rule = f'{cfg.stop_pct:g}% below entry' if cfg.stop_mode == 'PCT' else f'{cfg.stop_atr:g} × ATR below entry'
    return {
        'entry_type': f'Buy limit at the gap {cfg.entry_level.lower()}, valid {cfg.order_valid_days} sessions (fills on the {order.symbol} perp)',
        'entry': entry, 'stop': stop, 'targets': [{'label': 'Take profit', 'price': target, 'r': cfg.rr}],
        'rr': cfg.rr, 'stop_rule': stop_rule, 'target_rule': f'{cfg.rr:g}R as a resting limit order',
        'sizing': f'{cfg.risk_per_trade_pct:g}% of equity risked per trade, {cfg.leverage}x leverage, max {cfg.max_positions} open',
        'risk_amount': c.num(trade.risk_amount) if trade else float(cfg.account_equity) * cfg.risk_per_trade_pct / 100,
        'management': [f'Move the stop to entry once price reaches +{cfg.breakeven_r:g}R' if cfg.breakeven_r else 'No breakeven move',
                       f'Sell at the close after {cfg.max_hold_days} sessions if neither level is hit',
                       'Stop and breakeven exits are market orders; the target is a limit'],
        'invalidation': [f'Limit cancelled after {cfg.order_valid_days} sessions without a fill',
                         'No new orders while SPY is below its 200-day average',
                         f'Skipped if {cfg.max_positions} positions are already open when it fills'],
    }


def position(trade):
    """Position numbers of the paper trade.

    Args:
        trade: StockFvgPaperTrade or None.

    Returns:
        Position dict or None.
    """
    if trade is None:
        return None
    return c.position_block({
        'direction': 'LONG', 'symbol': trade.symbol, 'status': trade.status,
        'entry': c.num(trade.entry_price), 'stop': c.num(trade.stop_loss), 'initial_stop': c.num(trade.initial_stop),
        'target': c.num(trade.take_profit), 'quantity': c.num(trade.quantity), 'risk_amount': c.num(trade.risk_amount),
        'notional': c.num(trade.notional), 'entry_time': trade.entry_time, 'exit_price': c.num(trade.exit_price),
        'exit_time': trade.exit_time, 'profit_loss': c.num(trade.profit_loss), 'fees': c.num(trade.fees_paid),
        'funding': c.num(trade.funding_paid), 'breakeven_moved': trade.breakeven_moved, 'sessions_held': trade.sessions_held,
    })


def timeline(order, trade):
    """Signal → order → fill → breakeven → exit events.

    Args:
        order: StockFvgOrder.
        trade: Paper trade or None.

    Returns:
        List of events.
    """
    items = [c.event(order.created_at, f'Signal on {order.signal_date}', f'Gap {c.fmt(order.gap_low)} – {c.fmt(order.gap_high)}')]
    if order.status == 'PENDING':
        items.append(c.event(order.created_at, 'Buy limit placed', c.fmt(order.limit_price)))
    if order.status in ('SKIPPED', 'EXPIRED'):
        items.append(c.event(order.checked_until or order.created_at, order.status.title(), SKIPS.get(order.skip_reason, '')))
    if trade:
        items.append(c.event(trade.entry_time, 'Filled', c.fmt(trade.entry_price)))
        if trade.breakeven_moved:
            items.append(c.event(trade.entry_time, 'Stop moved to entry', f'after +{order.config.breakeven_r:g}R'))
        items.append(c.event(trade.exit_time, f'Closed ({trade.status.replace("CLOSED_", "")})',
                             f'{c.fmt(trade.exit_price)} · {float(trade.r_multiple):+.2f}R'))
    return c.compact(items)


def document(kind, pk):
    """Full journal document.

    Args:
        kind: 'signal' or 'trade'.
        pk: Primary key.

    Returns:
        Journal dict.
    """
    order, trade = load(kind, pk)
    return {
        'bot': BOT, 'bot_label': f'{LABEL} · Bot {order.config.name}', 'kind': kind, 'id': pk,
        'symbol': order.ticker, 'perp_symbol': order.symbol, 'direction': 'LONG', 'timeframe': '1D',
        'status': trade.status if trade else order.status,
        'signal_time': str(order.signal_date),
        'summary': summary(order), 'reasons': reasons(order),
        'reasons_note': 'Gap values as stored by the bot; trend checks recomputed from the same Yahoo daily bars.',
        'plan': plan(order, trade), 'position': position(trade), 'timeline': timeline(order, trade),
        'related': {'signal_id': order.id, 'trade_id': trade.id if trade else None},
    }


def _session_times(bars, order, trade):
    """First and last session to show.

    Args:
        bars: Daily bars.
        order: StockFvgOrder.
        trade: Paper trade or None.

    Returns:
        (start, end) timestamps.
    """
    day = pd.Timestamp(order.signal_date)
    pos = bars.index.searchsorted(day)
    start = bars.index[max(0, pos - CHART_BEFORE)]
    end = bars.index[-1]
    if trade and trade.exit_time:
        exit_pos = bars.index.searchsorted(pd.Timestamp(utc(trade.exit_time).date()))
        end = bars.index[min(len(bars) - 1, exit_pos + CHART_AFTER)]
    return start, end


def _utc_index(frame):
    """Session dates as UTC midnight timestamps.

    Args:
        frame: Frame indexed by naive dates.

    Returns:
        Copy with a UTC index.
    """
    out = frame.copy()
    out.index = pd.DatetimeIndex(out.index).tz_localize('UTC')
    return out


def _gap_zone(order, trade, bars):
    """Gap box from the candle before the gap to fill/expiry/today.

    Args:
        order: StockFvgOrder.
        trade: Paper trade or None.
        bars: Daily bars.

    Returns:
        Zone dict.
    """
    pos = bars.index.searchsorted(pd.Timestamp(order.signal_date))
    begin = bars.index[max(0, pos - 2)]
    finish = pd.Timestamp(utc(trade.entry_time).date()) if trade else bars.index[min(len(bars) - 1, pos + order.config.order_valid_days)]
    return {'from': c.epoch(begin), 'to': c.epoch(finish), 'low': float(order.gap_low), 'high': float(order.gap_high),
            'label': 'Fair value gap', 'color': 'rgba(99,102,241,0.18)'}


def chart(kind, pk, tf=None):
    """Daily candles, SMA trend, gap zone, ATR and SPY panes.

    Args:
        kind: 'signal' or 'trade'.
        pk: Primary key.
        tf: Ignored; this bot charts daily bars only.

    Returns:
        Chart dict.
    """
    order, trade = load(kind, pk)
    cfg = order.config
    bars = daily_bars(order.ticker)
    if bars is None or bars.empty:
        return {'timeframe': '1D', 'timeframes': list(TIMEFRAMES), 'candles': [], 'volume': [], 'overlays': [], 'panes': [], 'levels': [], 'markers': [], 'zones': []}
    start, end = _session_times(bars, order, trade)
    full = _utc_index(bars)
    full['sma'] = full['close'].rolling(cfg.trend_sma_days).mean()
    full['sma50'] = full['close'].rolling(50).mean()
    full['atr'] = wilder_atr(full)
    view = full[(full.index >= utc(start)) & (full.index <= utc(end))]
    return {
        'timeframe': '1D', 'timeframes': list(TIMEFRAMES), 'candles': candles(view), 'volume': volume(view),
        'overlays': [line('sma', f'SMA {cfg.trend_sma_days} (trend filter)', '#f43f5e', view['sma'], width=2),
                     line('sma50', 'SMA 50', '#84cc16', view['sma50'])],
        'panes': [{'id': 'atr', 'label': 'ATR 14', 'series': [line('atr', 'ATR', '#f97316', view['atr'])], 'levels': []},
                  _spy_pane(view.index[0], view.index[-1])],
        'levels': _levels(order, trade), 'markers': _markers(order, trade),
        'zones': [_gap_zone(order, trade, bars)],
        'focus_time': c.epoch(pd.Timestamp(order.signal_date).tz_localize('UTC')),
        'note': f'Chart shows {order.ticker} stock prices; the bot fills on the {order.symbol} perpetual.',
    }


def _spy_pane(start, end):
    """SPY close vs its 200-day average.

    Args:
        start: First session shown.
        end: Last session shown.

    Returns:
        Pane dict.
    """
    spy = daily_bars('SPY')
    if spy is None:
        return {'id': 'spy', 'label': 'SPY vs 200-day average', 'series': [], 'levels': []}
    spy = _utc_index(spy)
    spy['sma'] = spy['close'].rolling(200).mean()
    spy = spy[(spy.index >= start) & (spy.index <= end)]
    return {'id': 'spy', 'label': 'SPY vs 200-day average (market filter)', 'levels': [],
            'series': [line('spy', 'SPY', '#60a5fa', spy['close']), line('spy_sma', 'SMA 200', '#f43f5e', spy['sma'], dashed=True)]}


def _levels(order, trade):
    """Limit, stop, target and exit lines.

    Args:
        order: StockFvgOrder.
        trade: Paper trade or None.

    Returns:
        Level list.
    """
    p = plan(order, trade)
    moved = trade is not None and trade.breakeven_moved
    return c.compact([
        c.level(p['entry'], 'Entry' if trade else 'Buy limit', c.BLUE),
        c.level(p['stop'], 'Initial stop' if moved else 'Stop', c.RED, dashed=moved),
        c.level(trade.stop_loss if moved else None, 'Stop (breakeven)', c.AMBER),
        c.level(p['targets'][0]['price'], 'Target', c.GREEN),
        c.level(trade.exit_price if trade else None, 'Exit', c.GRAY, dashed=True),
    ])


def _markers(order, trade):
    """Signal, fill and exit markers.

    Args:
        order: StockFvgOrder.
        trade: Paper trade or None.

    Returns:
        Marker list.
    """
    items = [c.marker(pd.Timestamp(order.signal_date).tz_localize('UTC'), 'Gap', c.AMBER, 'belowBar', 'circle')]
    if trade:
        items += [c.entry_marker(trade.entry_time, 'LONG', 'Filled'),
                  c.exit_marker(trade.exit_time, trade.status, c.num(trade.profit_loss))]
    return c.compact(items)
