"""Live Binance execution for breakout-retest fills.

When the breakout-retest monitor fills a paper trade, place a REAL
Binance futures market entry with the paper trade's stop and target,
sized from the shared futures pool (total_trading_capital /
max_active_gw_trades margin at the configured leverage).

Gated by FuturesTradingSettings.is_enabled (global master switch) AND
breakout_live_enabled, capped at breakout_max_live_trades open live
breakout positions and by the shared max_concurrent_trades slots. Fills
older than MAX_FILL_AGE (a monitor catching up after downtime) and
prices that ran more than MAX_CHASE_PCT past the paper entry are not
sent.

Every attempt is claimed as a PENDING FuturesTrade before any order is
sent; the worker thread records OPEN, CANCELLED or FAILED (orphaned)
on it, and daytrade_live_recovery resolves rows a crashed worker left
PENDING. The existing 30s sync manages the open position. When the
paper trade hits its time stop, the live position is market-closed.
"""
import asyncio
import logging
import threading
from datetime import timedelta
from decimal import Decimal

from django.db import close_old_connections
from django.utils import timezone as dj_timezone

from signals.services.futures_trader import BinanceFuturesTrader, OrphanedPositionError

logger = logging.getLogger(__name__)

LIVE_NOTE = 'Breakout live entry'
PENDING_NOTE = f'{LIVE_NOTE} | PENDING: order in flight'
ORDER_WAIT_SECONDS = 60
MAX_FILL_AGE = timedelta(minutes=3)
MAX_CHASE_PCT = Decimal('0.5')


class PriceMovedError(Exception):
    """The market left the paper fill's range before the order was sent."""


def live_breakout_trades():
    """Live breakout FuturesTrades (every status).

    Returns:
        QuerySet of FuturesTrade rows created by this executor.
    """
    from signals.models.futures import FuturesTrade

    return FuturesTrade.objects.filter(signal__isnull=True, error_message__startswith=LIVE_NOTE)


def is_breakout_live(trade):
    """True if a FuturesTrade was opened by this executor.

    Args:
        trade: FuturesTrade.

    Returns:
        Whether its note marks it as a live breakout entry.
    """
    return trade.signal_id is None and (trade.error_message or '').startswith(LIVE_NOTE)


def _symbol_busy(symbol):
    """True if any live position or claim holds the symbol.

    Args:
        symbol: Futures symbol.

    Returns:
        Whether an OPEN or PENDING FuturesTrade exists on it.
    """
    from signals.models.futures import FuturesTrade

    return FuturesTrade.objects.filter(symbol=symbol, status__in=['OPEN', 'PENDING']).exists()


def _gate_reason(paper, settings, now):
    """Why a paper fill must not go live, or '' when it may.

    Args:
        paper: BreakoutRetestPaperTrade that just filled.
        settings: FuturesTradingSettings.
        now: Current aware datetime.

    Returns:
        Skip reason string.
    """
    checks = [
        (not settings.is_enabled, 'futures_master_disabled'),
        (not settings.breakout_live_enabled, 'breakout_live_disabled'),
        (paper.live_trade_id is not None, 'already_executed'),
        (paper.status != 'OPEN', 'paper_closed'),
        (now - paper.entry_time > MAX_FILL_AGE, 'stale_fill'),
        (live_breakout_trades().filter(status__in=['OPEN', 'PENDING']).count()
         >= settings.breakout_max_live_trades, 'strategy_cap'),
        (settings.get_available_gw_trade_slots() <= 0, 'no_slots'),
        (_symbol_busy(paper.symbol), 'existing_position'),
    ]
    return next((reason for failed, reason in checks if failed), '')


def _claim(paper, settings):
    """Write a PENDING FuturesTrade before any order is sent.

    Args:
        paper: BreakoutRetestPaperTrade to execute.
        settings: FuturesTradingSettings snapshot.

    Returns:
        The PENDING FuturesTrade.
    """
    from signals.models.futures import FuturesTrade

    trade = FuturesTrade.objects.create(
        signal=None, symbol=paper.symbol, direction=paper.direction,
        leverage=settings.leverage, quantity=Decimal('0'), entry_time=dj_timezone.now(),
        stop_loss=paper.stop_loss, take_profit=paper.take_profit,
        position_size_usdt=settings.per_trade_amount, status='PENDING', error_message=PENDING_NOTE,
    )
    paper.live_trade_id = trade.id
    paper.save(update_fields=['live_trade_id'])
    return trade


