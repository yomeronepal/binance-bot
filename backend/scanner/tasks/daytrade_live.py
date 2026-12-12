"""Live Binance execution for day-trade signals.

When a day-trade signal fires inside an active optimized Day-Trade Session, place
a REAL Binance futures order, sized from the shared futures pool
(FuturesTradingSettings.total_trading_capital / max_active_gw_trades x leverage).

The resulting position is recorded as a FuturesTrade so the existing 30s sync
(sync_futures_trades_with_binance) manages mark price, SL/TP detection and the
SL/TP push notification. Gated hard by FuturesTradingSettings.is_enabled (global
live master switch) AND daytrade_live_enabled; deduped per signal and per symbol.

Every attempt is recorded before any order is sent: a PENDING FuturesTrade
claims the symbol, and the worker thread that talks to Binance writes the
outcome (OPEN, CANCELLED or FAILED/ORPHANED) itself, so a slow exchange or
the caller's wait timing out can never leave a filled position without a
database row. daytrade_live_recovery resolves rows left PENDING by a
crashed worker.
"""
import asyncio
import logging
import threading
from datetime import timedelta
from decimal import Decimal

from django.db import close_old_connections
from django.utils import timezone as dj_timezone

from signals.services.futures_trader import (
    BinanceFuturesTrader,
    OrphanedPositionError,
)

logger = logging.getLogger(__name__)

NEPAL_OFFSET = timedelta(hours=5, minutes=45)


LIVE_ENTRY_NOTE = 'Day-trade live entry'
PENDING_NOTE = f'{LIVE_ENTRY_NOTE} (in-session) | PENDING: order in flight'
ORDER_WAIT_SECONDS = 60

DAYTRADE_MAX_TRADES_PER_SESSION = 2


def _active_session():
    """The active Day-Trade Session covering the current Nepal time, or None."""
    from signals.models.daytrade import DayTradeSession

    npt = dj_timezone.now() + NEPAL_OFFSET
    hour, weekday = npt.hour, npt.weekday()
    for session in DayTradeSession.objects.filter(is_active=True).order_by('start_hour'):
        if session.covers(hour, weekday):
            return session
    return None


def _now_in_active_session():
    """True if the current Nepal time falls inside any active Day-Trade Session."""
    return _active_session() is not None


def _session_window_start_utc(session):
    """UTC datetime for the start of today's occurrence of this session window."""
    npt = dj_timezone.now() + NEPAL_OFFSET
    window_start_npt = npt.replace(hour=session.start_hour, minute=0, second=0, microsecond=0)
    return window_start_npt - NEPAL_OFFSET


def _session_trades_opened(session):
    """Count real day-trade futures entries opened in today's session window."""
    from signals.models.futures import FuturesTrade

    return FuturesTrade.objects.filter(
        entry_time__gte=_session_window_start_utc(session),
        signal__isnull=True,
        error_message__startswith=LIVE_ENTRY_NOTE,
    ).exclude(status='CANCELLED').count()


def _consecutive_loss_halt(threshold, scope_start, engine_filter):
    """True after `threshold` consecutive net-negative closes since the last winner.

    Counts that engine's live futures closes since scope_start, ordered by exit
    time, by realized P/L sign: profit_loss > 0 resets the streak, any close with
    profit_loss <= 0 increments it. Fee-aware and covers every close reason
    (SL, TP, manual cut-loser, reversal) — not just stop-loss exits.
    """
    if not threshold or threshold <= 0 or scope_start is None:
        return False
    from signals.models.futures import FuturesTrade

    closes = (FuturesTrade.objects
              .filter(exit_time__gte=scope_start, status__startswith='CLOSED')
              .filter(**engine_filter)
              .order_by('exit_time')
              .values_list('profit_loss', flat=True))
    streak = 0
    for pnl in closes:
        streak = 0 if (pnl or 0) > 0 else streak + 1
    return streak >= threshold


def daytrade_trading_halted(threshold):
    """Per-engine breaker for the DAY-TRADE engine within its DayTradeSession window."""
    session = _active_session()
    if session is None:
        return False
    return _consecutive_loss_halt(
        threshold, _session_window_start_utc(session),
        {'signal__isnull': True, 'error_message__startswith': LIVE_ENTRY_NOTE},
    )


