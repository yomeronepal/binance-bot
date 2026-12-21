"""Celery tasks for the daily stock FVG long engine (paper only).

scan_stock_fvg runs every hour but only works when a US session has
closed since its last pass, so a pass missed while the host was off is
made up at the next run (up to the last few sessions, oldest first).
With the real stocks' completed daily bars it ages open trades (time
exit, stop to breakeven), expires stale buy limits and places new ones
on fresh gaps, deepest first, for every enabled variant. A late order
rests from its session's on-time scan time, so the monitor replays the
minutes it missed.
monitor_stock_fvg runs every few minutes and walks the perpetuals'
closed 1m bars to fill resting limits and close trades at the stop or
target (the stop wins a tie, the target is a maker limit). Never
sends real orders.
"""
import asyncio
import logging
import time as time_module
from datetime import timedelta, timezone as dt_timezone
from decimal import Decimal

import pandas as pd
from celery import shared_task
from django.core.cache import cache
from django.db.models import Max, Sum
from django.utils import timezone

from scanner.indicators.indicator_utils import klines_to_dataframe
from scanner.services.binance_futures_client import BinanceFuturesClient
from scanner.services.session_catchup import (
    last_done,
    mark_done,
    session_dates,
    session_scan_time,
    sessions_to_scan,
)
from scanner.services.yahoo_daily import DEFAULT_TZ, _chart, completed_sessions
from scanner.strategies.stock_fvg_engine import (
    above_trend,
    breakeven_due,
    exit_on_bar,
    fvg_signal,
    limit_fill_price,
    rank_signals,
    sessions_after,
    stop_for,
    target_for,
)
from scanner.strategies.stock_meanrev_engine import bars_frame

logger = logging.getLogger(__name__)

SCAN_LOCK_KEY = 'stock_fvg_scan_lock'
SCAN_QUEUED_KEY = 'stock_fvg_scan_queued'
SCAN_RESULT_KEY = 'stock_fvg_scan_last'
SCAN_QUEUED_TTL = 900
MONITOR_LOCK_KEY = 'stock_fvg_monitor_lock'
SCAN_LOCK_TTL = 3000
MONITOR_LOCK_TTL = 280
LIMIT_1M = 1000
ONE_MINUTE = timedelta(minutes=1)
YAHOO_PAUSE = 0.25
MARKET_TICKER = 'SPY'
YAHOO_ALIASES = {'BRKB': 'BRK-B'}
PERPETUAL_TYPES = ('PERPETUAL', 'TRADIFI_PERPETUAL')
SCAN_NAME = 'stock_fvg'
MAX_CATCHUP_SESSIONS = 5


def yahoo_ticker(base_asset):
    """Yahoo spelling of a Binance base asset.

    Args:
        base_asset: Binance base asset, e.g. ``BRKB``.

    Returns:
        Yahoo ticker, e.g. ``BRK-B``.
    """
    return YAHOO_ALIASES.get(base_asset, base_asset)


def equity_perps(exchange_info):
    """Yahoo ticker to perp symbol for every trading equity perp.

    Args:
        exchange_info: Binance ``/fapi/v1/exchangeInfo`` payload.

    Returns:
        Dict of Yahoo ticker to Binance symbol.
    """
    out = {}
    for row in exchange_info.get('symbols', []):
        if row.get('underlyingType') != 'EQUITY' or row.get('status') != 'TRADING':
            continue
        if row.get('quoteAsset') != 'USDT' or row.get('contractType') not in PERPETUAL_TYPES:
            continue
        out[yahoo_ticker(row['baseAsset'])] = row['symbol']
    return out


async def _exchange_info_async():
    """Binance futures exchange info.

    Returns:
        The exchangeInfo payload.
    """
    async with BinanceFuturesClient() as client:
        return await client.get_exchange_info()


