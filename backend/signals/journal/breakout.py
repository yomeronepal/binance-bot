"""Journal adapter for the 15m breakout-retest bot."""
import pandas as pd

from scanner.strategies.breakout_retest_engine import BAR_15M, prepare

from . import common as c
from .market import (
    CRYPTO_TIMEFRAMES, INTERVAL, candles, closed_until, crypto_bars, line, now_utc, pick_timeframe, utc,
    volume, window,
)

BOT, LABEL = 'breakout', 'Breakout retest (15m)'
SCAN_15M, SCAN_1H, SCAN_1D = 300, 1000, 80
CHART_BEFORE, CHART_AFTER, CHART_MAX = 100, 24, 1400
TIMEFRAMES = CRYPTO_TIMEFRAMES


def _config():
    """Breakout config row and its rule parameters.

    Returns:
        (BreakoutRetestConfig, BreakoutParams).
    """
    from scanner.tasks.breakout_retest_scanner import params_for
    from signals.models.breakout_retest import BreakoutRetestConfig
    config = BreakoutRetestConfig.get_active()
    return config, params_for(config)


def load(kind, pk):
    """Setup and paper trade for a journal request.

    Args:
        kind: 'signal' (setup) or 'trade'.
        pk: Primary key.

    Returns:
        (setup or None, trade or None).

    Raises:
        JournalNotFound: When the object does not exist.
    """
    from signals.models.breakout_retest import BreakoutRetestPaperTrade, BreakoutRetestSetup
    if kind == 'signal':
        setup = BreakoutRetestSetup.objects.filter(pk=pk).first()
        if setup is None:
            raise c.JournalNotFound()
        return setup, BreakoutRetestPaperTrade.objects.filter(setup=setup).first()
    trade = BreakoutRetestPaperTrade.objects.filter(pk=pk).select_related('setup').first()
    if trade is None:
        raise c.JournalNotFound()
    return trade.setup, trade


def prepared_bars(setup, params):
    """15m bars with trend, BTC regime and indicators up to confirmation.

    Args:
        setup: BreakoutRetestSetup.
        params: Rule parameters.

    Returns:
        Prepared frame (column ``ct`` = bar close time).
    """
    confirm = utc(setup.confirm_time)
    m15 = crypto_bars(setup.symbol, '15m', confirm - BAR_15M * SCAN_15M, confirm - BAR_15M)
    h1 = crypto_bars(setup.symbol, '1h', confirm - pd.Timedelta(hours=SCAN_1H), confirm)
    daily = crypto_bars('BTCUSDT', '1d', confirm - pd.Timedelta(days=SCAN_1D), confirm)
    return prepare(m15, closed_until(h1, '1h', confirm), closed_until(daily, '1d', confirm), params)


def _row(m, close_time):
    """Bar with a given close time.

    Args:
        m: Prepared frame.
        close_time: Bar close time.

    Returns:
        Row (Series) or None.
    """
    hit = m[m['ct'] == utc(close_time)]
    return None if hit.empty else hit.iloc[0]


def _h1_values(setup, when):
    """1h close, EMA50 and EMA200 as of a time.

    Args:
        setup: BreakoutRetestSetup.
        when: Cut-off time.

    Returns:
        (close, ema50, ema200).
    """
    h1 = closed_until(crypto_bars(setup.symbol, '1h', utc(when) - pd.Timedelta(hours=SCAN_1H), when), '1h', when)
    close = h1['close']
    return close.iloc[-1], close.ewm(span=50, adjust=False).mean().iloc[-1], close.ewm(span=200, adjust=False).mean().iloc[-1]


def _trend_reason(setup, when, label):
    """1h trend agreement at a moment.

    Args:
        setup: BreakoutRetestSetup.
        when: Time of the check.
        label: Reason label.

    Returns:
        Reason dict.
    """
    close, e50, e200 = _h1_values(setup, when)
    longs = setup.direction == 'LONG'
    passed = (close > e200 and e50 > e200) if longs else (close < e200 and e50 < e200)
    rule = 'Close and EMA50 above EMA200 on 1h' if longs else 'Close and EMA50 below EMA200 on 1h'
    return c.reason(label, bool(passed), f'Close {c.fmt(close)}, EMA50 {c.fmt(e50)}, EMA200 {c.fmt(e200)}', rule, 'gate')