def price_guard(direction, entry, stop, target, price):
    """Raise when the live price is no longer a valid entry.

    Args:
        direction: 'LONG' or 'SHORT'.
        entry: Paper fill price.
        stop: Stop price.
        target: Target price.
        price: Current market price.

    Raises:
        PriceMovedError: When price is past the stop or target, or
            more than MAX_CHASE_PCT beyond the paper entry.
    """
    side = 1 if direction == 'LONG' else -1
    price, entry = Decimal(str(price)), Decimal(str(entry))
    if side * (price - Decimal(str(stop))) <= 0 or side * (price - Decimal(str(target))) >= 0:
        raise PriceMovedError(f'price {price} is outside stop {stop} / target {target}')
    chase = side * (price - entry) / entry * 100
    if chase > MAX_CHASE_PCT:
        raise PriceMovedError(f'price {price} is {chase:.2f}% past the fill {entry}')


async def _submit(trade, paper_entry):
    """Check the price, then place entry + SL/TP on Binance.

    Args:
        trade: The PENDING FuturesTrade (symbol, side, levels, size).
        paper_entry: The paper trade's fill price.

    Returns:
        Dict from place_trade_orders.

    Raises:
        PriceMovedError: When the price guard fails (nothing sent).
        OrphanedPositionError: When the entry filled but has no SL.
        Exception: When the entry is not placed or not filled.
    """
    trader = BinanceFuturesTrader(use_testnet=False)
    try:
        symbol_info = await trader.get_symbol_info(trade.symbol)
        price = await trader.get_current_price(trade.symbol)
        if not symbol_info or not price:
            raise Exception(f'No symbol info or price for {trade.symbol}')
        price_guard(trade.direction, paper_entry, trade.stop_loss, trade.take_profit, price)
        return await trader.place_trade_orders(
            trade.symbol, trade.direction, trade.leverage, trade.position_size_usdt,
            trade.stop_loss, trade.take_profit, symbol_info, price,
        )
    finally:
        await trader.close()


def _protection_note(result):
    """Entry note listing missing SL/TP orders and placement warnings.

    Args:
        result: Dict returned by place_trade_orders.

    Returns:
        The error_message text for an OPEN live trade.
    """
    parts = [LIVE_NOTE]
    if not result.get('sl_order_id'):
        parts.append('WARNING: no SL order on Binance')
    if not result.get('tp_order_id'):
        parts.append('WARNING: no TP order on Binance')
    parts += [str(w) for w in result.get('warnings') or []]
    return ' | '.join(parts)


def _mark_open(trade, result):
    """Fill the claimed row with the executed order.

    Args:
        trade: The PENDING FuturesTrade.
        result: Dict returned by place_trade_orders.
    """
    sl_order_id, tp_order_id = result.get('sl_order_id'), result.get('tp_order_id')
    trade.quantity = result['quantity']
    trade.entry_price = result['entry_price']
    trade.binance_order_id = result['order_id']
    trade.sl_order_id = str(sl_order_id) if sl_order_id else None
    trade.tp_order_id = str(tp_order_id) if tp_order_id else None
    trade.status = 'OPEN'
    trade.error_message = _protection_note(result)
    trade.save()
    logger.info("Breakout LIVE opened %s %s qty=%s @ %s (FuturesTrade %s)",
                trade.direction, trade.symbol, trade.quantity, trade.entry_price, trade.id)


def _mark_cancelled(trade, error):
    """Close the claim of an attempt that left no position.

    Args:
        trade: The PENDING FuturesTrade.
        error: Exception or text explaining why no position opened.
    """
    trade.status = 'CANCELLED'
    trade.error_message = f'{LIVE_NOTE} | no position: {error}'[:1000]
    trade.save(update_fields=['status', 'error_message', 'updated_at'])
    logger.info("Breakout live %s %s not sent: %s", trade.direction, trade.symbol, error)