def load_universe(config_tickers):
    """Perp symbols to scan, by Yahoo ticker.

    Args:
        config_tickers: Explicit ticker list, or empty for all.

    Returns:
        Dict of Yahoo ticker to Binance symbol (empty on failure).
    """
    try:
        perps = equity_perps(asyncio.run(_exchange_info_async()))
    except Exception as exc:
        logger.warning("Stock FVG: exchangeInfo failed: %s", exc)
        return {}
    if config_tickers:
        return {t: s for t, s in perps.items() if t in set(config_tickers)}
    return perps


def fetch_stock(ticker, now=None):
    """Completed daily bars and instrument type of one ticker.

    Args:
        ticker: Yahoo ticker.
        now: Optional tz-aware current time.

    Returns:
        (bars DataFrame, instrument type), or (None, '') on failure.
    """
    try:
        result = _chart(ticker)
        tz = result['meta'].get('exchangeTimezoneName') or DEFAULT_TZ
        bars = bars_frame(result['timestamp'], result['indicators']['quote'][0], tz)
        kind = result['meta'].get('instrumentType') or ''
    except Exception as exc:
        logger.warning("Stock FVG: Yahoo fetch failed for %s: %s", ticker, exc)
        return None, ''
    current = pd.Timestamp(now or timezone.now()).tz_convert(tz)
    return completed_sessions(bars, current), kind


def load_stocks(tickers):
    """Daily bars of single stocks only (ETFs dropped).

    Args:
        tickers: Yahoo tickers.

    Returns:
        Dict of ticker to bars.
    """
    out = {}
    for ticker in tickers:
        bars, kind = fetch_stock(ticker)
        if bars is not None and not bars.empty and kind == 'EQUITY':
            out[ticker] = bars
        time_module.sleep(YAHOO_PAUSE)
    return out


def market_ok(config, spy_bars):
    """True when new orders are allowed by the SPY trend filter.

    Args:
        config: ``StockFvgConfig``.
        spy_bars: SPY daily bars, or None.

    Returns:
        Whether the market filter passes.
    """
    if not config.market_filter:
        return True
    if spy_bars is None or spy_bars.empty:
        return False
    return above_trend(spy_bars['close'], config.trend_sma_days)


async def _prices_async(symbols):
    """Latest perpetual price per symbol.

    Args:
        symbols: Binance symbols.

    Returns:
        Dict of symbol to Decimal price (failures omitted).
    """
    out = {}
    async with BinanceFuturesClient() as client:
        for symbol in symbols:
            try:
                out[symbol] = Decimal(str((await client.get_price(symbol))['price']))
            except Exception as exc:
                logger.warning("Stock FVG: price fetch failed for %s: %s", symbol, exc)
    return out


def fetch_prices(symbols):
    """Latest perpetual prices, synchronously.

    Args:
        symbols: Binance symbols.

    Returns:
        Dict of symbol to Decimal price.
    """
    if not symbols:
        return {}
    return asyncio.run(_prices_async(sorted(set(symbols))))


def current_equity(config):
    """Starting equity plus realized P/L of one variant.

    Args:
        config: ``StockFvgConfig``.

    Returns:
        Decimal equity.
    """
    from signals.models.stock_fvg import StockFvgPaperTrade
    realized = StockFvgPaperTrade.objects.filter(
        config=config, status__startswith='CLOSED',
    ).aggregate(total=Sum('profit_loss'))['total'] or Decimal('0')
    return config.account_equity + realized


def size_position(config, entry, stop):
    """Quantity, notional, margin and risk for a fill.

    Args:
        config: ``StockFvgConfig``.
        entry: Fill price (Decimal).
        stop: Stop price (Decimal).

    Returns:
        Dict of sizing values, or None for a bad stop.
    """
    distance = entry - stop
    if entry <= 0 or distance <= 0:
        return None
    risk = current_equity(config) * Decimal(str(config.risk_per_trade_pct)) / Decimal('100')
    quantity = risk / distance
    notional = quantity * entry
    return {
        'quantity': quantity,
        'notional': notional.quantize(Decimal('0.01')),
        'margin': (notional / Decimal(max(config.leverage, 1))).quantize(Decimal('0.01')),
        'risk': risk.quantize(Decimal('0.01')),
    }


