"""Rules of the daily stock mean-reversion engine.

Pure functions on a stock's completed daily bars (a pandas DataFrame
with ``close``, ``high`` and ``low`` indexed by session date), so the
scanner and tests share one source.

Entry: close above its ``trend_sma_days`` average, the
``rsi_period`` RSI below ``rsi_entry`` and, when ``max_ibs`` is set,
the close in the bottom ``max_ibs`` of the day's range (internal bar
strength). Exit: close above its ``exit_sma_days`` average, or
``max_hold_days`` sessions after entry.
"""
from typing import Optional

import pandas as pd


def wilder_rsi(closes, period):
    """Wilder RSI of a close series.

    Args:
        closes: Daily closes, oldest first.
        period: RSI length in sessions.

    Returns:
        RSI series aligned with ``closes`` (0-100).
    """
    delta = closes.diff()
    alpha = 1.0 / period
    gain = delta.clip(lower=0).ewm(alpha=alpha, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=alpha, adjust=False).mean()
    rsi = 100 - 100 / (1 + gain / loss)
    return rsi.where(loss > 0, 100.0)


def internal_bar_strength(bar):
    """Where the close sits in the day's range (0 = low, 1 = high).

    Args:
        bar: Row with ``close``, ``high`` and ``low``.

    Returns:
        Float in [0, 1]; 0.5 when the range is zero or missing.
    """
    span = float(bar['high']) - float(bar['low'])
    if not span > 0:
        return 0.5
    return (float(bar['close']) - float(bar['low'])) / span


def ibs_ok(ibs, config):
    """True when the close is low enough in the day's range.

    Args:
        ibs: Internal bar strength of the signal session.
        config: Object with ``max_ibs`` (0 disables the filter).

    Returns:
        Whether the filter passes.
    """
    limit = getattr(config, 'max_ibs', 0) or 0
    return not limit or ibs < limit


def entry_signal(bars, config) -> Optional[dict]:
    """Entry check on the last completed session.

    Args:
        bars: Daily bars (``close``, ``high``, ``low``), oldest first.
        config: Object with ``trend_sma_days``, ``rsi_period``,
            ``rsi_entry`` and optionally ``max_ibs``.

    Returns:
        Dict with ``close``, ``rsi``, ``ibs``, ``trend_sma`` and
        ``date`` when the rule fires, else None.
    """
    closes = bars['close']
    if len(closes) < config.trend_sma_days + 1:
        return None
    close = float(closes.iloc[-1])
    trend = float(closes.iloc[-config.trend_sma_days:].mean())
    rsi = float(wilder_rsi(closes, config.rsi_period).iloc[-1])
    ibs = internal_bar_strength(bars.iloc[-1])
    if close <= trend or rsi >= config.rsi_entry or not ibs_ok(ibs, config):
        return None
    return {'close': close, 'rsi': rsi, 'ibs': ibs, 'trend_sma': trend,
            'date': closes.index[-1].date()}


def sessions_since(closes, signal_date):
    """Completed sessions after the signal session.

    Args:
        closes: Daily closes indexed by session date.
        signal_date: Date of the session that fired the entry.

    Returns:
        Number of sessions in ``closes`` dated after ``signal_date``.
    """
    return int((closes.index.date > signal_date).sum())


def exit_reason(closes, sessions, config):
    """Exit check on the last completed session of an open trade.

    Args:
        closes: Daily closes, oldest first.
        sessions: Sessions completed since the signal session.
        config: Object with ``exit_sma_days`` and ``max_hold_days``.

    Returns:
        ``'CLOSED_EXIT'``, ``'CLOSED_TIME'`` or ``''`` to keep holding.
    """
    if sessions < 1:
        return ''
    exit_sma = float(closes.iloc[-config.exit_sma_days:].mean())
    if float(closes.iloc[-1]) > exit_sma:
        return 'CLOSED_EXIT'
    if sessions >= config.max_hold_days:
        return 'CLOSED_TIME'
    return ''


def rank_candidates(candidates):
    """Order entry candidates, deepest dip first.

    Args:
        candidates: List of (ticker, signal dict) pairs.

    Returns:
        The pairs sorted by ascending RSI.
    """
    return sorted(candidates, key=lambda item: item[1]['rsi'])


def bars_frame(timestamps, quote, tz):
    """Build session-dated daily bars from raw chart arrays.

    Args:
        timestamps: Unix seconds of each session.
        quote: Dict with ``close``, ``high`` and ``low`` lists
            (None for gaps).
        tz: Exchange time zone name.

    Returns:
        Float DataFrame indexed by naive session date, gaps dropped.
    """
    index = pd.to_datetime(timestamps, unit='s', utc=True).tz_convert(tz)
    frame = pd.DataFrame(
        {col: quote[col] for col in ('close', 'high', 'low')},
        index=index.tz_localize(None).normalize(),
        dtype=float,
    ).dropna()
    return frame[~frame.index.duplicated(keep='last')]