def _active_trading_session():
    """Active V1 golden-window TradingSession covering the current Nepal time, or None."""
    from signals.models.base import TradingSession

    npt = dj_timezone.now() + NEPAL_OFFSET
    minutes, weekday = npt.hour * 60 + npt.minute, npt.weekday()
    for session in TradingSession.objects.filter(active=True).order_by('start_hour', 'start_minute'):
        start = session.start_hour * 60 + session.start_minute
        end = session.end_hour * 60 + session.end_minute
        if start <= minutes < end and (not session.active_days or weekday in session.active_days):
            return session
    return None


def _trading_session_window_start(session):
    """UTC start of today's occurrence of this V1 golden-window session."""
    npt = dj_timezone.now() + NEPAL_OFFSET
    start_npt = npt.replace(hour=session.start_hour, minute=session.start_minute, second=0, microsecond=0)
    return start_npt - NEPAL_OFFSET


def golden_window_trading_halted(threshold):
    """Per-engine breaker for the V1 GOLDEN-WINDOW engine within its TradingSession window."""
    session = _active_trading_session()
    if session is None:
        return False
    return _consecutive_loss_halt(
        threshold, _trading_session_window_start(session),
        {'signal__isnull': False},
    )


def live_trading_status(engine):
    """Live Binance-futures status for an engine, from settings + the SL breaker.

    engine: 'daytrade' or 'golden_window' (V1). Returns dict with
    live_trading_enabled (config), live_trading_halted (breaker tripped now)
    and binance_live_active (enabled AND not halted).
    """
    from signals.models.futures import FuturesTradingSettings

    settings = FuturesTradingSettings.get_settings()
    threshold = settings.consecutive_sl_halt_threshold
    if engine == 'daytrade':
        enabled = bool(settings.is_enabled and settings.daytrade_live_enabled)
        halted = daytrade_trading_halted(threshold) if enabled else False
    else:
        enabled = bool(settings.is_enabled and settings.gw_auto_trader_enabled)
        halted = golden_window_trading_halted(threshold) if enabled else False
    return {
        'live_trading_enabled': enabled,
        'live_trading_halted': bool(halted),
        'binance_live_active': bool(enabled and not halted),
    }


def _already_attempted(signal):
    """True if a live order was already tried for this signal.

    Args:
        signal: DayTradeSignal being considered.

    Returns:
        True when the signal carries a live order or claimed trade id.
    """
    meta = signal.meta or {}
    return bool(meta.get('live_order_id') or meta.get('live_futures_trade_id'))


def _live_gates_open(signal):
    """Return (settings, reason). settings is None when execution must be skipped."""
    from signals.models.futures import FuturesTradingSettings, FuturesTrade

    settings = FuturesTradingSettings.get_settings()
    if not settings.is_enabled:
        return None, 'futures_master_disabled'
    if not settings.daytrade_live_enabled:
        return None, 'daytrade_live_disabled'
    if _already_attempted(signal):
        return None, 'already_executed'
    session = _active_session()
    if session is None:
        return None, 'not_in_session'
    if _session_trades_opened(session) >= DAYTRADE_MAX_TRADES_PER_SESSION:
        return None, 'session_trade_cap'
    if daytrade_trading_halted(settings.consecutive_sl_halt_threshold):
        return None, 'sl_streak_halt'
    if settings.get_available_gw_trade_slots() <= 0:
        return None, 'no_slots'
    if FuturesTrade.objects.filter(
        symbol=signal.symbol, direction=signal.direction, status__in=['OPEN', 'PENDING']
    ).exists():
        return None, 'existing_position'
    return settings, 'ok'


def _claim_live_trade(signal, settings):
    """Write a PENDING FuturesTrade before any order is sent.

    The row blocks a second entry on the same symbol and direction, counts
    toward the session cap, and is the record the worker fills in.

    Args:
        signal: DayTradeSignal to execute.
        settings: FuturesTradingSettings snapshot.

    Returns:
        The PENDING FuturesTrade.
    """
    from signals.models.futures import FuturesTrade

    trade = FuturesTrade.objects.create(
        signal=None,
        symbol=signal.symbol,
        direction=signal.direction,
        leverage=settings.leverage,
        quantity=Decimal('0'),
        entry_time=dj_timezone.now(),
        stop_loss=signal.stop_loss,
        take_profit=signal.tp1,
        position_size_usdt=settings.per_trade_amount,
        status='PENDING',
        error_message=PENDING_NOTE,
    )
    signal.meta = {**(signal.meta or {}), 'live_futures_trade_id': trade.id}
    signal.save(update_fields=['meta', 'updated_at'])
    return trade