def close_trade(trade, raw_price, status, config, exit_time, maker=False):
    """Close a trade net of fees, slippage and funding.

    Args:
        trade: Open ``StockFvgPaperTrade``.
        raw_price: Exit price before slippage.
        status: Closed status.
        config: ``StockFvgConfig``.
        exit_time: Aware exit time.
        maker: True for the resting target (maker fee, no slippage).

    Returns:
        The saved trade.
    """
    slip = Decimal('0') if maker else config.slippage_rate
    price = Decimal(str(raw_price)) * (1 - slip)
    fee_out = config.maker_fee if maker else config.taker_fee
    hours = Decimal(str(max((exit_time - trade.entry_time).total_seconds(), 0) / 3600))
    gross = (price - trade.entry_price) * trade.quantity
    fees = trade.notional * config.maker_fee + trade.quantity * price * fee_out
    funding = trade.notional * config.funding_rate_8h * hours / Decimal('8')
    trade.exit_price, trade.exit_time, trade.status = price, exit_time, status
    trade.fees_paid, trade.funding_paid = fees, funding
    trade.profit_loss = gross - fees - funding
    trade.r_multiple = trade.profit_loss / trade.risk_amount if trade.risk_amount else 0
    if trade.position_size:
        trade.profit_loss_percentage = trade.profit_loss / trade.position_size * 100
    trade.save()
    logger.info("Stock FVG-%s closed %s %s P/L %s", config.name, trade.ticker, status, trade.profit_loss)
    return trade


def stop_status(trade):
    """Closed status for a stop hit: breakeven or a real stop.

    Args:
        trade: ``StockFvgPaperTrade``.

    Returns:
        ``'CLOSED_BE'`` when the stop sat at the entry, else
        ``'CLOSED_SL'``.
    """
    if trade.breakeven_moved and trade.stop_loss >= trade.entry_price:
        return 'CLOSED_BE'
    return 'CLOSED_SL'


def entry_session(trade):
    """US session date of the fill.

    Args:
        trade: ``StockFvgPaperTrade``.

    Returns:
        ``date`` of the entry in New York time.
    """
    from zoneinfo import ZoneInfo
    return trade.entry_time.astimezone(ZoneInfo(DEFAULT_TZ)).date()


def apply_breakeven(trade, config):
    """Move the stop to the entry once the trigger traded.

    Args:
        trade: Open ``StockFvgPaperTrade``.
        config: ``StockFvgConfig``.

    Returns:
        True when the stop moved.
    """
    if trade.breakeven_moved:
        return False
    high = float(trade.max_high) if trade.max_high is not None else None
    if not breakeven_due(float(trade.entry_price), float(trade.initial_stop), high, config.breakeven_r):
        return False
    trade.stop_loss, trade.breakeven_moved = trade.entry_price, True
    return True


def age_trade(trade, config, bars, price, now):
    """Daily step for one open trade: time exit or breakeven.

    Args:
        trade: Open ``StockFvgPaperTrade``.
        config: ``StockFvgConfig``.
        bars: Daily bars of its stock, or None.
        price: Current perp price, or None.
        now: Aware datetime.

    Returns:
        ``'closed'``, ``'breakeven'`` or ``''``.
    """
    if bars is not None:
        trade.sessions_held = sessions_after(bars.index, entry_session(trade))
    if trade.sessions_held >= config.max_hold_days and price is not None:
        close_trade(trade, price, 'CLOSED_TIME', config, now)
        return 'closed'
    moved = apply_breakeven(trade, config)
    trade.save(update_fields=['sessions_held', 'stop_loss', 'breakeven_moved'])
    return 'breakeven' if moved else ''