def _btc_reason(setup, brk, params):
    """BTC regime gate for longs.

    Args:
        setup: BreakoutRetestSetup.
        brk: Breakout row or None.
        params: Rule parameters.

    Returns:
        Reason dict.
    """
    rule = 'Longs only while BTC closed above its 50-day average yesterday'
    if setup.direction == 'SHORT' or not params.btc_gate_longs:
        return c.reason('BTC market gate', None, 'Not required', rule, 'info')
    regime = None if brk is None else brk['btc']
    passed = None if regime is None or pd.isna(regime) else bool(regime > 0)
    return c.reason('BTC market gate', passed, {True: 'BTC above its 50-day average', False: 'BTC below it'}.get(passed, 'Unknown'), rule, 'gate')


def _breakout_reasons(setup, brk, params):
    """Range break and volume on the breakout candle.

    Args:
        setup: BreakoutRetestSetup.
        brk: Breakout row or None.
        params: Rule parameters.

    Returns:
        List of reason dicts.
    """
    if brk is None:
        return [c.reason('Breakout candle', True, f'Level {c.fmt(setup.level)}', 'Candle data unavailable', 'gate')]
    longs = setup.direction == 'LONG'
    edge = 'high' if longs else 'low'
    passed = brk['close'] > float(setup.level) if longs else brk['close'] < float(setup.level)
    return [
        c.reason('Range breakout', bool(passed), f'Close {c.fmt(brk["close"])} vs {params.lookback}-bar {edge} {c.fmt(setup.level)}',
                 f'15m candle closes {"above" if longs else "below"} the prior {params.lookback}-bar {edge}', 'gate'),
        c.reason('Breakout volume', bool(brk['volume'] > brk['vavg']), f'{brk["volume"] / brk["vavg"]:.2f}x the 20-bar average',
                 'Volume above its 20-bar average', 'gate'),
    ]


def _retest_reasons(setup, m, brk_ct, conf, params):
    """Retest touch, hold and confirmation candle.

    Args:
        setup: BreakoutRetestSetup.
        m: Prepared frame.
        brk_ct: Breakout close time.
        conf: Confirmation row or None.
        params: Rule parameters.

    Returns:
        List of reason dicts.
    """
    lvl, atr, longs = float(setup.level), float(setup.atr), setup.direction == 'LONG'
    after = m[(m['ct'] > brk_ct) & (m['ct'] <= (conf['ct'] if conf is not None else brk_ct))]
    nearest = after['low'].min() if longs else after['high'].max()
    worst = after['close'].min() if longs else after['close'].max()
    bars = len(after)
    items = [
        c.reason('Retest of the level', True, f'Came back to {c.fmt(nearest)} ({bars} bars after the break)',
                 f'Within {params.retest_bars} bars, price returns to within {params.touch_atr:g} ATR of {c.fmt(lvl)}', 'gate'),
        c.reason('Level held', True, f'Worst close {c.fmt(worst)}',
                 f'No close more than {params.fail_atr:g} ATR back through the level', 'gate'),
    ]
    if conf is not None:
        candle = 'Bullish' if conf['close'] > conf['open'] else 'Bearish'
        items.append(c.reason('Confirmation candle', True, f'{candle} candle closed at {c.fmt(conf["close"])}',
                              f'A {"bullish" if longs else "bearish"} candle closes back beyond the level', 'gate'))
    ext = abs(float(setup.trigger_price) - lvl) / atr if atr else 0
    items.append(c.reason('Not extended', ext <= params.max_extension_atr, f'Trigger {ext:.2f} ATR from the level',
                          f'Entry trigger within {params.max_extension_atr:g} ATR of the level', 'gate'))
    return items


