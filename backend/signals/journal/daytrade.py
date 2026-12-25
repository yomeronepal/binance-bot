"""Journal adapter for the 15m day-trade (market structure pullback) bot."""
import pandas as pd

from scanner.indicators.indicator_utils import calculate_ema
from scanner.strategies.daytrade_signal_engine import (
    BEARISH,
    BULLISH,
    DayTradeSignalConfig,
    DayTradeSignalEngine,
    _market_structure,
    btc_above_sma,
)

from . import common as c
from .market import CRYPTO_TIMEFRAMES, INTERVAL, candles, pick_timeframe, closed_until, crypto_bars, line, now_utc, utc, volume, window

BOT, LABEL = 'daytrade', 'Day trading (15m)'
ENTRY_BARS = 150
CHART_BEFORE, CHART_AFTER, CHART_MAX, WARMUP = 120, 24, 1400, 250
TIMEFRAMES = CRYPTO_TIMEFRAMES
INTRADAY_VWAP = ('5m', '15m', '1h')


def _config():
    """Active day-trade config as engine and DB objects.

    Returns:
        (DayTradeSignalConfig, DayTradeStrategyConfig).
    """
    from signals.models.daytrade import DayTradeStrategyConfig
    db = DayTradeStrategyConfig.get_active()
    return DayTradeSignalConfig.from_db(db), db


def load(kind, pk):
    """Signal and system paper trade for a journal request.

    Args:
        kind: 'signal' or 'trade'.
        pk: Primary key.

    Returns:
        (signal or None, trade or None).

    Raises:
        JournalNotFound: When the object does not exist.
    """
    from signals.models.daytrade import DayTradePaperTrade, DayTradeSignal
    if kind == 'signal':
        signal = DayTradeSignal.objects.filter(pk=pk).first()
        if signal is None:
            raise c.JournalNotFound()
        return signal, signal.paper_trades.filter(user__isnull=True).order_by('-created_at').first()
    trade = DayTradePaperTrade.objects.filter(pk=pk).select_related('signal').first()
    if trade is None:
        raise c.JournalNotFound()
    return trade.signal, trade


def _bar(signal):
    """Signal candle open and close times.

    Args:
        signal: DayTradeSignal.

    Returns:
        (open time, close time).
    """
    opened = utc(signal.candle_open_time)
    return opened, opened + INTERVAL[signal.entry_timeframe]


def frames_at_signal(signal, cfg):
    """15m and 1h bars exactly as the scanner saw them.

    Args:
        signal: DayTradeSignal.
        cfg: Engine config.

    Returns:
        (15m frame ending on the signal candle, closed 1h frame).
    """
    tf = signal.entry_timeframe
    opened, closed = _bar(signal)
    m15 = crypto_bars(signal.symbol, tf, opened - INTERVAL[tf] * (ENTRY_BARS - 1), opened)
    keep = cfg.trend_ema_slow + 14
    h1 = crypto_bars(signal.symbol, '1h', closed - pd.Timedelta(hours=keep + 2), closed)
    return m15, closed_until(h1, '1h', closed).tail(keep)


def btc_gate(signal, cfg):
    """BTC daily close vs its SMA on the signal day.

    Args:
        signal: DayTradeSignal.
        cfg: Engine config.

    Returns:
        (passed, BTC close, SMA) or None when the gate is off.
    """
    days = cfg.long_btc_sma_days
    if days <= 0:
        return None
    _opened, closed = _bar(signal)
    daily = closed_until(crypto_bars('BTCUSDT', '1d', closed - pd.Timedelta(days=days + 3), closed), '1d', closed)
    closes = daily['close']
    return btc_above_sma(daily, days), closes.iloc[-1], closes.iloc[-days:].mean()


def _trend_reason(h1, cfg, direction):
    """1h EMA trend check.

    Args:
        h1: Closed 1h bars.
        cfg: Engine config.
        direction: 'LONG' or 'SHORT'.

    Returns:
        Reason dict.
    """
    fast = calculate_ema(h1, cfg.trend_ema_fast).iloc[-1]
    slow = calculate_ema(h1, cfg.trend_ema_slow).iloc[-1]
    passed = fast > slow if direction == 'LONG' else fast < slow
    side = 'above' if direction == 'LONG' else 'below'
    return c.reason('1h trend', bool(passed), f'EMA{cfg.trend_ema_fast} {c.fmt(fast)} vs EMA{cfg.trend_ema_slow} {c.fmt(slow)}',
                    f'EMA{cfg.trend_ema_fast} must be {side} EMA{cfg.trend_ema_slow} on 1h', 'gate')