def age_trades(config, bars_by, prices, now):
    """Daily step for every open trade of a variant.

    Args:
        config: ``StockFvgConfig``.
        bars_by: Dict of ticker to daily bars.
        prices: Dict of symbol to perp price.
        now: Aware datetime.

    Returns:
        Dict with counts of time exits and breakeven moves.
    """
    from signals.models.stock_fvg import StockFvgPaperTrade
    counts = {'closed': 0, 'breakeven': 0}
    for trade in StockFvgPaperTrade.objects.filter(config=config, status='OPEN'):
        outcome = age_trade(trade, config, bars_by.get(trade.ticker), prices.get(trade.symbol), now)
        if outcome:
            counts[outcome] += 1
    return counts


def expire_orders(config, bars_by):
    """Expire buy limits older than ``order_valid_days`` sessions.

    Args:
        config: ``StockFvgConfig``.
        bars_by: Dict of ticker to daily bars.

    Returns:
        Number of orders expired.
    """
    from signals.models.stock_fvg import StockFvgOrder
    expired = 0
    for order in StockFvgOrder.objects.filter(config=config, status='PENDING'):
        bars = bars_by.get(order.ticker)
        if bars is None or sessions_after(bars.index, order.signal_date) < config.order_valid_days:
            continue
        order.status = 'EXPIRED'
        order.save(update_fields=['status'])
        expired += 1
    return expired


def busy_tickers(config):
    """Tickers with a pending order or open trade in a variant.

    Args:
        config: ``StockFvgConfig``.

    Returns:
        Set of tickers.
    """
    from signals.models.stock_fvg import StockFvgOrder, StockFvgPaperTrade
    pending = StockFvgOrder.objects.filter(config=config, status='PENDING').values_list('ticker', flat=True)
    open_ = StockFvgPaperTrade.objects.filter(config=config, status='OPEN').values_list('ticker', flat=True)
    return set(pending) | set(open_)


def place_order(config, ticker, symbol, sig, now, skip_reason=''):
    """Store a buy limit (or a skipped signal) once per session.

    Args:
        config: ``StockFvgConfig``.
        ticker: Yahoo ticker.
        symbol: Perp symbol.
        sig: Signal dict from ``fvg_signal``.
        now: Aware datetime.
        skip_reason: Non-empty to record a skipped signal.

    Returns:
        Tuple (order, created).
    """
    from signals.models.stock_fvg import StockFvgOrder
    return StockFvgOrder.objects.get_or_create(
        config=config, ticker=ticker, signal_date=sig['date'],
        defaults={
            'symbol': symbol,
            'gap_low': Decimal(str(sig['gap_low'])),
            'gap_high': Decimal(str(sig['gap_high'])),
            'gap_atr': round(sig['gap_atr'], 4),
            'atr': Decimal(str(sig['atr'])),
            'limit_price': Decimal(str(sig['limit'])),
            'signal_close': Decimal(str(sig['close'])),
            'status': 'SKIPPED' if skip_reason else 'PENDING',
            'skip_reason': skip_reason,
            'checked_until': now,
        },
    )


def new_orders(config, bars_by, universe, market, now):
    """Place buy limits on today's gaps, deepest first.

    Args:
        config: ``StockFvgConfig``.
        bars_by: Dict of ticker to daily bars.
        universe: Dict of ticker to perp symbol.
        market: Result of the SPY filter.
        now: Aware datetime.

    Returns:
        Number of orders placed.
    """
    found = [(t, s) for t, s in ((t, fvg_signal(b, config)) for t, b in bars_by.items()) if s]
    busy = busy_tickers(config)
    placed = 0
    for ticker, sig in rank_signals(found):
        reason = '' if market else 'market_filter'
        reason = reason or ('ticker_busy' if ticker in busy else '')
        _order, created = place_order(config, ticker, universe[ticker], sig, now, reason)
        if created and not reason:
            placed += 1
            busy.add(ticker)
    return placed


def bars_through(bars, day):
    """Daily bars up to and including one session.

    Args:
        bars: Daily bars indexed by session date, or None.
        day: Session ``date``.

    Returns:
        The cut bars, or None when ``bars`` is None.
    """
    if bars is None:
        return None
    return bars[bars.index.date <= day]


