"""Celery tasks for the breakout-retest paper engine.

scan_breakout_retest: after each 15m close, find retests confirmed on the
last closed bar and store each as a PENDING setup (a resting stop order).
monitor_breakout_retest: every minute, walk the new closed 1m bars to fill
pending setups, then manage open trades to stop, target or time exit,
the same way the backtest does (stop wins a tie, gaps fill at the open,
target is a maker limit). Gated by BreakoutRetestConfig.enabled; paper
only, never sends orders.
"""
import asyncio
import logging
from datetime import timedelta, timezone as dt_timezone
from decimal import Decimal

from celery import shared_task
from django.core.cache import cache
from django.db.models import Sum
from django.utils import timezone

from scanner.indicators.indicator_utils import klines_to_dataframe
from scanner.services.binance_futures_client import BinanceFuturesClient
from scanner.services.overlay_inputs import btc_daily_closes, funding_events
from scanner.strategies.breakout_retest_engine import (
    BAR_15M,
    BreakoutParams,
    exit_on_bar,
    latest_setups,
    prepare,
    stop_fill_price,
    widen_stop,
)
from scanner.strategies.daytrade_overlays import overlay_meta

logger = logging.getLogger(__name__)

SCAN_LOCK_KEY = 'breakout_retest_scan_lock'
MONITOR_LOCK_KEY = 'breakout_retest_monitor_lock'
LOCK_TTL = 240
LIMIT_15M = 300
LIMIT_1H = 1000
LIMIT_1D = 80
LIMIT_1M = 1000
ONE_MINUTE = timedelta(minutes=1)


def params_for(config):
    """Rule parameters from the config row.

    Args:
        config: ``BreakoutRetestConfig``.

    Returns:
        ``BreakoutParams``.
    """
    return BreakoutParams(
        lookback=config.lookback, retest_bars=config.retest_bars,
        entry_bars=config.entry_bars, min_stop_pct=config.min_stop_pct,
        rr=config.rr, btc_gate_longs=config.btc_gate_longs,
    )


def aware(ts):
    """Naive UTC pandas timestamp as an aware datetime.

    Args:
        ts: ``pd.Timestamp`` without tz.

    Returns:
        ``datetime`` in UTC.
    """
    return ts.to_pydatetime().replace(tzinfo=dt_timezone.utc)


def closed_only(df, now):
    """Drop candles that have not closed yet.

    Args:
        df: Frame from ``klines_to_dataframe``.
        now: Current aware datetime.

    Returns:
        Frame of closed candles.
    """
    cutoff = now.astimezone(dt_timezone.utc).replace(tzinfo=None)
    return df[df['close_time'] < cutoff]


async def _symbol_frames(client, symbols):
    """15m and 1h frames per symbol, skipping symbols that fail.

    Args:
        client: Open BinanceFuturesClient.
        symbols: Symbols to fetch.

    Returns:
        Dict of symbol to (m15, h1) frames.
    """
    out = {}
    for symbol in symbols:
        try:
            m15 = await client.get_klines(symbol, interval='15m', limit=LIMIT_15M)
            h1 = await client.get_klines(symbol, interval='1h', limit=LIMIT_1H)
        except Exception as exc:
            logger.warning("Breakout klines failed for %s: %s", symbol, exc)
            continue
        if m15 and h1:
            out[symbol] = (klines_to_dataframe(m15), klines_to_dataframe(h1))
    return out


async def _overlay_inputs(client, symbols):
    """BTC daily closes and funding history for the overlay tags.

    Args:
        client: Open BinanceFuturesClient.
        symbols: Symbols scanned this run.

    Returns:
        Dict with 'btc_closes' and 'funding' (empty on failure).
    """
    try:
        return {'btc_closes': await btc_daily_closes(client),
                'funding': await funding_events(client, symbols)}
    except Exception as exc:
        logger.warning("Breakout overlay inputs failed: %s", exc)
        return {'btc_closes': [], 'funding': {}}


