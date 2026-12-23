"""Execution + monitoring for the day-trade paper-trading system.

Two tasks, both on the dedicated ``daytrade`` queue:

- open_daytrade_positions: opens a DayTradePaperTrade from each ACTIVE
  DayTradeSignal, sized so the initial stop risks ``risk_per_trade_pct`` of
  the account balance.
- monitor_daytrade_positions: walks open trades against the live price,
  filling TP1 (50%) and TP2 (30%), trailing the 20% runner at the configured
  ATR multiple, honouring the stop, recording each leg as a DayTradeTradeExit,
  and rolling up account metrics.
"""
import asyncio
import logging
from decimal import Decimal

from asgiref.sync import sync_to_async
from celery import shared_task
from django.conf import settings
from django.utils import timezone

from scanner.services.binance_futures_client import BinanceFuturesClient
from scanner.strategies.daytrade_signal_engine import DayTradeSignalConfig

logger = logging.getLogger(__name__)

OPEN_STATUSES = ['PENDING', 'OPEN', 'PARTIAL']
CLOSE_STATUS = {
    'SL': 'CLOSED_SL',
    'TRAIL': 'CLOSED_TRAIL',
    'TP': 'CLOSED_TP',
    'MANUAL': 'CLOSED_MANUAL',
}


def _get_or_create_account():
    """Return the system-wide day-trade account, creating it if needed."""
    from signals.models.daytrade import DayTradePaperAccount
    account, _created = DayTradePaperAccount.objects.get_or_create(user=None)
    return account


def _active_config():
    """Load the active DayTradeStrategyConfig as an engine config."""
    from signals.models.daytrade import DayTradeStrategyConfig
    return DayTradeSignalConfig.from_db(DayTradeStrategyConfig.get_active()), DayTradeStrategyConfig.get_active()


def _position_size(db_config, entry, stop_loss):
    """Size a trade with fixed margin and leverage.

    notional = margin x leverage; quantity = notional / entry. P/L is then
    (price move) x quantity, so it already reflects leverage.
    """
    if entry <= 0:
        return None
    margin = db_config.margin_per_trade
    leverage = db_config.leverage
    notional = margin * leverage
    quantity = notional / entry
    return {
        'quantity': quantity,
        'margin': margin,
        'leverage': leverage,
        'stop_distance': abs(entry - stop_loss),
    }


def _breaker_skip_reason():
    """Breaker tag for a new system day-trade; '' on any error."""
    try:
        from signals.models.daytrade import DayTradePaperTrade
        from signals.services.skip_reason import breaker_skip_reason
        return breaker_skip_reason(DayTradePaperTrade, {'user__isnull': True})
    except Exception:
        return ''


def _streak_pause_reason(db_config):
    """Streak-pause tag for a new system day-trade; '' on any error.

    Args:
        db_config: Active DayTradeStrategyConfig.

    Returns:
        'streak_pause' while a losing-run pause is in force, else ''.
    """
    try:
        from signals.models.daytrade import DayTradePaperTrade
        from signals.services.skip_reason import streak_pause_reason
        return streak_pause_reason(
            DayTradePaperTrade, {'user__isnull': True},
            getattr(db_config, 'pause_after_losses', 0) or 0,
            getattr(db_config, 'pause_hours', 0) or 0,
        )
    except Exception:
        return ''


def _skip_reason(db_config):
    """Live-gate tag for a new system day-trade.

    Args:
        db_config: Active DayTradeStrategyConfig.

    Returns:
        'streak_pause', 'breaker' or '' (taken).
    """
    return _streak_pause_reason(db_config) or _breaker_skip_reason()


def _open_trade_from_signal(signal, db_config):
    """Create a DayTradePaperTrade sized to a fixed margin x leverage."""
    from signals.models.daytrade import DayTradePaperTrade

    sizing = _position_size(db_config, signal.entry, signal.stop_loss)
    if not sizing or sizing['quantity'] <= 0:
        return None

    now = timezone.now()
    return DayTradePaperTrade.objects.create(
        signal=signal,
        symbol=signal.symbol,
        direction=signal.direction,
        market_type=signal.market_type,
        timeframe=signal.entry_timeframe,
        confidence=signal.confidence,
        is_priority=signal.is_priority,
        entry_price=signal.entry,
        entry_time=now,
        position_size=sizing['margin'],
        quantity=sizing['quantity'],
        remaining_quantity=sizing['quantity'],
        initial_stop_loss=signal.stop_loss,
        stop_loss=signal.stop_loss,
        tp1_price=signal.tp1,
        tp2_price=signal.tp2,
        atr_at_entry=signal.atr,
        account_risk_pct=db_config.risk_per_trade_pct,
        stop_distance=sizing['stop_distance'],
        leverage=sizing['leverage'],
        skip_reason=_skip_reason(db_config),
        status='OPEN',
    )


DAYTRADE_MAX_LIVE_PER_SCAN = 1