def session_bars(bars_by, day):
    """Bars of every stock that traded on one session, cut there.

    Args:
        bars_by: Dict of ticker to daily bars.
        day: Session ``date``.

    Returns:
        Dict of ticker to bars whose last row is ``day``.
    """
    out = {}
    for ticker, bars in bars_by.items():
        cut = bars_through(bars, day)
        if len(cut) and cut.index[-1].date() == day:
            out[ticker] = cut
    return out


def place_session(config, bars_by, universe, spy_bars, day, now):
    """Place one session's buy limits as its on-time scan would have.

    Args:
        config: ``StockFvgConfig``.
        bars_by: Dict of ticker to daily bars.
        universe: Dict of ticker to perp symbol.
        spy_bars: SPY daily bars, or None.
        day: Session ``date``.
        now: Aware datetime.

    Returns:
        Number of orders placed.
    """
    market = market_ok(config, bars_through(spy_bars, day))
    placed_at = min(now, session_scan_time(day))
    return new_orders(config, session_bars(bars_by, day), universe, market, placed_at)


def scan_variant(config, bars_by, universe, spy_bars, prices, now, days):
    """One pass for one variant over the sessions not yet scanned.

    Args:
        config: ``StockFvgConfig``.
        bars_by: Dict of ticker to daily bars.
        universe: Dict of ticker to perp symbol.
        spy_bars: SPY daily bars.
        prices: Dict of symbol to perp price.
        now: Aware datetime.
        days: Session dates to place orders for, oldest first.

    Returns:
        Summary dict.
    """
    aged = age_trades(config, bars_by, prices, now)
    expired = expire_orders(config, bars_by)
    placed = sum(place_session(config, bars_by, universe, spy_bars, day, now) for day in days)
    return {'variant': config.name, 'market_ok': market_ok(config, spy_bars),
            'placed': placed, 'expired': expired, **aged}


def open_symbols(configs):
    """Perp symbols with open trades in the given variants.

    Args:
        configs: ``StockFvgConfig`` rows.

    Returns:
        Set of symbols.
    """
    from signals.models.stock_fvg import StockFvgPaperTrade
    return set(StockFvgPaperTrade.objects.filter(
        config__in=configs, status='OPEN',
    ).values_list('symbol', flat=True))


def scan_tickers(configs, universe):
    """Tickers any enabled variant wants scanned.

    Args:
        configs: Enabled ``StockFvgConfig`` rows.
        universe: Dict of every equity perp by ticker.

    Returns:
        Sorted list of tickers.
    """
    if any(not c.tickers for c in configs):
        return sorted(universe)
    wanted = set().union(*(set(c.tickers) for c in configs))
    return sorted(t for t in universe if t in wanted)


def last_scanned():
    """Last session the scan finished.

    Returns:
        The recorded ``date``, else the newest order's signal date,
        else None.
    """
    from signals.models.stock_fvg import StockFvgOrder
    return last_done(SCAN_NAME) or StockFvgOrder.objects.aggregate(day=Max('signal_date'))['day']


def due_sessions(spy_bars, force):
    """Sessions this pass should place orders for.

    Args:
        spy_bars: SPY daily bars, or None.
        force: Re-check the latest session even if already scanned.

    Returns:
        Session dates, oldest first.
    """
    sessions = session_dates(spy_bars)
    days = sessions_to_scan(sessions, last_scanned(), MAX_CATCHUP_SESSIONS)
    if days or not force:
        return days
    return sessions[-1:]


