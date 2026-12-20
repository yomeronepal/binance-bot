"""Rules of the daily stock fair-value-gap (FVG) long engine.

Pure functions on a stock's completed daily bars (a pandas DataFrame
with ``high``, ``low`` and ``close`` indexed by session date) and on
1m perpetual bars (dicts with ``t``, ``open``, ``high``, ``low``,
``close``), so the scanner, tests and backtest share one source.

Signal: on the last completed session the low is above the high two
sessions earlier (a bullish gap) by at least ``min_gap_atr`` x ATR,
the close is above its ``trend_sma_days`` average, and SPY closes
above its own average. A buy limit rests at the gap's bottom or
middle. Exits: stop (fixed % or ATR multiple), target at ``rr`` x
risk, stop moved to entry once price reaches ``breakeven_r`` x risk,
and a time exit after ``max_hold_days`` sessions.
"""
from typing import Optional

import pandas as pd

ATR_PERIOD = 14


def wilder_atr(bars, period=ATR_PERIOD):
    """Average true range with Wilder smoothing.

    Args:
        bars: Daily bars with ``high``, ``low`` and ``close``.
        period: ATR length in sessions.

    Returns:
        ATR series aligned with ``bars``.
    """
    prev = bars['close'].shift()
    true_range = pd.concat([
        bars['high'] - bars['low'],
        (bars['high'] - prev).abs(),
        (bars['low'] - prev).abs(),
    ], axis=1).max(axis=1)
    return true_range.ewm(alpha=1.0 / period, adjust=False).mean()


def above_trend(closes, days):
    """True when the last close is above its ``days`` average.

    Args:
        closes: Daily closes, oldest first.
        days: Average length; 0 disables the check.

    Returns:
        Whether the trend check passes.
    """
    if not days:
        return True
    if len(closes) < days:
        return False
    return float(closes.iloc[-1]) > float(closes.iloc[-days:].mean())


def limit_level(gap_low, gap_high, entry_level):
    """Buy limit price inside the gap.

    Args:
        gap_low: Top of the candle two sessions back.
        gap_high: Bottom of the last candle.
        entry_level: ``'BOTTOM'``, ``'MID'`` or ``'TOP'``.

    Returns:
        Limit price.
    """
    if entry_level == 'BOTTOM':
        return gap_low
    if entry_level == 'TOP':
        return gap_high
    return (gap_low + gap_high) / 2


def fvg_signal(bars, config) -> Optional[dict]:
    """Bullish FVG on the last completed session, or None.

    Args:
        bars: Daily bars (``high``, ``low``, ``close``), oldest first.
        config: Object with ``min_gap_atr``, ``trend_sma_days`` and
            ``entry_level``.

    Returns:
        Dict with ``date``, ``gap_low``, ``gap_high``, ``gap_atr``,
        ``atr``, ``limit`` and ``close`` when the rule fires.
    """
    if len(bars) < max(config.trend_sma_days, ATR_PERIOD) + 1:
        return None
    gap_low = float(bars['high'].iloc[-3])
    gap_high = float(bars['low'].iloc[-1])
    atr = float(wilder_atr(bars).iloc[-1])
    if atr <= 0 or gap_high <= gap_low:
        return None
    gap_atr = (gap_high - gap_low) / atr
    if gap_atr < config.min_gap_atr or not above_trend(bars['close'], config.trend_sma_days):
        return None
    return {
        'date': bars.index[-1].date(),
        'gap_low': gap_low,
        'gap_high': gap_high,
        'gap_atr': gap_atr,
        'atr': atr,
        'limit': limit_level(gap_low, gap_high, config.entry_level),
        'close': float(bars['close'].iloc[-1]),
    }


def stop_for(entry, atr, config):
    """Initial stop below the entry.

    Args:
        entry: Fill price.
        atr: Signal-session ATR.
        config: Object with ``stop_mode``, ``stop_pct`` and
            ``stop_atr``.

    Returns:
        Stop price.
    """
    if config.stop_mode == 'ATR':
        return entry - config.stop_atr * atr
    return entry * (1 - config.stop_pct / 100)


def target_for(entry, stop, rr):
    """Take-profit at ``rr`` times the risk above the entry.

    Args:
        entry: Fill price.
        stop: Initial stop.
        rr: Reward-to-risk multiple.

    Returns:
        Target price.
    """
    return entry + rr * (entry - stop)


def breakeven_due(entry, initial_stop, max_high, breakeven_r):
    """True once the high since entry reached ``breakeven_r`` x risk.

    Args:
        entry: Fill price.
        initial_stop: Stop at entry.
        max_high: Highest price traded since the fill.
        breakeven_r: Trigger in R multiples; 0 disables.

    Returns:
        Whether the stop should move to the entry.
    """
    if not breakeven_r or max_high is None:
        return False
    return max_high >= entry + breakeven_r * (entry - initial_stop)


def limit_fill_price(limit, bar):
    """Fill price of a resting buy limit on one 1m bar, or None.

    Args:
        limit: Limit price.
        bar: 1m bar dict.

    Returns:
        The open when it is already below the limit, the limit when
        the low reaches it, else None.
    """
    if bar['open'] <= limit:
        return bar['open']
    if bar['low'] <= limit:
        return limit
    return None


def exit_on_bar(stop, target, bar, allow_target=True):
    """Stop or target hit on one 1m bar; the stop wins a tie.

    Args:
        stop: Current stop price.
        target: Take-profit price.
        bar: 1m bar dict.
        allow_target: False on the fill minute (order unknown).

    Returns:
        (price, ``'SL'`` or ``'TP'``) or None.
    """
    if bar['open'] <= stop:
        return bar['open'], 'SL'
    if bar['low'] <= stop:
        return stop, 'SL'
    if not allow_target:
        return None
    if bar['open'] >= target:
        return bar['open'], 'TP'
    if bar['high'] >= target:
        return target, 'TP'
    return None


def sessions_after(dates, day):
    """Completed sessions dated after ``day``.

    Args:
        dates: Session dates (index of daily bars).
        day: Reference date.

    Returns:
        Number of sessions after ``day``.
    """
    return int((pd.Index(dates).date > day).sum())


def rank_signals(signals):
    """Order signals deepest gap first.

    Args:
        signals: List of (ticker, signal dict) pairs.

    Returns:
        The pairs sorted by descending gap size in ATR.
    """
    return sorted(signals, key=lambda item: -item[1]['gap_atr'])