def _maybe_execute_live(signal):
    """Place a real Binance order for the signal if live day-trade gates pass.

    Returns the opened FuturesTrade (truthy) or None.
    """
    try:
        from scanner.tasks.daytrade_live import maybe_execute_live_daytrade
        return maybe_execute_live_daytrade(signal)
    except Exception as exc:
        logger.warning("DayTrade live execution error for %s: %s", signal.symbol, exc)
        return None


def direction_cap_reached(open_count, cap):
    """True when ``open_count`` trades already fill a direction cap.

    Args:
        open_count: Open system trades in the signal's direction.
        cap: max_open_same_direction from the config (0 = no cap).

    Returns:
        Whether a new trade in that direction must be refused.
    """
    return bool(cap) and cap > 0 and open_count >= cap


def _direction_capped(direction, db_config):
    """True when open system trades in ``direction`` already fill the cap."""
    from signals.models.daytrade import DayTradePaperTrade
    cap = getattr(db_config, 'max_open_same_direction', 0) or 0
    if cap <= 0:
        return False
    open_count = DayTradePaperTrade.objects.filter(
        user__isnull=True, direction=direction, status__in=OPEN_STATUSES,
    ).count()
    return direction_cap_reached(open_count, cap)


def _expire_capped_signal(signal):
    """Expire a signal refused by the direction cap so it never opens late."""
    signal.status = 'EXPIRED'
    signal.meta = {**(signal.meta or {}), 'skip_reason': 'direction_cap'}
    signal.save(update_fields=['status', 'meta', 'updated_at'])
    logger.info("DayTrade %s %s expired: direction cap reached", signal.direction, signal.symbol)


@shared_task(name='scanner.tasks.daytrade_executor.open_daytrade_positions', bind=True, max_retries=0)
def open_daytrade_positions(self):
    """Open paper trades from ACTIVE day-trade signals.

    A signal is traded once (it stays ACTIVE after its trade closes), only
    while its symbol has no open trade, and only while open trades in its
    direction are below ``max_open_same_direction``; a signal refused by
    that cap is expired so it cannot open later at a stale price.
    """
    from signals.models.daytrade import DayTradeSignal, DayTradePaperTrade

    _, db_config = _active_config()
    account = _get_or_create_account()
    opened = 0
    live_opened = 0

    for signal in DayTradeSignal.objects.filter(status='ACTIVE').order_by('created_at'):
        if signal.confidence is not None and signal.confidence < db_config.min_confidence:
            continue
        if DayTradePaperTrade.objects.filter(signal=signal).exists():
            continue
        if DayTradePaperTrade.objects.filter(symbol=signal.symbol, status__in=OPEN_STATUSES).exists():
            continue
        if _direction_capped(signal.direction, db_config):
            _expire_capped_signal(signal)
            continue
        trade = _open_trade_from_signal(signal, db_config)
        if trade:
            opened += 1
            logger.info("DayTrade opened %s %s @ %s", trade.direction, trade.symbol, trade.entry_price)
            if (not trade.skip_reason and live_opened < DAYTRADE_MAX_LIVE_PER_SCAN
                    and _maybe_execute_live(signal)):
                live_opened += 1

    if opened:
        account.last_trade_at = timezone.now()
        account.save(update_fields=['last_trade_at'])
    return {'opened': opened}


def _is_long(trade):
    return trade.direction == 'LONG'


def _target_hit(trade, price, target) -> bool:
    """True if price reached a take-profit target."""
    return price >= target if _is_long(trade) else price <= target


def _stop_hit(trade, price, stop) -> bool:
    """True if price reached a stop level."""
    return price <= stop if _is_long(trade) else price >= stop


def _leg_pnl(trade, price, quantity) -> Decimal:
    """Realized P/L for closing ``quantity`` at ``price``."""
    if _is_long(trade):
        return (price - trade.entry_price) * quantity
    return (trade.entry_price - price) * quantity


def _record_exit(trade, exit_type, price, quantity, now):
    """Create a DayTradeTradeExit leg and accrue realized P/L."""
    from signals.models.daytrade import DayTradeTradeExit
    pnl = _leg_pnl(trade, price, quantity)
    DayTradeTradeExit.objects.create(
        trade=trade, exit_type=exit_type, price=price,
        quantity=quantity, pnl=pnl, exit_time=now,
    )
    trade.remaining_quantity -= quantity
    trade.realized_pnl += pnl


def _partial_exit(trade, exit_type, price, close_pct, now):
    """Close ``close_pct`` of the original quantity as one leg."""
    leg_qty = trade.quantity * (Decimal(str(close_pct)) / Decimal('100'))
    leg_qty = min(leg_qty, trade.remaining_quantity)
    if leg_qty > 0:
        _record_exit(trade, exit_type, price, leg_qty, now)


def _cost_rates():
    """Return (taker fee, slippage, 8h funding) rates, overridable via settings."""
    return (
        Decimal(str(getattr(settings, 'DAYTRADE_TAKER_FEE_RATE', '0.0004'))),
        Decimal(str(getattr(settings, 'DAYTRADE_SLIPPAGE_RATE', '0.0002'))),
        Decimal(str(getattr(settings, 'DAYTRADE_FUNDING_RATE_8H', '0.0001'))),
    )