def run_scan(force=False):
    """Pass for every enabled variant over sessions not yet scanned.

    Args:
        force: Re-check the latest session even when it was already
            scanned (manual scans). Orders stay one per session.

    Returns:
        Summary dict for the task result, or a skip reason when no
        new session has closed.
    """
    from signals.models.stock_fvg import StockFvgConfig
    configs = [c for c in StockFvgConfig.ensure_variants() if c.enabled]
    if not configs:
        return {'skipped': 'disabled'}
    spy_bars, _kind = fetch_stock(MARKET_TICKER)
    days = due_sessions(spy_bars, force)
    if not days:
        return {'skipped': 'up_to_date'}
    universe = load_universe([])
    tickers = scan_tickers(configs, universe)
    bars_by = load_stocks(tickers)
    now = timezone.now()
    prices = fetch_prices(open_symbols(configs))
    results = [scan_variant(c, bars_by, universe, spy_bars, prices, now, days) for c in configs]
    mark_done(SCAN_NAME, days[-1])
    logger.info("Stock FVG scan %s: %d/%d stocks, %s", days, len(bars_by), len(tickers), results)
    return {'sessions': [d.isoformat() for d in days], 'stocks': len(bars_by),
            'universe': len(universe), 'variants': results}


def scan_state():
    """Whether a scan is queued or running, and the last result.

    Returns:
        Dict with ``running`` and ``last`` (or None).
    """
    running = cache.get(SCAN_LOCK_KEY) is not None or cache.get(SCAN_QUEUED_KEY) is not None
    return {'running': running, 'last': cache.get(SCAN_RESULT_KEY)}


def remember_result(result, manual):
    """Store the outcome of the latest pass for the status endpoint.

    Args:
        result: Summary dict or ``{'error': ...}``.
        manual: Whether the pass was started by hand.

    Side effects:
        Writes a non-expiring cache key.
    """
    cache.set(SCAN_RESULT_KEY, {'finished_at': timezone.now().isoformat(),
                                'manual': manual, 'result': result}, timeout=None)


def run_and_remember(force):
    """Run one pass and record its outcome.

    Args:
        force: Passed to ``run_scan``.

    Returns:
        Summary dict.

    Raises:
        Exception: Whatever ``run_scan`` raised, after recording it.
    """
    try:
        result = run_scan(force=force)
    except Exception as exc:
        remember_result({'error': str(exc)}, force)
        raise
    if force or 'skipped' not in result:
        remember_result(result, force)
    return result


@shared_task(name='scanner.tasks.stock_fvg_scanner.scan_stock_fvg', bind=True, max_retries=0)
def scan_stock_fvg(self, force=False):
    """Run the stock FVG pass under a Redis lock.

    Args:
        force: Re-check the latest session (manual scans).

    Returns:
        Summary dict, or a skip reason.
    """
    cache.delete(SCAN_QUEUED_KEY)
    if not cache.add(SCAN_LOCK_KEY, '1', timeout=SCAN_LOCK_TTL):
        return {'skipped': 'locked'}
    try:
        return run_and_remember(force)
    finally:
        cache.delete(SCAN_LOCK_KEY)


def queue_manual_scan():
    """Queue a forced scan unless one is already queued or running.

    Returns:
        True when a scan was queued.
    """
    if scan_state()['running'] or not cache.add(SCAN_QUEUED_KEY, '1', timeout=SCAN_QUEUED_TTL):
        return False
    scan_stock_fvg.delay(force=True)
    return True


def aware(ts):
    """Naive UTC pandas timestamp as an aware datetime.

    Args:
        ts: ``pd.Timestamp`` without tz.

    Returns:
        ``datetime`` in UTC.
    """
    return ts.to_pydatetime().replace(tzinfo=dt_timezone.utc)