def _mark_orphaned(trade, orphan):
    """Record a filled entry whose SL failed and could not be closed.

    Args:
        trade: The PENDING FuturesTrade.
        orphan: OrphanedPositionError from place_trade_orders.
    """
    from scanner.tasks.daytrade_live import alert_operator

    trade.status = 'FAILED'
    trade.quantity = orphan.quantity
    trade.entry_price = orphan.entry_price
    trade.error_message = f'{LIVE_NOTE} | ORPHANED: {orphan.reason}'[:1000]
    trade.save()
    logger.critical("Breakout ORPHANED position %s %s qty=%s: %s - MANUAL CLOSE REQUIRED",
                    trade.direction, trade.symbol, orphan.quantity, orphan.reason)
    alert_operator(f"CRITICAL: Orphan {trade.symbol}",
                   f"{trade.direction} {orphan.quantity} {trade.symbol} has no SL and "
                   "auto-close failed. Close MANUALLY on Binance NOW.", trade)


def record_outcome(trade, result, error):
    """Write the result of an order attempt onto the claimed row.

    Args:
        trade: The PENDING FuturesTrade.
        result: Dict from place_trade_orders, or None.
        error: Exception raised by the attempt, or None.
    """
    if isinstance(error, OrphanedPositionError):
        _mark_orphaned(trade, error)
    elif error or not result:
        _mark_cancelled(trade, error or 'no result')
    else:
        _mark_open(trade, result)


def _run_and_record(trade, paper_entry):
    """Worker body: place the orders, then record the outcome.

    Args:
        trade: The PENDING FuturesTrade.
        paper_entry: The paper trade's fill price.
    """
    result, error = None, None
    loop = asyncio.new_event_loop()
    try:
        result = loop.run_until_complete(_submit(trade, paper_entry))
    except Exception as exc:
        error = exc
    finally:
        loop.close()
    try:
        close_old_connections()
        record_outcome(trade, result, error)
    except Exception as exc:
        logger.critical("Breakout live: could not record FuturesTrade %s (%s %s): %s"
                        " - recovery will check Binance", trade.id, trade.direction, trade.symbol, exc)
    finally:
        close_old_connections()


def maybe_execute_live_breakout(paper):
    """Send a real Binance order for a paper fill if every gate passes.

    Failure-isolated and idempotent: the paper trade's live_trade_id
    blocks a second attempt.

    Args:
        paper: BreakoutRetestPaperTrade that just filled.

    Returns:
        The FuturesTrade (OPEN, or PENDING while the order is still in
        flight), or None when skipped or not opened.
    """
    from signals.models.futures import FuturesTradingSettings

    settings = FuturesTradingSettings.get_settings()
    reason = _gate_reason(paper, settings, dj_timezone.now())
    if reason:
        logger.debug("Breakout live skip %s: %s", paper.symbol, reason)
        return None
    trade = _claim(paper, settings)
    thread = threading.Thread(target=_run_and_record, args=(trade, paper.entry_price), daemon=False)
    thread.start()
    thread.join(timeout=ORDER_WAIT_SECONDS)
    if thread.is_alive():
        logger.warning("Breakout live order for %s still running; FuturesTrade %s stays PENDING",
                       paper.symbol, trade.id)
        return trade
    trade.refresh_from_db()
    return trade if trade.status == 'OPEN' else None


def close_live_on_time_stop(paper):
    """Market-close the live position of a paper trade that timed out.

    Args:
        paper: BreakoutRetestPaperTrade closed with CLOSED_TIME.

    Returns:
        True when a live position was closed, else False.
    """
    from scanner.tasks.daytrade_live import alert_operator
    from scanner.tasks.golden_window_trader import _close_futures_position

    trade = live_breakout_trades().filter(pk=paper.live_trade_id, status='OPEN').first()
    if trade is None:
        return False
    exit_price = _close_futures_position(trade)
    if exit_price is None:
        alert_operator(f"Close {trade.symbol} on Binance",
                       f"Breakout {trade.direction} {trade.symbol} reached its "
                       "time stop but the market close failed. Close it manually.", trade)
        return False
    trade.close_trade(exit_price, 'CLOSED_MANUAL')
    trade.error_message = f'{LIVE_NOTE} | time stop: closed after the max hold'
    trade.save()
    logger.info("Breakout LIVE time stop closed %s %s @ %s", trade.direction, trade.symbol, exit_price)
    return True
