"""Celery task for the daily stock mean-reversion engine (paper only).

Runs once after each US session closes. With the real stock's
completed daily bars it first closes open trades whose exit rule
fired, then opens new longs on the deepest RSI dips while position
slots are free. Fills use the current Binance perpetual price; P/L is
net of fee, slippage and the funding Binance charged while held.
Gated by ``StockMeanRevConfig.enabled``; never places real orders.
"""
import asyncio
import logging
from decimal import ROUND_DOWN, Decimal

from celery import shared_task
from django.core.cache import cache
from django.db.models import Sum
from django.utils import timezone

from scanner.services.binance_futures_client import BinanceFuturesClient
from scanner.services.session_catchup import (
    last_done,
    mark_done,
    session_dates,
    sessions_to_scan,
)
from scanner.services.yahoo_daily import fetch_bars
from scanner.strategies.stock_meanrev_engine import (
    entry_signal,
    exit_reason,
    rank_candidates,
    sessions_since,
)

logger = logging.getLogger(__name__)

SCAN_LOCK_KEY = 'stock_meanrev_scan_lock'
SCAN_LOCK_TTL = 600
SCAN_NAME = 'stock_meanrev'
MARKET_TICKER = 'SPY'
QTY_STEP = Decimal('0.0001')


async def _prices_async(symbols):
    """Fetch the latest perpetual price per symbol.

    Args:
        symbols: Binance symbols.

    Returns:
        Dict of symbol to Decimal price (failures omitted).
    """
    out = {}
    async with BinanceFuturesClient() as client:
        for symbol in symbols:
            try:
                data = await client.get_price(symbol)
                out[symbol] = Decimal(str(data['price']))
            except Exception as exc:
                logger.warning("Stock MR: price fetch failed for %s: %s", symbol, exc)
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


async def _funding_async(symbol, start_ms, end_ms):
    """Funding rates charged on a symbol between two times.

    Args:
        symbol: Binance symbol.
        start_ms: Window start in epoch milliseconds (exclusive).
        end_ms: Window end in epoch milliseconds (inclusive).

    Returns:
        List of Decimal rates.
    """
    params = {'symbol': symbol, 'startTime': start_ms + 1,
              'endTime': end_ms, 'limit': 1000}
    async with BinanceFuturesClient() as client:
        rows = await client._request('GET', '/fapi/v1/fundingRate', params)
    return [Decimal(str(row['fundingRate'])) for row in rows or []]


def funding_paid(trade, exit_time):
    """Funding a long paid between entry and exit.

    Args:
        trade: Open ``StockMeanRevPaperTrade``.
        exit_time: Time the trade closes.

    Returns:
        Decimal USDT paid (negative when the long was paid).
    """
    start_ms = int(trade.entry_time.timestamp() * 1000)
    end_ms = int(exit_time.timestamp() * 1000)
    try:
        rates = asyncio.run(_funding_async(trade.symbol, start_ms, end_ms))
    except Exception as exc:
        logger.warning("Stock MR: funding fetch failed for %s: %s", trade.symbol, exc)
        return Decimal('0')
    return sum(rates, Decimal('0')) * trade.notional


def close_trade(trade, price, status, config, sessions=None):
    """Close a trade at ``price`` net of fee, slippage and funding.

    Args:
        trade: Open ``StockMeanRevPaperTrade``.
        price: Exit price (Decimal).
        status: Closed status to store.
        config: ``StockMeanRevConfig`` with fee and slippage rates.
        sessions: Sessions held, if known.

    Returns:
        The saved trade.
    """
    now = timezone.now()
    gross = (price - trade.entry_price) * trade.quantity
    turnover = trade.quantity * (trade.entry_price + price)
    cost = turnover * (config.fee_rate + config.slippage_rate)
    funding = funding_paid(trade, now)
    trade.exit_price = price
    trade.exit_time = now
    trade.status = status
    trade.fees_paid = cost
    trade.funding_paid = funding
    trade.profit_loss = gross - cost - funding
    if sessions is not None:
        trade.sessions_held = sessions
    if trade.position_size:
        trade.profit_loss_percentage = trade.profit_loss / trade.position_size * 100
    trade.save()
    return trade