async def _scan_frames(symbols):
    """Klines per symbol, BTC daily klines and overlay inputs.

    Args:
        symbols: Symbols to fetch.

    Returns:
        (dict of symbol to (m15, h1) frames, BTC daily frame or None,
        overlay inputs dict).
    """
    async with BinanceFuturesClient() as client:
        daily = await client.get_klines('BTCUSDT', interval='1d', limit=LIMIT_1D)
        out = await _symbol_frames(client, symbols)
        inputs = await _overlay_inputs(client, symbols)
    return out, (klines_to_dataframe(daily) if daily else None), inputs


def overlay_tags(symbol, direction, inputs, config, now):
    """Funding and volatility tags for one new setup.

    Args:
        symbol: Futures symbol.
        direction: 'LONG' or 'SHORT'.
        inputs: Dict from ``_overlay_inputs``.
        config: ``BreakoutRetestConfig``.
        now: Aware scan time.

    Returns:
        Meta dict, or {} when the tags cannot be computed.
    """
    try:
        return overlay_meta(direction, inputs['funding'].get(symbol), inputs['btc_closes'], now,
                            enforce_funding=config.funding_filter_enabled)
    except Exception as exc:
        logger.warning("Breakout overlay tags failed for %s: %s", symbol, exc)
        return {}


def has_open_trade(symbol):
    """True when the symbol already has an open trade.

    Args:
        symbol: Futures symbol.

    Returns:
        Whether a trade is open.
    """
    from signals.models.breakout_retest import BreakoutRetestPaperTrade
    return BreakoutRetestPaperTrade.objects.filter(symbol=symbol, status='OPEN').exists()


def setup_skip_reason(symbol, direction, level):
    """Why a new setup cannot become an order, or '' when it can.

    Args:
        symbol: Futures symbol.
        direction: 'LONG' or 'SHORT'.
        level: Broken level (Decimal).

    Returns:
        Skip reason string.
    """
    from signals.models.breakout_retest import BreakoutRetestSetup
    if has_open_trade(symbol):
        return 'symbol_busy'
    setups = BreakoutRetestSetup.objects.filter(symbol=symbol)
    if setups.filter(status='PENDING').exists():
        return 'pending_exists'
    if setups.filter(status='FILLED', direction=direction, level=level).exists():
        return 'level_traded'
    return ''


def record_setup(symbol, order, config, tags=None):
    """Store one confirmed retest as a PENDING or SKIPPED setup.

    Args:
        symbol: Futures symbol.
        order: Order dict from ``latest_setups``.
        config: ``BreakoutRetestConfig``.
        tags: Overlay meta for the setup; its ``skip_reason`` (set only
            when the funding filter is enforced) skips the setup.

    Returns:
        (setup, created flag).
    """
    from signals.models.breakout_retest import BreakoutRetestSetup
    direction = 'LONG' if order['side'] > 0 else 'SHORT'
    level = Decimal(str(order['level'])).quantize(Decimal('0.00000001'))
    start = aware(order['start'])
    tags = tags or {}
    reason = setup_skip_reason(symbol, direction, level) or tags.get('skip_reason', '')
    return BreakoutRetestSetup.objects.get_or_create(
        symbol=symbol, breakout_time=aware(order['breakout_time']),
        defaults={
            'direction': direction, 'confirm_time': start, 'level': level,
            'trigger_price': Decimal(str(order['trigger'])),
            'structure_stop': Decimal(str(order['stop'])),
            'atr': Decimal(str(order['atr'])),
            'valid_until': start + BAR_15M.to_pytimedelta() * config.entry_bars,
            'checked_until': start,
            'status': 'SKIPPED' if reason else 'PENDING',
            'skip_reason': reason,
            'meta': tags,
        },
    )