def _protection_note(result):
    """Entry note listing missing SL/TP orders and placement warnings.

    Args:
        result: Dict returned by place_trade_orders.

    Returns:
        The error_message text for an OPEN live trade.
    """
    note = f'{LIVE_ENTRY_NOTE} (in-session)'
    if not result.get('sl_order_id'):
        note += ' | WARNING: no SL order on Binance'
    if not result.get('tp_order_id'):
        note += ' | WARNING: no TP order on Binance'
    warnings = result.get('warnings') or []
    if warnings:
        note += ' | ' + '; '.join(str(w) for w in warnings)
    return note


def _mark_open(trade, signal, result):
    """Fill the claimed row with the executed order and tag the signal.

    Args:
        trade: The PENDING FuturesTrade.
        signal: Originating DayTradeSignal.
        result: Dict returned by place_trade_orders.

    Returns:
        The updated, OPEN FuturesTrade.
    """
    sl_order_id = result.get('sl_order_id')
    tp_order_id = result.get('tp_order_id')
    trade.quantity = result['quantity']
    trade.entry_price = result['entry_price']
    trade.binance_order_id = result['order_id']
    trade.sl_order_id = str(sl_order_id) if sl_order_id else None
    trade.tp_order_id = str(tp_order_id) if tp_order_id else None
    trade.status = 'OPEN'
    trade.error_message = _protection_note(result)
    trade.save()
    if not sl_order_id or not tp_order_id or result.get('warnings'):
        logger.warning("DayTrade live %s %s: %s", signal.direction, signal.symbol,
                       trade.error_message)
    signal.meta = {**(signal.meta or {}), 'live_order_id': str(result['order_id']),
                   'live_futures_trade_id': trade.id}
    signal.save(update_fields=['meta', 'updated_at'])
    return trade


def _mark_cancelled(trade, error):
    """Close the claim of an attempt that left no position.

    Args:
        trade: The PENDING FuturesTrade.
        error: Exception or text explaining why no position was opened.
    """
    trade.status = 'CANCELLED'
    trade.error_message = f'{LIVE_ENTRY_NOTE} | no position: {error}'[:1000]
    trade.save(update_fields=['status', 'error_message', 'updated_at'])


def alert_operator(title, body, trade):
    """Push a CRITICAL notification about a live day-trade position.

    Args:
        title: Notification title.
        body: Notification text.
        trade: FuturesTrade the alert is about.
    """
    try:
        from signals.services.push_notification import broadcast
        broadcast(title=title, body=body, data={
            'type': 'orphaned_position', 'trade_id': str(trade.id),
            'symbol': trade.symbol, 'direction': trade.direction,
        })
    except Exception as exc:
        logger.error("Failed to push live day-trade alert for %s: %s", trade.symbol, exc)


def _mark_orphaned(trade, orphan):
    """Record a filled entry whose SL failed and could not be closed.

    Args:
        trade: The PENDING FuturesTrade.
        orphan: OrphanedPositionError from place_trade_orders.
    """
    trade.status = 'FAILED'
    trade.quantity = orphan.quantity
    trade.entry_price = orphan.entry_price
    trade.error_message = f'{LIVE_ENTRY_NOTE} | ORPHANED: {orphan.reason}'[:1000]
    trade.save()
    logger.critical("DayTrade ORPHANED position %s %s qty=%s: %s - MANUAL CLOSE REQUIRED",
                    trade.direction, trade.symbol, orphan.quantity, orphan.reason)
    alert_operator(f"CRITICAL: Orphan {trade.symbol}",
                   f"{trade.direction} {orphan.quantity} {trade.symbol} has no SL and "
                   "auto-close failed. Close MANUALLY on Binance NOW.", trade)