def _btc_reason(signal, cfg, direction):
    """BTC market gate check (longs only).

    Args:
        signal: DayTradeSignal.
        cfg: Engine config.
        direction: Trade side.

    Returns:
        Reason dict or None when the gate is off.
    """
    gate = btc_gate(signal, cfg)
    if gate is None:
        return None
    rule = f'Longs only while BTC closes above its {cfg.long_btc_sma_days}-day average'
    if direction == 'SHORT':
        return c.reason('BTC market gate', None, 'Not required for shorts', rule, 'info')
    passed, close, sma = gate
    return c.reason('BTC market gate', bool(passed), f'BTC {c.fmt(close)} vs SMA {c.fmt(sma)}', rule, 'gate')


def _structure_reason(prepared, cfg, direction):
    """Swing-structure check.

    Args:
        prepared: Prepared 15m frame.
        cfg: Engine config.
        direction: Trade side.

    Returns:
        Reason dict.
    """
    found = _market_structure(prepared, cfg.pivot_lookback)
    want = BULLISH if direction == 'LONG' else BEARISH
    text = {BULLISH: 'Higher highs and higher lows', BEARISH: 'Lower highs and lower lows'}.get(found, 'No clear swings')
    return c.reason('Market structure', found == want, text,
                    'Swings must agree with the trend (HH+HL for longs, LH+LL for shorts)', 'gate')


def _pullback_reason(cur, cfg, saved, direction):
    """Pullback into the EMA/VWAP zone.

    Args:
        cur: Signal candle with indicators.
        cfg: Engine config.
        saved: Saved condition flags.
        direction: Trade side.

    Returns:
        Reason dict.
    """
    vwap = '' if pd.isna(cur.get('vwap')) else f', VWAP {c.fmt(cur["vwap"])}'
    value = (f'Close {c.fmt(cur["close"])}, EMA{cfg.pullback_ema_fast} {c.fmt(cur["ema_fast"])}, '
             f'EMA{cfg.pullback_ema_slow} {c.fmt(cur["ema_slow"])}{vwap}')
    touch = 'dipped into' if direction == 'LONG' else 'rallied into'
    return c.reason(f'Pullback (+{cfg.weight_pullback:g})', bool(saved.get('pullback')), value,
                    f'Candle {touch} the EMA{cfg.pullback_ema_fast}/EMA{cfg.pullback_ema_slow}/VWAP zone and closed back with the trend', 'score')


def _score_reasons(cur, prev, cfg, saved, direction):
    """Volume, MACD, RSI and ADX score items.

    Args:
        cur: Signal candle.
        prev: Candle before it.
        cfg: Engine config.
        saved: Saved condition flags.
        direction: Trade side.

    Returns:
        List of reason dicts.
    """
    longs = direction == 'LONG'
    return [
        c.reason(f'Volume (+{cfg.weight_volume:g})', bool(saved.get('volume')),
                 f'{cur["volume"] / cur["vol_avg"]:.2f}x the {cfg.volume_avg_period}-bar average',
                 f'Volume above {cfg.volume_multiplier:g}x average', 'score'),
        c.reason(f'MACD momentum (+{cfg.weight_macd:g})', bool(saved.get('macd')),
                 f'Histogram {prev["macd_hist"]:.5g} → {cur["macd_hist"]:.5g}',
                 'Histogram rising' if longs else 'Histogram falling', 'score'),
        c.reason(f'RSI {cfg.rsi_period} (+{cfg.weight_rsi:g})', bool(saved.get('rsi')), f'{cur["rsi"]:.1f}',
                 f'RSI {"above" if longs else "below"} {cfg.rsi_threshold:g}', 'score'),
        c.reason(f'ADX {cfg.adx_period} (+{cfg.weight_atr:g})', bool(saved.get('adx')), f'{cur["adx"]:.1f}',
                 f'ADX at least {cfg.adx_min:g} (trend has strength)', 'score'),
    ]