def run_scan():
    """Evaluate every symbol and record new setups.

    Returns:
        Summary dict.
    """
    from signals.models.breakout_retest import BreakoutRetestConfig
    config = BreakoutRetestConfig.get_active()
    if not config.enabled:
        return {'skipped': 'disabled'}
    now, params = timezone.now(), params_for(config)
    frames, daily, inputs = asyncio.run(_scan_frames(config.scan_symbols()))
    if daily is None:
        return {'skipped': 'no_btc_daily'}
    daily = closed_only(daily, now)
    created = 0
    for symbol, (m15, h1) in frames.items():
        m = prepare(closed_only(m15, now), closed_only(h1, now), daily, params)
        for order in latest_setups(m, params):
            direction = 'LONG' if order['side'] > 0 else 'SHORT'
            tags = overlay_tags(symbol, direction, inputs, config, now)
            _setup, is_new = record_setup(symbol, order, config, tags)
            created += int(is_new)
    logger.info("Breakout scan: %d symbols, %d new setups", len(frames), created)
    return {'symbols': len(frames), 'created': created}


@shared_task(name='scanner.tasks.breakout_retest_scanner.scan_breakout_retest', bind=True, max_retries=0)
def scan_breakout_retest(self):
    """Run the breakout-retest scan once, guarded by a Redis lock.

    Returns:
        Summary dict.
    """
    if not cache.add(SCAN_LOCK_KEY, '1', timeout=LOCK_TTL):
        return {'skipped': 'locked'}
    try:
        return run_scan()
    finally:
        cache.delete(SCAN_LOCK_KEY)


async def _minute_bars_async(symbol, start, now):
    """Closed 1m bars of one symbol from ``start`` up to ``now``.

    Args:
        symbol: Futures symbol.
        start: First bar open time wanted (aware).
        now: Current aware datetime.

    Returns:
        List of bar dicts with t/open/high/low/close.
    """
    bars, cursor = [], int(start.timestamp() * 1000)
    async with BinanceFuturesClient() as client:
        while True:
            rows = await client.get_klines(symbol, interval='1m', limit=LIMIT_1M, start_time=cursor)
            if not rows:
                break
            frame = closed_only(klines_to_dataframe(rows), now)
            bars += [{'t': aware(t), 'open': r.open, 'high': r.high, 'low': r.low, 'close': r.close}
                     for t, r in frame.iterrows()]
            if len(rows) < LIMIT_1M or len(frame) < len(rows):
                break
            cursor = rows[-1][0] + 60_000
    return bars


def minute_bars(symbol, start, now):
    """Closed 1m bars, synchronously.

    Args:
        symbol: Futures symbol.
        start: First bar open time wanted (aware).
        now: Current aware datetime.

    Returns:
        List of bar dicts.
    """
    return asyncio.run(_minute_bars_async(symbol, start, now))


def current_equity(config):
    """Starting equity plus realized P/L.

    Args:
        config: ``BreakoutRetestConfig``.

    Returns:
        Equity as Decimal.
    """
    from signals.models.breakout_retest import BreakoutRetestPaperTrade
    realized = BreakoutRetestPaperTrade.objects.filter(
        status__startswith='CLOSED',
    ).aggregate(total=Sum('profit_loss'))['total'] or Decimal('0')
    return config.account_equity + realized