def reasons(setup, params):
    """Every check the bot ran from breakout to confirmation.

    Args:
        setup: BreakoutRetestSetup.
        params: Rule parameters.

    Returns:
        List of reason dicts.
    """
    m = prepared_bars(setup, params)
    brk, conf = _row(m, setup.breakout_time), _row(m, setup.confirm_time)
    brk_ct = brk['ct'] if brk is not None else m['ct'].iloc[0]
    items = [_trend_reason(setup, setup.breakout_time, '1h trend at breakout'), _btc_reason(setup, brk, params)]
    items += _breakout_reasons(setup, brk, params)
    items += _retest_reasons(setup, m, brk_ct, conf, params)
    items.append(_trend_reason(setup, setup.confirm_time, '1h trend at confirmation'))
    if setup.skip_reason:
        items.append(c.reason('Taken by the bot', False, setup.skip_reason.replace('_', ' '), 'Guards: open trade, daily stop, duplicate level', 'info'))
    return items


def summary(setup):
    """One-sentence explanation.

    Args:
        setup: BreakoutRetestSetup.

    Returns:
        Text.
    """
    longs = setup.direction == 'LONG'
    return (f'{setup.symbol} broke {"above" if longs else "below"} its 20-bar range at {c.fmt(setup.level)} on rising volume '
            f'in the direction of the 1h trend, came back to test that level, held it, and printed a '
            f'{"bullish" if longs else "bearish"} confirmation candle. The bot placed a stop order at '
            f'{c.fmt(setup.trigger_price)} to join the move if price breaks the confirmation candle.')


def plan(setup, trade, config, params):
    """How the bot trades this setup.

    Args:
        setup: BreakoutRetestSetup or None.
        trade: Paper trade or None.
        config: BreakoutRetestConfig.
        params: Rule parameters.

    Returns:
        Plan dict.
    """
    entry = c.num(trade.entry_price if trade else setup.trigger_price)
    side = 1 if (trade or setup).direction == 'LONG' else -1
    stop = c.num(trade.stop_loss) if trade else _planned_stop(setup, params, entry)
    target = c.num(trade.take_profit) if trade else entry + side * params.rr * abs(entry - stop)
    return {
        'entry_type': f'{"Buy" if side > 0 else "Sell"} stop order at the confirmation candle\'s {"high" if side > 0 else "low"}, valid {params.entry_bars} bars',
        'entry': entry, 'stop': stop, 'targets': [{'label': 'Take profit', 'price': target, 'r': params.rr}],
        'rr': params.rr,
        'stop_rule': f'Past the retest swing by {params.buffer_atr:g} ATR, at least {params.min_stop_pct:g}% from the fill',
        'target_rule': f'{params.rr:g}R as a resting limit order',
        'sizing': f'{config.risk_per_trade_pct:g}% of equity risked per trade, {config.leverage}x leverage',
        'risk_amount': c.num(trade.risk_amount) if trade else float(config.account_equity) * config.risk_per_trade_pct / 100,
        'management': ['Exit at the stop or the target', f'Time exit after {config.max_hold_hours}h', 'No breakeven move'],
        'invalidation': [f'Order cancelled if not filled within {params.entry_bars} bars',
                         f'No new trades after {config.daily_stop_losses} losses or {config.daily_stop_r:g}R lost in a day',
                         'One trade per coin at a time'],
    }


def _planned_stop(setup, params, entry):
    """Stop the bot would use if the order fills at the trigger.

    Args:
        setup: BreakoutRetestSetup.
        params: Rule parameters.
        entry: Trigger price.

    Returns:
        Stop price.
    """
    from scanner.strategies.breakout_retest_engine import widen_stop
    side = 1 if setup.direction == 'LONG' else -1
    return widen_stop(side, entry, float(setup.structure_stop), params.min_stop_pct)