def _confidence_reason(signal, cfg):
    """Total score vs the threshold.

    Args:
        signal: DayTradeSignal.
        cfg: Engine config.

    Returns:
        Reason dict.
    """
    return c.reason('Total score', signal.score >= cfg.min_score,
                    f'{signal.score:g} of {cfg.max_score:g} ({signal.confidence * 100:.0f}% confidence)',
                    f'Needs {cfg.min_score:g}+ points and {cfg.min_confidence * 100:.0f}%+ confidence', 'gate')


def reasons(signal, cfg):
    """Every check the bot ran on the signal candle.

    Args:
        signal: DayTradeSignal.
        cfg: Engine config.

    Returns:
        List of reason dicts.
    """
    m15, h1 = frames_at_signal(signal, cfg)
    prepared = DayTradeSignalEngine(cfg)._prepare_entry(m15)
    cur, prev = prepared.iloc[-1], prepared.iloc[-2]
    saved = (signal.meta or {}).get('conditions', {})
    direction = signal.direction
    items = [_trend_reason(h1, cfg, direction), _btc_reason(signal, cfg, direction),
             _structure_reason(prepared, cfg, direction), _pullback_reason(cur, cfg, saved, direction)]
    items += _score_reasons(cur, prev, cfg, saved, direction)
    if 'liquidity_sweep' in saved:
        items.append(c.reason('Liquidity sweep', bool(saved['liquidity_sweep']), 'Yes' if saved['liquidity_sweep'] else 'No',
                              'Wick through the last swing then close back inside (information)', 'info'))
    items.append(_confidence_reason(signal, cfg))
    return c.compact(items)


def summary(signal):
    """One-sentence explanation.

    Args:
        signal: DayTradeSignal.

    Returns:
        Text.
    """
    trend = 'uptrend' if signal.direction == 'LONG' else 'downtrend'
    move = 'pulled back' if signal.direction == 'LONG' else 'bounced'
    return (f'{signal.symbol} was in a 1h {trend} and on the 15m chart price {move} into its moving-average zone, '
            f'then turned back with the trend. The bot scored the setup {signal.score:g} points '
            f'({signal.confidence * 100:.0f}% confidence) and entered {signal.direction} at the candle close.')


def plan(signal, trade, cfg, db):
    """How the bot trades this signal.

    Args:
        signal: DayTradeSignal or None.
        trade: Paper trade or None.
        cfg: Engine config.
        db: DayTradeStrategyConfig.

    Returns:
        Plan dict.
    """
    entry = c.num(trade.entry_price if trade else signal.entry)
    stop = c.num(trade.initial_stop_loss if trade else signal.stop_loss)
    target = c.num(trade.tp1_price if trade else signal.tp1)
    risk = abs(entry - stop)
    notional = float(db.margin_per_trade) * db.leverage
    return {
        'entry_type': 'Market order at the close of the signal candle',
        'entry': entry, 'stop': stop, 'targets': [{'label': 'Take profit', 'price': target, 'r': abs(target - entry) / risk}],
        'rr': abs(target - entry) / risk,
        'stop_rule': f'Fixed {cfg.sl_percentage:g}% from entry',
        'target_rule': f'Fixed {cfg.tp_percentage:g}% from entry (one exit, no scaling out)',
        'sizing': f'${float(db.margin_per_trade):,.0f} margin × {db.leverage}x = ${notional:,.0f} position',
        'risk_amount': notional * risk / entry,
        'management': ['Exit the whole position at the stop or the target', 'No breakeven move or trailing stop',
                       f'At most {db.max_open_same_direction or "unlimited"} open trades in one direction'],
        'invalidation': [f'Signal expires after {cfg.signal_expiry_hours}h if not taken',
                         f'New trades pause {db.pause_hours}h after {db.pause_after_losses} losses in a row',
                         'Skipped while the daily loss breaker is active'],
    }


def position(trade):
    """Position numbers of the paper trade.

    Args:
        trade: DayTradePaperTrade or None.

    Returns:
        Position dict or None.
    """
    if trade is None or trade.status in ('PENDING', 'CANCELLED'):
        return None
    return c.position_block({
        'direction': trade.direction, 'symbol': trade.symbol, 'status': trade.status,
        'entry': c.num(trade.entry_price), 'stop': c.num(trade.stop_loss), 'initial_stop': c.num(trade.initial_stop_loss),
        'target': c.num(trade.tp1_price), 'quantity': c.num(trade.quantity), 'risk_amount': None,
        'entry_time': trade.entry_time, 'exit_price': c.num(trade.exit_price), 'exit_time': trade.exit_time,
        'profit_loss': c.num(trade.profit_loss), 'fees': c.num(trade.fees_paid), 'funding': None,
        'notional': c.num(trade.quantity) * c.num(trade.entry_price) if trade.quantity else None,
        'skip_reason': trade.skip_reason,
    })