def _record_outcome(trade, signal, result, error):
    """Write the result of an order attempt onto the claimed row.

    Args:
        trade: The PENDING FuturesTrade.
        signal: Originating DayTradeSignal.
        result: Dict from place_trade_orders, or None.
        error: Exception raised by the attempt, or None.

    Returns:
        The FuturesTrade.
    """
    if isinstance(error, OrphanedPositionError):
        _mark_orphaned(trade, error)
    elif error or not result:
        _mark_cancelled(trade, error or 'no result')
    else:
        _mark_open(trade, signal, result)
    return trade


async def _submit_orders(symbol, direction, leverage, margin, stop_loss, take_profit):
    """Place entry + SL/TP on Binance.

    Args:
        symbol: Trading pair.
        direction: LONG or SHORT.
        leverage: Leverage multiplier.
        margin: Margin in USDT.
        stop_loss: Stop price.
        take_profit: Target price.

    Returns:
        Dict from place_trade_orders.

    Raises:
        Exception: When the entry is not placed or not filled.
        OrphanedPositionError: When the entry filled but has no SL.
    """
    trader = BinanceFuturesTrader(use_testnet=False)
    try:
        symbol_info = await trader.get_symbol_info(symbol)
        if not symbol_info:
            raise Exception(f"No symbol info for {symbol}")
        price = await trader.get_current_price(symbol)
        if not price:
            raise Exception(f"No current price for {symbol}")
        return await trader.place_trade_orders(
            symbol, direction, leverage, margin,
            stop_loss, take_profit, symbol_info, price,
        )
    finally:
        await trader.close()


def _run_and_record(trade, signal, order_args):
    """Worker body: place the orders, then record the outcome.

    Runs to completion even after the caller stops waiting, so a late
    fill still lands on the claimed row.

    Args:
        trade: The PENDING FuturesTrade.
        signal: Originating DayTradeSignal.
        order_args: Positional arguments for _submit_orders.
    """
    result, error = None, None
    loop = asyncio.new_event_loop()
    try:
        result = loop.run_until_complete(_submit_orders(*order_args))
    except Exception as exc:
        error = exc
    finally:
        loop.close()
    try:
        close_old_connections()
        _record_outcome(trade, signal, result, error)
    except Exception as exc:
        logger.critical("DayTrade live: could not record outcome of FuturesTrade %s (%s %s): %s"
                        " - recovery will check Binance", trade.id, trade.direction,
                        trade.symbol, exc)
    finally:
        close_old_connections()


def _execute_in_worker(trade, signal, order_args):
    """Run _run_and_record in a thread and wait up to ORDER_WAIT_SECONDS.

    Args:
        trade: The PENDING FuturesTrade.
        signal: Originating DayTradeSignal.
        order_args: Positional arguments for _submit_orders.

    Returns:
        True if the worker finished within the wait.
    """
    thread = threading.Thread(target=_run_and_record, args=(trade, signal, order_args),
                              daemon=False)
    thread.start()
    thread.join(timeout=ORDER_WAIT_SECONDS)
    return not thread.is_alive()


def maybe_execute_live_daytrade(signal):
    """Execute a real Binance order for a day-trade signal if all live gates pass.

    Failure-isolated and idempotent. The attempt is claimed as a PENDING
    FuturesTrade first; the worker records the outcome on it.

    Args:
        signal: DayTradeSignal that just opened a paper trade.

    Returns:
        The OPEN FuturesTrade on success, the PENDING one while the
        order is still in flight (it may yet fill, so callers count it
        against their caps), else None.
    """
    settings, reason = _live_gates_open(signal)
    if settings is None:
        logger.debug("DayTrade live skip %s: %s", signal.symbol, reason)
        return None

    trade = _claim_live_trade(signal, settings)
    order_args = (signal.symbol, signal.direction, settings.leverage,
                  settings.per_trade_amount, signal.stop_loss, signal.tp1)
    if not _execute_in_worker(trade, signal, order_args):
        logger.warning("DayTrade live order for %s still running after %ss; the worker "
                       "will record it on FuturesTrade %s", signal.symbol,
                       ORDER_WAIT_SECONDS, trade.id)
        return trade
    trade.refresh_from_db()
    if trade.status != 'OPEN':
        logger.error("DayTrade live order failed for %s: %s", signal.symbol, trade.error_message)
        return None
    logger.info("DayTrade LIVE opened: %s %s qty=%s @ %s (FuturesTrade %s)",
                signal.direction, signal.symbol, trade.quantity, trade.entry_price, trade.id)
    return trade