def position(trade):
    """Position numbers of the paper trade.

    Args:
        trade: BreakoutRetestPaperTrade or None.

    Returns:
        Position dict or None.
    """
    if trade is None:
        return None
    return c.position_block({
        'direction': trade.direction, 'symbol': trade.symbol, 'status': trade.status,
        'entry': c.num(trade.entry_price), 'stop': c.num(trade.stop_loss), 'target': c.num(trade.take_profit),
        'quantity': c.num(trade.quantity), 'risk_amount': c.num(trade.risk_amount), 'notional': c.num(trade.notional),
        'entry_time': trade.entry_time, 'exit_price': c.num(trade.exit_price), 'exit_time': trade.exit_time,
        'profit_loss': c.num(trade.profit_loss), 'fees': c.num(trade.fees_paid), 'funding': c.num(trade.funding_paid),
    })


def timeline(setup, trade):
    """Breakout → confirmation → fill → exit events.

    Args:
        setup: BreakoutRetestSetup or None.
        trade: Paper trade or None.

    Returns:
        List of events.
    """
    items = []
    if setup:
        items += [c.event(setup.breakout_time, 'Range breakout', f'Level {c.fmt(setup.level)}'),
                  c.event(setup.confirm_time, 'Retest confirmed', f'Stop order at {c.fmt(setup.trigger_price)}')]
        if setup.status in ('EXPIRED', 'SKIPPED'):
            items.append(c.event(setup.valid_until if setup.status == 'EXPIRED' else setup.confirm_time,
                                 setup.status.title(), setup.skip_reason.replace('_', ' ')))
    if trade:
        items += [c.event(trade.entry_time, 'Filled', c.fmt(trade.entry_price)),
                  c.event(trade.exit_time, f'Closed ({trade.status.replace("CLOSED_", "")})',
                          f'{c.fmt(trade.exit_price)} · {float(trade.r_multiple):+.2f}R')]
    return c.compact(items)


def document(kind, pk):
    """Full journal document.

    Args:
        kind: 'signal' or 'trade'.
        pk: Primary key.

    Returns:
        Journal dict.
    """
    setup, trade = load(kind, pk)
    return build_document(kind, pk, setup, trade)


def build_document(kind, pk, setup, trade):
    """Journal document from loaded objects.

    Args:
        kind: 'signal' or 'trade'.
        pk: Primary key.
        setup: Setup or None.
        trade: Trade or None.

    Returns:
        Journal dict.
    """
    config, params = _config()
    src = trade or setup
    return {
        'bot': BOT, 'bot_label': LABEL, 'kind': kind, 'id': pk,
        'symbol': src.symbol, 'direction': src.direction, 'timeframe': '15m',
        'status': trade.status if trade else setup.status,
        'signal_time': utc(setup.confirm_time).isoformat() if setup else None,
        'summary': summary(setup) if setup else 'This trade has no stored setup.',
        'reasons': reasons(setup, params) if setup else [],
        'reasons_note': 'Recomputed from the same Binance candles the bot scanned.',
        'plan': plan(setup, trade, config, params),
        'position': position(trade),
        'timeline': timeline(setup, trade),
        'related': {'signal_id': setup.id if setup else None, 'trade_id': trade.id if trade else None},
    }


def chart(kind, pk, tf=None):
    """Candles, range lines, 1h trend EMAs, levels and markers.

    Args:
        kind: 'signal' or 'trade'.
        pk: Primary key.
        tf: Chart timeframe; None uses 15m.

    Returns:
        Chart dict.
    """
    setup, trade = load(kind, pk)
    return build_chart(setup, trade, tf)


def _chart_span(anchor, trade, bar):
    """First and last bar times shown around the setup.

    Args:
        anchor: Breakout or entry time.
        trade: Trade or None.
        bar: Chart bar length.

    Returns:
        (start, end) timestamps.
    """
    end_at = utc(trade.exit_time) + bar * CHART_AFTER if trade and trade.exit_time else now_utc()
    end_at = min(end_at, anchor + bar * CHART_MAX, now_utc())
    return anchor - bar * CHART_BEFORE, end_at