def timeline(signal, trade):
    """Signal → entry → exit events.

    Args:
        signal: DayTradeSignal or None.
        trade: Paper trade or None.

    Returns:
        List of events.
    """
    items = []
    if signal:
        items.append(c.event(_bar(signal)[1], 'Signal candle closed', f'{signal.direction} @ {c.fmt(signal.entry)}'))
    if trade:
        items.append(c.event(trade.entry_time, 'Entered', f'{c.fmt(trade.entry_price)}'))
        items.append(c.event(trade.exit_time, f'Closed ({trade.status.replace("CLOSED_", "")})',
                             f'{c.fmt(trade.exit_price)} · P/L {c.fmt(trade.profit_loss, 2)}'))
    return c.compact(items)


def document(kind, pk):
    """Full journal document.

    Args:
        kind: 'signal' or 'trade'.
        pk: Primary key.

    Returns:
        Journal dict.
    """
    signal, trade = load(kind, pk)
    cfg, db = _config()
    src = trade or signal
    why = reasons(signal, cfg) if signal else []
    return {
        'bot': BOT, 'bot_label': LABEL, 'kind': kind, 'id': pk,
        'symbol': src.symbol, 'direction': src.direction, 'timeframe': signal.entry_timeframe if signal else '15m',
        'status': trade.status if trade else signal.status,
        'signal_time': _bar(signal)[1].isoformat() if signal else None,
        'summary': summary(signal) if signal else 'This trade has no stored signal.',
        'reasons': why,
        'reasons_note': 'Pass/fail as recorded by the bot; values recomputed from the same Binance candles.',
        'plan': plan(signal, trade, cfg, db) if (signal or trade) else None,
        'position': position(trade),
        'timeline': timeline(signal, trade),
        'related': {'signal_id': signal.id if signal else None, 'trade_id': trade.id if trade else None},
    }


def _h1_overlay(symbol, cfg, start, end, index, bar):
    """1h EMA trend lines stepped onto the chart bars.

    Args:
        symbol: Futures symbol.
        cfg: Engine config.
        start: First chart bar.
        end: Last chart bar.
        index: Chart bar open times to align on.
        bar: Chart bar length.

    Returns:
        (fast EMA series, slow EMA series).
    """
    h1 = crypto_bars(symbol, '1h', start - pd.Timedelta(hours=cfg.trend_ema_slow * 3), end)
    close_idx = h1.index + INTERVAL['1h']
    fast = pd.Series(calculate_ema(h1, cfg.trend_ema_fast).values, index=close_idx)
    slow = pd.Series(calculate_ema(h1, cfg.trend_ema_slow).values, index=close_idx)
    return step_align(fast, index, bar), step_align(slow, index, bar)


def step_align(series, index, bar=INTERVAL['15m']):
    """Hold each 1h value until the next 1h close on chart bars.

    Args:
        series: Values keyed by 1h close time.
        index: Chart bar open times.
        bar: Chart bar length.

    Returns:
        Series on ``index`` (value known at each bar's close).
    """
    closes = index + bar
    held = series.reindex(series.index.union(closes)).ffill().reindex(closes)
    return pd.Series(held.values, index=index)