def daily_stop_hit(config, now):
    """True after the day's loss limit or losing streak (UTC day).

    Args:
        config: ``BreakoutRetestConfig``.
        now: Aware datetime of the fill.

    Returns:
        Whether new entries are blocked.
    """
    from signals.models.breakout_retest import BreakoutRetestPaperTrade
    day = now.astimezone(dt_timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    results = list(BreakoutRetestPaperTrade.objects.filter(
        status__startswith='CLOSED', exit_time__gte=day, exit_time__lte=now,
    ).order_by('exit_time').values_list('r_multiple', flat=True))
    if sum(float(r) for r in results) <= -config.daily_stop_r:
        return True
    streak = 0
    for r in results:
        streak = streak + 1 if r < 0 else 0
    return streak >= config.daily_stop_losses


def size_position(config, entry, stop):
    """Quantity, notional, margin and risk for a fill.

    Args:
        config: ``BreakoutRetestConfig``.
        entry: Fill price (Decimal).
        stop: Stop price (Decimal).

    Returns:
        Dict of sizing values, or None for a non-positive stop distance.
    """
    distance = abs(entry - stop)
    if entry <= 0 or distance <= 0:
        return None
    risk = current_equity(config) * Decimal(str(config.risk_per_trade_pct)) / Decimal('100')
    quantity = risk / distance
    notional = quantity * entry
    return {'quantity': quantity, 'notional': notional.quantize(Decimal('0.01')),
            'margin': (notional / Decimal(config.leverage)).quantize(Decimal('0.01')),
            'risk': risk.quantize(Decimal('0.01'))}


def skip_setup(setup, reason):
    """Mark a pending setup as skipped.

    Args:
        setup: ``BreakoutRetestSetup``.
        reason: Skip reason.
    """
    setup.status, setup.skip_reason = 'SKIPPED', reason
    setup.save(update_fields=['status', 'skip_reason', 'checked_until'])


def fill_reason(setup, config, bar_time):
    """Why a triggered setup cannot open, or '' when it can.

    Args:
        setup: ``BreakoutRetestSetup``.
        config: ``BreakoutRetestConfig``.
        bar_time: Fill bar open time.

    Returns:
        Skip reason string.
    """
    if has_open_trade(setup.symbol):
        return 'symbol_busy'
    if daily_stop_hit(config, bar_time):
        return 'daily_stop'
    return ''


def open_trade(setup, bar, raw_price, config):
    """Fill a setup on one 1m bar and create the paper trade.

    Args:
        setup: ``BreakoutRetestSetup``.
        bar: The 1m bar that triggered the stop order.
        raw_price: Fill price before slippage.
        config: ``BreakoutRetestConfig``.

    Returns:
        New ``BreakoutRetestPaperTrade``, or None if skipped.
    """
    from signals.models.breakout_retest import BreakoutRetestPaperTrade
    side = 1 if setup.direction == 'LONG' else -1
    entry = Decimal(str(raw_price)) * (1 + config.slippage_rate * side)
    stop = Decimal(str(widen_stop(side, float(entry), float(setup.structure_stop), config.min_stop_pct)))
    sized = size_position(config, entry, stop)
    reason = fill_reason(setup, config, bar['t']) or ('' if sized else 'bad_stop')
    if reason:
        skip_setup(setup, reason)
        return None
    risk = abs(entry - stop)
    trade = BreakoutRetestPaperTrade.objects.create(
        setup=setup, symbol=setup.symbol, direction=setup.direction,
        entry_price=entry, stop_loss=stop,
        take_profit=entry + side * Decimal(str(config.rr)) * risk,
        stop_pct=(risk / entry * 100).quantize(Decimal('0.0001')),
        quantity=sized['quantity'], notional=sized['notional'],
        position_size=sized['margin'], risk_amount=sized['risk'],
        leverage=config.leverage, entry_time=bar['t'], checked_until=bar['t'],
    )
    setup.status = 'FILLED'
    setup.save(update_fields=['status', 'checked_until'])
    logger.info("Breakout filled %s %s @ %s stop %s", trade.direction, trade.symbol, entry, stop)
    return trade


def process_setup(setup, bars, config):
    """Walk new 1m bars for one pending setup: fill, expire or wait.

    Args:
        setup: Pending ``BreakoutRetestSetup``.
        bars: Closed 1m bars of its symbol.
        config: ``BreakoutRetestConfig``.

    Returns:
        New trade, or None.
    """
    side = 1 if setup.direction == 'LONG' else -1
    for bar in (b for b in bars if b['t'] >= setup.checked_until):
        if bar['t'] >= setup.valid_until:
            setup.status = 'EXPIRED'
            setup.save(update_fields=['status', 'checked_until'])
            return None
        price = stop_fill_price(side, float(setup.trigger_price), bar)
        if price is not None:
            return open_trade(setup, bar, price, config)
        setup.checked_until = bar['t'] + ONE_MINUTE
    setup.save(update_fields=['checked_until'])
    return None


def close_trade(trade, raw_price, status, config, exit_time, maker=False):
    """Close a trade net of fees, slippage and funding.

    Args:
        trade: Open ``BreakoutRetestPaperTrade``.
        raw_price: Exit price before slippage (Decimal or float).
        status: Closed status.
        config: ``BreakoutRetestConfig``.
        exit_time: Aware exit time.
        maker: True for a resting limit exit (maker fee, no slippage).

    Returns:
        The saved trade.
    """
    side = trade.side
    slip = Decimal('0') if maker else config.slippage_rate
    price = Decimal(str(raw_price)) * (1 - slip * side)
    fee_out = config.maker_fee if maker else config.taker_fee
    hours = Decimal(str((exit_time - trade.entry_time).total_seconds() / 3600))
    gross = side * (price - trade.entry_price) * trade.quantity
    fees = trade.notional * config.taker_fee + trade.quantity * price * fee_out
    funding = trade.notional * config.funding_rate_8h * hours / Decimal('8')
    trade.exit_price, trade.exit_time, trade.status = price, exit_time, status
    trade.fees_paid, trade.funding_paid = fees, funding
    trade.profit_loss = gross - fees - funding
    trade.r_multiple = (trade.profit_loss / trade.risk_amount) if trade.risk_amount else 0
    if trade.position_size:
        trade.profit_loss_percentage = trade.profit_loss / trade.position_size * 100
    trade.save()
    logger.info("Breakout closed %s %s %s P/L %s", trade.direction, trade.symbol, status, trade.profit_loss)
    return trade


def manage_bar(trade, bar, config):
    """Apply stop, target and time exit to one 1m bar.

    Args:
        trade: Open ``BreakoutRetestPaperTrade``.
        bar: Closed 1m bar.
        config: ``BreakoutRetestConfig``.

    Returns:
        True when the trade closed on this bar.
    """
    hit = exit_on_bar(trade.side, float(trade.stop_loss), float(trade.take_profit),
                      bar, allow_target=bar['t'] > trade.entry_time)
    if hit:
        price, why = hit
        status = 'CLOSED_TP' if why == 'TP' else 'CLOSED_SL'
        close_trade(trade, price, status, config, bar['t'], maker=why == 'TP')
        return True
    if bar['t'] >= trade.entry_time + timedelta(hours=config.max_hold_hours):
        close_trade(trade, bar['close'], 'CLOSED_TIME', config, bar['t'] + ONE_MINUTE)
        close_live_position(trade)
        return True
    return False


def send_live_order(trade):
    """Hand a fresh paper fill to the live executor, isolating failures.

    Args:
        trade: ``BreakoutRetestPaperTrade`` that just filled.

    Returns:
        The live FuturesTrade, or None.
    """
    try:
        from scanner.tasks.breakout_live import maybe_execute_live_breakout
        return maybe_execute_live_breakout(trade)
    except Exception as exc:
        logger.warning("Breakout live execution error for %s: %s", trade.symbol, exc)
        return None


def close_live_position(trade):
    """Close the live twin of a timed-out paper trade, isolating failures.

    Args:
        trade: ``BreakoutRetestPaperTrade`` closed by its time stop.
    """
    if trade.live_trade_id is None:
        return
    try:
        from scanner.tasks.breakout_live import close_live_on_time_stop
        close_live_on_time_stop(trade)
    except Exception as exc:
        logger.error("Breakout live time-stop close failed for %s: %s", trade.symbol, exc)


def process_trade(trade, bars, config):
    """Walk new 1m bars for one open trade.

    Args:
        trade: Open ``BreakoutRetestPaperTrade``.
        bars: Closed 1m bars of its symbol.
        config: ``BreakoutRetestConfig``.

    Returns:
        True when the trade closed.
    """
    for bar in (b for b in bars if b['t'] >= trade.checked_until):
        if manage_bar(trade, bar, config):
            return True
        trade.checked_until = bar['t'] + ONE_MINUTE
    trade.save(update_fields=['checked_until'])
    return False


def monitor_symbol(symbol, config, now):
    """Fill pending setups and manage open trades of one symbol.

    Args:
        symbol: Futures symbol.
        config: ``BreakoutRetestConfig``.
        now: Current aware datetime.

    Returns:
        (filled count, closed count).
    """
    from signals.models.breakout_retest import BreakoutRetestPaperTrade, BreakoutRetestSetup
    pending = list(BreakoutRetestSetup.objects.filter(symbol=symbol, status='PENDING').order_by('confirm_time'))
    trades = list(BreakoutRetestPaperTrade.objects.filter(symbol=symbol, status='OPEN'))
    starts = [s.checked_until for s in pending] + [t.checked_until for t in trades]
    bars = minute_bars(symbol, min(starts), now)
    filled = [t for t in (process_setup(s, bars, config) for s in pending) if t]
    closed = sum(process_trade(t, bars, config) for t in trades + filled)
    for trade in filled:
        if trade.status == 'OPEN':
            send_live_order(trade)
    return len(filled), closed


def run_monitor():
    """Monitor every symbol with pending setups or open trades.

    Returns:
        Summary dict.
    """
    from signals.models.breakout_retest import (
        BreakoutRetestConfig, BreakoutRetestPaperTrade, BreakoutRetestSetup,
    )
    symbols = set(BreakoutRetestSetup.objects.filter(status='PENDING').values_list('symbol', flat=True))
    symbols |= set(BreakoutRetestPaperTrade.objects.filter(status='OPEN').values_list('symbol', flat=True))
    config, now, filled, closed = BreakoutRetestConfig.get_active(), timezone.now(), 0, 0
    for symbol in sorted(symbols):
        try:
            f, c = monitor_symbol(symbol, config, now)
        except Exception as exc:
            logger.warning("Breakout monitor failed for %s: %s", symbol, exc)
            continue
        filled, closed = filled + f, closed + c
    return {'symbols': len(symbols), 'filled': filled, 'closed': closed}


@shared_task(name='scanner.tasks.breakout_retest_scanner.monitor_breakout_retest', bind=True, max_retries=0)
def monitor_breakout_retest(self):
    """Fill pending setups and manage open trades, guarded by a lock.

    Returns:
        Summary dict.
    """
    if not cache.add(MONITOR_LOCK_KEY, '1', timeout=LOCK_TTL):
        return {'skipped': 'locked'}
    try:
        return run_monitor()
    finally:
        cache.delete(MONITOR_LOCK_KEY)


async def _prices_async(symbols):
    """Latest futures price per symbol.

    Args:
        symbols: Futures symbols.

    Returns:
        Dict of symbol to Decimal price (failures omitted).
    """
    out = {}
    async with BinanceFuturesClient() as client:
        for symbol in symbols:
            try:
                out[symbol] = Decimal(str((await client.get_price(symbol))['price']))
            except Exception as exc:
                logger.warning("Breakout price fetch failed for %s: %s", symbol, exc)
    return out


def fetch_prices(symbols):
    """Latest futures prices, synchronously.

    Args:
        symbols: Futures symbols.

    Returns:
        Dict of symbol to Decimal price.
    """
    if not symbols:
        return {}
    return asyncio.run(_prices_async(sorted(set(symbols))))