def _h1_trend(symbol, start, end_at, index, bar):
    """1h EMA 50 and 200 stepped onto the chart bars.

    Args:
        symbol: Futures symbol.
        start: First chart bar.
        end_at: Last chart bar.
        index: Chart bar open times.
        bar: Chart bar length.

    Returns:
        (EMA 50 series, EMA 200 series).
    """
    from .daytrade import step_align
    h1 = crypto_bars(symbol, '1h', start - pd.Timedelta(hours=700), end_at)
    close_idx = h1.index + pd.Timedelta(hours=1)
    e50 = pd.Series(h1['close'].ewm(span=50, adjust=False).mean().values, index=close_idx)
    e200 = pd.Series(h1['close'].ewm(span=200, adjust=False).mean().values, index=close_idx)
    return step_align(e50, index, bar), step_align(e200, index, bar)


def build_chart(setup, trade, tf=None):
    """Chart payload from loaded objects.

    Args:
        setup: Setup or None.
        trade: Trade or None.
        tf: Chart timeframe; None uses 15m.

    Returns:
        Chart dict.
    """
    _config_row, params = _config()
    tf = pick_timeframe(tf, '15m')
    bar = INTERVAL[tf]
    symbol = (trade or setup).symbol
    anchor = utc(setup.breakout_time) if setup else utc(trade.entry_time)
    start, end_at = _chart_span(anchor, trade, bar)
    m = crypto_bars(symbol, tf, start - bar * 40, end_at).copy()
    m['hh'] = m['high'].rolling(params.lookback).max().shift()
    m['ll'] = m['low'].rolling(params.lookback).min().shift()
    m['vavg'] = m['volume'].rolling(20).mean().shift()
    view = window(m, start, end_at)
    e50, e200 = _h1_trend(symbol, start, end_at, view.index, bar)
    return {
        'timeframe': tf, 'timeframes': list(TIMEFRAMES), 'candles': candles(view), 'volume': volume(view),
        'overlays': [
            line('hh', f'{params.lookback}-bar high', '#22d3ee', view['hh'], dashed=True),
            line('ll', f'{params.lookback}-bar low', '#f472b6', view['ll'], dashed=True),
            line('h1_50', '1h EMA 50', '#84cc16', e50, width=2),
            line('h1_200', '1h EMA 200', '#f43f5e', e200, width=2),
        ],
        'panes': [{'id': 'vol', 'label': 'Volume vs 20-bar average', 'series': [
            {'id': 'v', 'label': 'Volume', 'color': '#64748b', 'type': 'histogram', 'data': volume(view)},
            line('vavg', '20-bar avg', '#f59e0b', view['vavg'])], 'levels': []}],
        'levels': _levels(setup, trade, params),
        'markers': _markers(setup, trade),
        'zones': [],
        'focus_time': c.epoch(anchor),
    }


def _levels(setup, trade, params):
    """Breakout level, trigger, stop and target lines.

    Args:
        setup: Setup or None.
        trade: Trade or None.
        params: Rule parameters.

    Returns:
        Level list.
    """
    p = plan(setup, trade, _config()[0], params)
    return c.compact([
        c.level(setup.level if setup else None, 'Breakout level', c.AMBER, dashed=True),
        c.level(p['entry'], 'Entry' if trade else 'Trigger', c.BLUE),
        c.level(p['stop'], 'Stop', c.RED), c.level(p['targets'][0]['price'], 'Target', c.GREEN),
        c.level(trade.exit_price if trade else None, 'Exit', c.GRAY, dashed=True),
    ])


def _markers(setup, trade):
    """Breakout, confirmation, fill and exit markers.

    Args:
        setup: Setup or None.
        trade: Trade or None.

    Returns:
        Marker list.
    """
    items = []
    if setup:
        side = 'belowBar' if setup.direction == 'LONG' else 'aboveBar'
        items += [c.marker(utc(setup.breakout_time) - BAR_15M, 'Breakout', c.AMBER, side, 'square'),
                  c.marker(utc(setup.confirm_time) - BAR_15M, 'Confirm', c.PURPLE, side, 'circle')]
    if trade:
        items += [c.entry_marker(trade.entry_time, trade.direction),
                  c.exit_marker(trade.exit_time, trade.status, c.num(trade.profit_loss))]
    return c.compact(items)