def _maker_rate():
    """Maker fee rate for resting limit orders, overridable via settings."""
    return Decimal(str(getattr(settings, 'DAYTRADE_MAKER_FEE_RATE', '0.0002')))


def _trade_cost(trade, exit_price, now, maker_exit=False):
    """Estimate round-trip cost: fees + slippage on turnover, plus funding.

    Mirrors the backtest engine's cost model so live-paper P/L reflects the
    same fees a real fill would incur. Both legs pay taker fee plus
    slippage, except a ``maker_exit`` leg, which pays the maker fee only.

    Args:
        trade: Trade with quantity, entry_price and entry_time.
        exit_price: Exit fill price.
        now: Exit time, for funding intervals.
        maker_exit: True when the exit filled as a resting limit order.

    Returns:
        Total cost as a Decimal.
    """
    taker, slippage, funding_8h = _cost_rates()
    entry_notional = trade.quantity * trade.entry_price
    exit_notional = trade.quantity * exit_price
    exit_rate = _maker_rate() if maker_exit else taker + slippage
    cost = entry_notional * (taker + slippage) + exit_notional * exit_rate
    if trade.entry_time and now:
        hours = (now - trade.entry_time).total_seconds() / 3600
        intervals = int(hours // 8)
        if intervals > 0:
            cost += entry_notional * funding_8h * Decimal(intervals)
    return cost


def _finalize(trade, status, price, now, maker_exit=False):
    """Mark a trade fully closed and finalise its P/L, net of trading costs."""
    cost = _trade_cost(trade, price, now, maker_exit)
    trade.fees_paid = cost
    trade.profit_loss = trade.realized_pnl - cost
    if trade.position_size:
        trade.profit_loss_percentage = (trade.profit_loss / trade.position_size) * Decimal('100')
    trade.exit_price = price
    trade.exit_time = now
    trade.status = status


def _close_remaining(trade, exit_type, price, now, maker_exit=False):
    """Close all remaining quantity at ``price`` and finalise the trade."""
    if trade.remaining_quantity > 0:
        _record_exit(trade, exit_type, price, trade.remaining_quantity, now)
    _finalize(trade, CLOSE_STATUS[exit_type], price, now, maker_exit)


def _update_trailing(trade, price, cfg):
    """Ratchet the runner's trailing stop in the trade's favour."""
    distance = trade.atr_at_entry * Decimal(str(cfg.trail_atr_mult))
    if _is_long(trade):
        candidate = price - distance
        if trade.trailing_stop is None or candidate > trade.trailing_stop:
            trade.trailing_stop = candidate
    else:
        candidate = price + distance
        if trade.trailing_stop is None or candidate < trade.trailing_stop:
            trade.trailing_stop = candidate


def apply_price(trade, price, cfg, now) -> bool:
    """Close the trade in one exit when price hits the stop or take-profit.

    v1-style: a single fixed-percentage SL and TP, no scale-out or trailing.
    Returns True if the trade closed (and was saved).
    """
    if _stop_hit(trade, price, trade.stop_loss):
        _close_remaining(trade, 'SL', trade.stop_loss, now)
        trade.save()
        return True
    if _target_hit(trade, price, trade.tp1_price):
        _close_remaining(trade, 'TP', trade.tp1_price, now, bool(getattr(cfg, 'tp_maker_fee', False)))
        trade.save()
        return True
    return False


async def _fetch_prices(client, symbols):
    """Fetch the latest price for each symbol; missing prices are skipped."""
    prices = {}
    for symbol in symbols:
        try:
            data = await client.get_price(symbol)
            prices[symbol] = Decimal(str(data['price']))
        except Exception as exc:
            logger.error("DayTrade price fetch failed for %s: %s", symbol, exc)
    return prices


async def _monitor_async():
    """Fetch prices for open trades and advance each trade's state machine."""
    from signals.models.daytrade import DayTradePaperTrade

    cfg, _db = await sync_to_async(_active_config)()
    open_trades = await sync_to_async(list)(
        DayTradePaperTrade.objects.filter(status__in=OPEN_STATUSES)
    )
    if not open_trades:
        return {'monitored': 0, 'closed': 0}

    symbols = sorted({t.symbol for t in open_trades})
    async with BinanceFuturesClient() as client:
        prices = await _fetch_prices(client, symbols)

    closed = 0
    now = timezone.now()
    for trade in open_trades:
        price = prices.get(trade.symbol)
        if price is None:
            continue
        changed = await sync_to_async(apply_price)(trade, price, cfg, now)
        if changed and trade.status in CLOSE_STATUS.values():
            closed += 1

    account = await sync_to_async(_get_or_create_account)()
    await sync_to_async(account.update_metrics)()
    return {'monitored': len(open_trades), 'closed': closed}


@shared_task(name='scanner.tasks.daytrade_executor.monitor_daytrade_positions', bind=True, max_retries=0)
def monitor_daytrade_positions(self):
    """Monitor open day-trades against live prices and manage exits."""
    result = asyncio.run(_monitor_async())
    logger.info("DayTrade monitor: %s", result)
    return result