def current_equity(config):
    """Starting equity plus realized P/L of closed trades.

    Args:
        config: ``StockMeanRevConfig``.

    Returns:
        Decimal equity.
    """
    from signals.models.stock_meanrev import StockMeanRevPaperTrade
    realized = StockMeanRevPaperTrade.objects.filter(
        status__startswith='CLOSED'
    ).aggregate(total=Sum('profit_loss'))['total'] or Decimal('0')
    return config.account_equity + realized


def position_size(config, equity, price):
    """Equal-slot sizing for one new position.

    Args:
        config: ``StockMeanRevConfig``.
        equity: Current equity (Decimal).
        price: Entry price (Decimal).

    Returns:
        Tuple (quantity, notional, margin) or None if not sizeable.
    """
    if price <= 0 or equity <= 0 or not config.max_positions:
        return None
    notional = equity / Decimal(config.max_positions)
    quantity = (notional / price).quantize(QTY_STEP, rounding=ROUND_DOWN)
    if quantity <= 0:
        return None
    notional = quantity * price
    margin = notional / Decimal(max(config.leverage, 1))
    return quantity, notional, margin


def load_bars(tickers):
    """Completed daily bars per ticker.

    Args:
        tickers: Stock tickers.

    Returns:
        Dict of ticker to bars DataFrame (failed tickers omitted).
    """
    out = {}
    for ticker in tickers:
        bars = fetch_bars(ticker)
        if bars is not None and not bars.empty:
            out[ticker] = bars
    return out


def run_exits(config, bars_by, prices):
    """Close open trades whose exit rule fired today.

    Args:
        config: ``StockMeanRevConfig``.
        bars_by: Dict of ticker to daily bars.
        prices: Dict of symbol to current price.

    Returns:
        Number of trades closed.
    """
    from signals.models.stock_meanrev import StockMeanRevPaperTrade
    closed = 0
    for trade in StockMeanRevPaperTrade.objects.filter(status='OPEN'):
        bars = bars_by.get(trade.ticker)
        price = prices.get(trade.symbol)
        if bars is None or price is None:
            continue
        closes = bars['close']
        sessions = sessions_since(closes, trade.signal_date)
        status = exit_reason(closes, sessions, config)
        if status:
            close_trade(trade, price, status, config, sessions)
            closed += 1
            logger.info("Stock MR closed %s at %s (%s)", trade.ticker, price, status)
    return closed


def record_signal(ticker, sig, status, skip_reason=''):
    """Store an entry signal once per ticker and session.

    Args:
        ticker: Stock ticker.
        sig: Signal dict from ``entry_signal``.
        status: ``'EXECUTED'`` or ``'SKIPPED'``.
        skip_reason: Why it was not traded.

    Returns:
        Tuple (signal, created).
    """
    from signals.models.stock_meanrev import StockMeanRevSignal, perp_symbol
    return StockMeanRevSignal.objects.get_or_create(
        ticker=ticker,
        signal_date=sig['date'],
        defaults={
            'symbol': perp_symbol(ticker),
            'close': Decimal(str(sig['close'])),
            'rsi': sig['rsi'],
            'ibs': round(sig.get('ibs', 0.5), 4),
            'trend_sma': Decimal(str(sig['trend_sma'])),
            'status': status,
            'skip_reason': skip_reason,
        },
    )


def open_trade(config, ticker, sig, price, equity):
    """Open a paper long on a ticker's perpetual.

    Args:
        config: ``StockMeanRevConfig``.
        ticker: Stock ticker.
        sig: Signal dict from ``entry_signal``.
        price: Current perpetual price.
        equity: Current equity.

    Returns:
        The created trade, or None if it could not be sized.
    """
    from signals.models.stock_meanrev import StockMeanRevPaperTrade, perp_symbol
    sized = position_size(config, equity, price)
    if sized is None:
        return None
    quantity, notional, margin = sized
    return StockMeanRevPaperTrade.objects.create(
        ticker=ticker,
        symbol=perp_symbol(ticker),
        signal_date=sig['date'],
        rsi_at_entry=round(sig['rsi'], 2),
        entry_price=price,
        quantity=quantity,
        notional=notional.quantize(Decimal('0.01')),
        position_size=margin.quantize(Decimal('0.01')),
        leverage=config.leverage,
        entry_time=timezone.now(),
    )