def chart(kind, pk, tf=None):
    """Candles, the bot's indicators, levels and markers.

    Args:
        kind: 'signal' or 'trade'.
        pk: Primary key.
        tf: Chart timeframe; None uses the signal's own.

    Returns:
        Chart dict.
    """
    signal, trade = load(kind, pk)
    cfg, _db = _config()
    tf = pick_timeframe(tf, signal.entry_timeframe if signal else '15m')
    bar = INTERVAL[tf]
    symbol = (trade or signal).symbol
    anchor = _bar(signal)[0] if signal else utc(trade.entry_time)
    start, end_at = _chart_span(anchor, trade, bar)
    raw = crypto_bars(symbol, tf, start - bar * WARMUP, end_at)
    view = window(DayTradeSignalEngine(cfg)._prepare_entry(raw), start, end_at)
    fast, slow = _h1_overlay(symbol, cfg, start, end_at, view.index, bar)
    return {
        'timeframe': tf, 'timeframes': list(TIMEFRAMES),
        'candles': candles(view), 'volume': volume(view),
        'overlays': _overlays(view, cfg, tf) + [
            line('h1_fast', f'1h EMA {cfg.trend_ema_fast}', '#84cc16', fast, width=2),
            line('h1_slow', f'1h EMA {cfg.trend_ema_slow}', '#f43f5e', slow, width=2),
        ],
        'panes': _panes(view, cfg),
        'levels': _levels(signal, trade),
        'markers': _markers(signal, trade),
        'zones': [],
        'focus_time': c.epoch(anchor),
    }


def _chart_span(anchor, trade, bar):
    """First and last bar times shown around the signal.

    Args:
        anchor: Signal bar or entry time.
        trade: Paper trade or None.
        bar: Chart bar length.

    Returns:
        (start, end) timestamps.
    """
    end_at = utc(trade.exit_time) + bar * CHART_AFTER if trade and trade.exit_time else now_utc()
    end_at = min(end_at, anchor + bar * CHART_MAX, now_utc())
    return anchor - bar * CHART_BEFORE, end_at


def _overlays(view, cfg, tf):
    """Pullback EMAs, plus the daily VWAP on intraday charts.

    Args:
        view: Prepared chart frame.
        cfg: Engine config.
        tf: Chart timeframe.

    Returns:
        Overlay list.
    """
    items = [c.line_or(view, 'ema_fast', f'EMA {cfg.pullback_ema_fast}', c.AMBER),
             c.line_or(view, 'ema_slow', f'EMA {cfg.pullback_ema_slow}', c.PURPLE)]
    if tf in INTRADAY_VWAP:
        items.append(c.line_or(view, 'vwap', 'VWAP (daily)', '#06b6d4', dashed=True))
    return items


def _panes(view, cfg):
    """RSI, MACD histogram and ADX panes.

    Args:
        view: Prepared chart frame.
        cfg: Engine config.

    Returns:
        Pane list.
    """
    return [
        {'id': 'rsi', 'label': f'RSI {cfg.rsi_period}', 'series': [line('rsi', 'RSI', '#a78bfa', view['rsi'])],
         'levels': [{'price': cfg.rsi_threshold, 'label': f'{cfg.rsi_threshold:g}'}]},
        {'id': 'macd', 'label': 'MACD histogram', 'series': [line('macd', 'Hist', '#60a5fa', view['macd_hist'], type='histogram')],
         'levels': [{'price': 0, 'label': '0'}]},
        {'id': 'adx', 'label': f'ADX {cfg.adx_period}', 'series': [line('adx', 'ADX', '#f97316', view['adx'])],
         'levels': [{'price': cfg.adx_min, 'label': f'{cfg.adx_min:g}'}]},
    ]


def _levels(signal, trade):
    """Entry, stop and target lines.

    Args:
        signal: DayTradeSignal or None.
        trade: Paper trade or None.

    Returns:
        Level list.
    """
    src_entry = trade.entry_price if trade else signal.entry
    stop = trade.stop_loss if trade else signal.stop_loss
    target = trade.tp1_price if trade else signal.tp1
    return c.compact([c.level(src_entry, 'Entry', c.BLUE), c.level(stop, 'Stop', c.RED),
                      c.level(target, 'Target', c.GREEN),
                      c.level(trade.exit_price if trade else None, 'Exit', c.GRAY, dashed=True)])


def _markers(signal, trade):
    """Signal, entry and exit markers.

    Args:
        signal: DayTradeSignal or None.
        trade: Paper trade or None.

    Returns:
        Marker list.
    """
    items = []
    if signal:
        side = 'belowBar' if signal.direction == 'LONG' else 'aboveBar'
        items.append(c.marker(_bar(signal)[0], 'Signal', c.AMBER, side, 'circle'))
    if trade and trade.status not in ('PENDING', 'CANCELLED'):
        items.append(c.entry_marker(trade.entry_time, trade.direction))
        items.append(c.exit_marker(trade.exit_time, trade.status, c.num(trade.profit_loss)))
    return c.compact(items)
