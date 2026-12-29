"""Resolve live day-trade and breakout entries left PENDING by a crash.

maybe_execute_live_daytrade and maybe_execute_live_breakout claim every
attempt as a PENDING FuturesTrade
and its worker thread records the outcome. If the process dies mid-order
the row stays PENDING and the exchange may hold a position nobody tracks.
This task checks Binance for each stale claim:

* matching position found -> the row becomes OPEN with Binance's size and
  entry, so the 30s sync manages it, and the operator is alerted (louder
  if no stop-loss order is on the exchange);
* no position -> the row becomes CANCELLED;
* Binance unreachable -> the row stays PENDING and is retried next run.
"""
import asyncio
import logging
from datetime import timedelta
from decimal import Decimal

from celery import shared_task
from django.utils import timezone as dj_timezone

from scanner.tasks import breakout_live
from scanner.tasks.daytrade_live import (
    LIVE_ENTRY_NOTE,
    PENDING_NOTE,
    alert_operator,
)
from signals.services.futures_trader import BinanceFuturesTrader

logger = logging.getLogger(__name__)

STALE_AFTER = timedelta(minutes=10)
PENDING_NOTES = (PENDING_NOTE, breakout_live.PENDING_NOTE)


def entry_note(trade):
    """Note prefix of the engine that claimed a live trade.

    Args:
        trade: FuturesTrade claim.

    Returns:
        The breakout or day-trade entry note.
    """
    if (trade.error_message or '').startswith(breakout_live.LIVE_NOTE):
        return breakout_live.LIVE_NOTE
    return LIVE_ENTRY_NOTE


def stale_pending_trades(now=None):
    """Live day-trade and breakout claims still PENDING after STALE_AFTER.

    Args:
        now: Reference time; defaults to the current time.

    Returns:
        QuerySet of FuturesTrade rows.
    """
    from signals.models.futures import FuturesTrade

    now = now or dj_timezone.now()
    return FuturesTrade.objects.filter(
        status='PENDING', signal__isnull=True,
        error_message__in=PENDING_NOTES, entry_time__lt=now - STALE_AFTER,
    )


def matching_position(positions, trade):
    """The Binance position on the trade's symbol and side, or None.

    Args:
        positions: Non-zero positions from get_open_positions.
        trade: The PENDING FuturesTrade.

    Returns:
        The position dict, or None.
    """
    for pos in positions:
        amount = float(pos.get('positionAmt', 0))
        side = 'LONG' if amount > 0 else 'SHORT'
        if pos.get('symbol') == trade.symbol and amount and side == trade.direction:
            return pos
    return None


async def _fetch_exchange_state(symbols):
    """Open positions and SL presence per symbol from Binance.

    Args:
        symbols: Symbols whose stop-loss orders to check.

    Returns:
        (positions, {symbol: sl_present}).

    Raises:
        Exception: When positions cannot be fetched.
    """
    trader = BinanceFuturesTrader(use_testnet=False)
    try:
        positions = await trader.get_open_positions(raise_on_error=True)
        protection = {}
        for symbol in symbols:
            sl_present, _tp_present = await trader._check_sl_tp_on_exchange(symbol)
            protection[symbol] = sl_present
        return positions, protection
    finally:
        await trader.close()


def _tracked_elsewhere(trade):
    """True if another live trade already holds this symbol and side.

    Args:
        trade: The PENDING FuturesTrade.

    Returns:
        True when an OPEN FuturesTrade on the same symbol/direction exists.
    """
    from signals.models.futures import FuturesTrade

    return FuturesTrade.objects.filter(
        symbol=trade.symbol, direction=trade.direction, status='OPEN',
    ).exclude(pk=trade.pk).exists()


def adopt_position(trade, position, sl_present):
    """Turn a stale claim into an OPEN trade from Binance's position.

    Args:
        trade: The PENDING FuturesTrade.
        position: Binance position dict for the trade's symbol/side.
        sl_present: Whether a stop-loss order is on the exchange.
    """
    trade.quantity = Decimal(str(abs(float(position['positionAmt']))))
    trade.entry_price = Decimal(str(position.get('entryPrice') or 0)) or None
    trade.status = 'OPEN'
    warning = '' if sl_present else ' | WARNING: no SL order on Binance'
    note = entry_note(trade)
    suffix = ' (in-session)' if note == LIVE_ENTRY_NOTE else ''
    trade.error_message = f'{note}{suffix} | RECOVERED from Binance{warning}'
    trade.save()
    headline = "NO STOP-LOSS" if not sl_present else "recovered"
    logger.critical("DayTrade live %s %s %s qty=%s (FuturesTrade %s)",
                    headline, trade.direction, trade.symbol, trade.quantity, trade.id)
    alert_operator(f"Live position {headline}: {trade.symbol}",
                   f"{trade.direction} {trade.quantity} {trade.symbol} was found on Binance "
                   "after its order worker stopped. Check its SL/TP on Binance.", trade)


def cancel_claim(trade, reason):
    """Mark a stale claim as an attempt that left no position.

    Args:
        trade: The PENDING FuturesTrade.
        reason: Text stored on the row.
    """
    trade.status = 'CANCELLED'
    trade.error_message = f'{entry_note(trade)} | no position: {reason}'
    trade.save(update_fields=['status', 'error_message', 'updated_at'])


def flag_ambiguous(trade):
    """Fail a claim whose position cannot be told apart from another trade.

    Args:
        trade: The PENDING FuturesTrade.
    """
    trade.status = 'FAILED'
    trade.error_message = (f'{entry_note(trade)} | UNRESOLVED: another open trade holds '
                           f'{trade.symbol} {trade.direction}; check Binance size')
    trade.save(update_fields=['status', 'error_message', 'updated_at'])
    alert_operator(f"Check {trade.symbol} on Binance",
                   f"A live {trade.direction} order on {trade.symbol} was interrupted "
                   "while another trade holds the same side. Check the position size.", trade)


def resolve_claim(trade, positions, protection):
    """Apply the right outcome to one stale claim.

    Args:
        trade: The PENDING FuturesTrade.
        positions: Non-zero Binance positions.
        protection: {symbol: sl_present}.

    Returns:
        'adopted', 'cancelled' or 'ambiguous'.
    """
    position = matching_position(positions, trade)
    if position is None:
        cancel_claim(trade, 'worker stopped, nothing on Binance')
        return 'cancelled'
    if _tracked_elsewhere(trade):
        flag_ambiguous(trade)
        return 'ambiguous'
    adopt_position(trade, position, protection.get(trade.symbol, False))
    return 'adopted'


def reconcile_pending_live_daytrades():
    """Resolve every stale live claim against Binance.

    Returns:
        Dict counting outcomes, or {'error': ...} if Binance failed.
    """
    stale = list(stale_pending_trades())
    if not stale:
        return {'stale': 0}
    try:
        positions, protection = asyncio.run(
            _fetch_exchange_state(sorted({t.symbol for t in stale})))
    except Exception as exc:
        logger.error("DayTrade live recovery: Binance unavailable, retrying later: %s", exc)
        return {'stale': len(stale), 'error': str(exc)}
    counts = {'stale': len(stale)}
    for trade in stale:
        outcome = resolve_claim(trade, positions, protection)
        counts[outcome] = counts.get(outcome, 0) + 1
    return counts


@shared_task(name='scanner.tasks.daytrade_live_recovery.reconcile_pending_live_daytrades')
def reconcile_pending_live_daytrades_task():
    """Celery entry point for reconcile_pending_live_daytrades."""
    return reconcile_pending_live_daytrades()