async def _minute_bars_async(symbol, start, now):
    """Closed 1m bars of one symbol from ``start`` up to ``now``.

    Args:
        symbol: Perp symbol.
        start: First bar open time wanted (aware).
        now: Current aware datetime.

    Returns:
        List of bar dicts with t/open/high/low/close.
    """
    cutoff = now.astimezone(dt_timezone.utc).replace(tzinfo=None)
    bars, cursor = [], int(start.timestamp() * 1000)
    async with BinanceFuturesClient() as client:
        while True:
            rows = await client.get_klines(symbol, interval='1m', limit=LIMIT_1M, start_time=cursor)
            if not rows:
                break
            frame = klines_to_dataframe(rows)
            frame = frame[frame['close_time'] < cutoff]
            bars += [{'t': aware(t), 'open': float(r.open), 'high': float(r.high),
                      'low': float(r.low), 'close': float(r.close)} for t, r in frame.iterrows()]
            if len(rows) < LIMIT_1M or len(frame) < len(rows):
                break
            cursor = rows[-1][0] + 60_000
    return bars


def minute_bars(symbol, start, now):
    """Closed 1m bars, synchronously.

    Args:
        symbol: Perp symbol.
        start: First bar open time wanted (aware).
        now: Current aware datetime.

    Returns:
        List of bar dicts.
    """
    return asyncio.run(_minute_bars_async(symbol, start, now))


def open_count(config):
    """Open trades of a variant.

    Args:
        config: ``StockFvgConfig``.

    Returns:
        Number of open trades.
    """
    from signals.models.stock_fvg import StockFvgPaperTrade
    return StockFvgPaperTrade.objects.filter(config=config, status='OPEN').count()


def skip_order(order, reason):
    """Mark a pending order as skipped.

    Args:
        order: ``StockFvgOrder``.
        reason: Skip reason.
    """
    order.status, order.skip_reason = 'SKIPPED', reason
    order.save(update_fields=['status', 'skip_reason', 'checked_until'])


def open_trade(order, bar, raw_price, config):
    """Fill a buy limit on one 1m bar and create the paper trade.

    Args:
        order: Pending ``StockFvgOrder``.
        bar: The 1m bar that reached the limit.
        raw_price: Fill price.
        config: ``StockFvgConfig``.

    Returns:
        New ``StockFvgPaperTrade``, or None if skipped.
    """
    from signals.models.stock_fvg import StockFvgPaperTrade
    entry = Decimal(str(raw_price))
    stop = Decimal(str(stop_for(float(entry), float(order.atr), config)))
    sized = size_position(config, entry, stop)
    if open_count(config) >= config.max_positions:
        skip_order(order, 'slots_full')
        return None
    if sized is None:
        skip_order(order, 'bad_stop')
        return None
    trade = StockFvgPaperTrade.objects.create(
        config=config, order=order, ticker=order.ticker, symbol=order.symbol,
        signal_date=order.signal_date, entry_price=entry, initial_stop=stop, stop_loss=stop,
        take_profit=Decimal(str(target_for(float(entry), float(stop), config.rr))),
        stop_pct=((entry - stop) / entry * 100).quantize(Decimal('0.0001')),
        quantity=sized['quantity'], notional=sized['notional'], position_size=sized['margin'],
        risk_amount=sized['risk'], leverage=config.leverage, entry_time=bar['t'],
        checked_until=bar['t'],
    )
    order.status = 'FILLED'
    order.save(update_fields=['status', 'checked_until'])
    logger.info("Stock FVG-%s filled %s @ %s stop %s", config.name, order.ticker, entry, stop)
    return trade


def process_order(order, bars, config):
    """Walk new 1m bars for one pending buy limit.

    Args:
        order: Pending ``StockFvgOrder``.
        bars: Closed 1m bars of its symbol.
        config: ``StockFvgConfig``.

    Returns:
        New trade, or None.
    """
    for bar in (b for b in bars if b['t'] >= order.checked_until):
        price = limit_fill_price(float(order.limit_price), bar)
        if price is not None:
            return open_trade(order, bar, price, config)
        order.checked_until = bar['t'] + ONE_MINUTE
    order.save(update_fields=['checked_until'])
    return None


def track_high(trade, bar):
    """Raise the trade's highest price seen after the fill minute.

    Args:
        trade: Open ``StockFvgPaperTrade``.
        bar: Closed 1m bar.
    """
    if bar['t'] <= trade.entry_time:
        return
    high = Decimal(str(bar['high']))
    if trade.max_high is None or high > trade.max_high:
        trade.max_high = high