def entry_candidates(config, bars_by, open_tickers):
    """Tickers whose entry rule fired, deepest dip first.

    Args:
        config: ``StockMeanRevConfig``.
        bars_by: Dict of ticker to daily bars.
        open_tickers: Tickers that already hold a position.

    Returns:
        Ranked list of (ticker, signal dict).
    """
    found = []
    for ticker, bars in bars_by.items():
        if ticker in open_tickers:
            continue
        sig = entry_signal(bars, config)
        if sig:
            found.append((ticker, sig))
    return rank_candidates(found)


def take_entry(config, ticker, sig, prices, free):
    """Trade or skip one candidate and record the signal.

    Args:
        config: ``StockMeanRevConfig``.
        ticker: Stock ticker.
        sig: Signal dict.
        prices: Dict of symbol to current price.
        free: Position slots still free.

    Returns:
        The opened trade, or None.
    """
    from signals.models.stock_meanrev import StockMeanRevSignal, perp_symbol
    if StockMeanRevSignal.objects.filter(ticker=ticker, signal_date=sig['date']).exists():
        return None
    price = prices.get(perp_symbol(ticker))
    if free <= 0 or price is None:
        record_signal(ticker, sig, 'SKIPPED', 'slots_full' if free <= 0 else 'no_price')
        return None
    trade = open_trade(config, ticker, sig, price, current_equity(config))
    record_signal(ticker, sig, 'EXECUTED' if trade else 'SKIPPED', '' if trade else 'size')
    if trade:
        logger.info("Stock MR opened %s @ %s (RSI %.1f)", ticker, price, sig['rsi'])
    return trade


def run_entries(config, bars_by, prices):
    """Open new longs while slots are free.

    Args:
        config: ``StockMeanRevConfig``.
        bars_by: Dict of ticker to daily bars.
        prices: Dict of symbol to current price.

    Returns:
        Number of trades opened.
    """
    from signals.models.stock_meanrev import StockMeanRevPaperTrade
    open_qs = StockMeanRevPaperTrade.objects.filter(status='OPEN')
    open_tickers = set(open_qs.values_list('ticker', flat=True))
    free = config.max_positions - len(open_tickers)
    opened = 0
    for ticker, sig in entry_candidates(config, bars_by, open_tickers):
        if take_entry(config, ticker, sig, prices, free):
            opened += 1
            free -= 1
    return opened


def session_due():
    """Latest completed session if it has not been scanned yet.

    Returns:
        Session ``date``, or None when up to date or SPY is
        unavailable. Missed older sessions are not replayed because
        entries fill at the current price.
    """
    days = sessions_to_scan(session_dates(fetch_bars(MARKET_TICKER)), last_done(SCAN_NAME), 1)
    return days[-1] if days else None


def run_scan():
    """One pass per completed session: exits first, then entries.

    Returns:
        Summary dict for the task result, or a skip reason.
    """
    from signals.models.stock_meanrev import StockMeanRevConfig, perp_symbol
    config = StockMeanRevConfig.get_active()
    if not config.enabled:
        return {'skipped': 'disabled'}
    day = session_due()
    if day is None:
        return {'skipped': 'up_to_date'}
    tickers = config.scan_tickers()
    bars_by = load_bars(tickers)
    prices = fetch_prices([perp_symbol(t) for t in bars_by])
    closed = run_exits(config, bars_by, prices)
    opened = run_entries(config, bars_by, prices)
    mark_done(SCAN_NAME, day)
    logger.info("Stock MR scan %s: %d/%d tickers, %d closed, %d opened",
                day, len(bars_by), len(tickers), closed, opened)
    return {'session': day.isoformat(), 'tickers': len(bars_by), 'closed': closed, 'opened': opened}


@shared_task(name='scanner.tasks.stock_meanrev_scanner.scan_stock_meanrev',
             bind=True, max_retries=0)
def scan_stock_meanrev(self):
    """Run the daily stock mean-reversion pass under a Redis lock.

    Returns:
        Summary dict, or a skip reason.
    """
    if not cache.add(SCAN_LOCK_KEY, '1', timeout=SCAN_LOCK_TTL):
        return {'skipped': 'locked'}
    try:
        return run_scan()
    finally:
        cache.delete(SCAN_LOCK_KEY)