def manage_bar(trade, bar, config):
    """Apply stop and target to one 1m bar.

    Args:
        trade: Open ``StockFvgPaperTrade``.
        bar: Closed 1m bar.
        config: ``StockFvgConfig``.

    Returns:
        True when the trade closed on this bar.
    """
    hit = exit_on_bar(float(trade.stop_loss), float(trade.take_profit), bar,
                      allow_target=bar['t'] > trade.entry_time)
    track_high(trade, bar)
    if not hit:
        return False
    price, why = hit
    status = 'CLOSED_TP' if why == 'TP' else stop_status(trade)
    close_trade(trade, price, status, config, bar['t'] + ONE_MINUTE, maker=why == 'TP')
    return True


def process_trade(trade, bars, config):
    """Walk new 1m bars for one open trade.

    Args:
        trade: Open ``StockFvgPaperTrade``.
        bars: Closed 1m bars of its symbol.
        config: ``StockFvgConfig``.

    Returns:
        True when the trade closed.
    """
    for bar in (b for b in bars if b['t'] >= trade.checked_until):
        if manage_bar(trade, bar, config):
            return True
        trade.checked_until = bar['t'] + ONE_MINUTE
    trade.save(update_fields=['checked_until', 'max_high'])
    return False


def monitor_symbol(symbol, now):
    """Manage open trades, then fill pending limits, of one symbol.

    Args:
        symbol: Perp symbol.
        now: Current aware datetime.

    Returns:
        (filled count, closed count).
    """
    from signals.models.stock_fvg import StockFvgOrder, StockFvgPaperTrade
    trades = list(StockFvgPaperTrade.objects.filter(symbol=symbol, status='OPEN').select_related('config'))
    orders = list(StockFvgOrder.objects.filter(
        symbol=symbol, status='PENDING', config__enabled=True,
    ).select_related('config').order_by('-gap_atr'))
    if not trades and not orders:
        return 0, 0
    bars = minute_bars(symbol, min([t.checked_until for t in trades] + [o.checked_until for o in orders]), now)
    closed = sum(process_trade(t, bars, t.config) for t in trades)
    filled = [t for t in (process_order(o, bars, o.config) for o in orders) if t]
    closed += sum(process_trade(t, bars, t.config) for t in filled)
    return len(filled), closed


def monitored_symbols():
    """Symbols with open trades or pending limits.

    Returns:
        Sorted list of perp symbols.
    """
    from signals.models.stock_fvg import StockFvgOrder, StockFvgPaperTrade
    symbols = set(StockFvgPaperTrade.objects.filter(status='OPEN').values_list('symbol', flat=True))
    symbols |= set(StockFvgOrder.objects.filter(
        status='PENDING', config__enabled=True,
    ).values_list('symbol', flat=True))
    return sorted(symbols)


def run_monitor():
    """Monitor every symbol with work to do.

    Returns:
        Summary dict.
    """
    now, filled, closed = timezone.now(), 0, 0
    symbols = monitored_symbols()
    for symbol in symbols:
        try:
            f, c = monitor_symbol(symbol, now)
        except Exception as exc:
            logger.warning("Stock FVG monitor failed for %s: %s", symbol, exc)
            continue
        filled, closed = filled + f, closed + c
    return {'symbols': len(symbols), 'filled': filled, 'closed': closed}


@shared_task(name='scanner.tasks.stock_fvg_scanner.monitor_stock_fvg', bind=True, max_retries=0)
def monitor_stock_fvg(self):
    """Fill limits and manage trades, guarded by a lock.

    Returns:
        Summary dict.
    """
    if not cache.add(MONITOR_LOCK_KEY, '1', timeout=MONITOR_LOCK_TTL):
        return {'skipped': 'locked'}
    try:
        return run_monitor()
    finally:
        cache.delete(MONITOR_LOCK_KEY)
