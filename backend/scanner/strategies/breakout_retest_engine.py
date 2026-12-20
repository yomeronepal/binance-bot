"""Breakout-retest engine: 15m entries in the direction of the 1h trend.

Rules (the backtested "fixed" version, backtest_data/scripts/bt2.py):

* Trend: on closed 1h bars, +1 when close > EMA200 and EMA50 > EMA200,
  -1 when close < EMA200 and EMA50 < EMA200, else 0.
* Breakout: a closed 15m bar with volume above its 20-bar average closes
  beyond the prior 20-bar high (trend +1) or low (trend -1). Longs also
  need BTC's last daily close above its 50-day SMA.
* Retest: within 12 bars price comes back to within 0.1 ATR of the
  broken level; the setup fails if a bar closes 0.5 ATR back through it.
* Confirmation: a candle in the trade direction closes beyond the level
  while the trend still agrees. A stop order goes just past that candle
  (high for longs), valid for 4 bars, unless it sits over 1 ATR from
  the level.
* Stop: past the retest swing by 0.2 ATR, widened to at least 3% from
  the fill. Target: 2R as a resting limit. Time exit after 5 days.

Every function here is pure, so the scanner and tests share the rules.
"""
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

BAR_15M = pd.Timedelta(minutes=15)
BAR_1H = pd.Timedelta(hours=1)


@dataclass(frozen=True)
class BreakoutParams:
    """Tunable rule parameters (defaults are the backtested ones)."""

    lookback: int = 20
    retest_bars: int = 12
    entry_bars: int = 4
    touch_atr: float = 0.1
    fail_atr: float = 0.5
    buffer_atr: float = 0.2
    max_extension_atr: float = 1.0
    min_stop_pct: float = 3.0
    rr: float = 2.0
    btc_gate_longs: bool = True


def trend_frame(h1: pd.DataFrame) -> pd.DataFrame:
    """1h trend state keyed by bar close time.

    Args:
        h1: Closed 1h bars indexed by open time.

    Returns:
        DataFrame with columns ``ct`` and ``trend`` (+1, -1 or 0).
    """
    close = h1['close']
    e50 = close.ewm(span=50, adjust=False).mean()
    e200 = close.ewm(span=200, adjust=False).mean()
    up = (close > e200) & (e50 > e200)
    down = (close < e200) & (e50 < e200)
    trend = np.where(up, 1, np.where(down, -1, 0))
    return pd.DataFrame({'ct': h1.index + BAR_1H, 'trend': trend})


def btc_frame(daily: pd.DataFrame, sma_days: int = 50) -> pd.DataFrame:
    """BTC regime by day: sign of the previous daily close vs its SMA.

    Args:
        daily: Closed BTC daily bars indexed by open time.
        sma_days: SMA length.

    Returns:
        DataFrame with columns ``ct`` (day start) and ``btc``.
    """
    close = daily['close']
    regime = np.sign(close - close.rolling(sma_days).mean()).shift(1)
    frame = pd.DataFrame({'ct': daily.index, 'btc': regime.values})
    return frame.dropna()


def prepare(m15: pd.DataFrame, h1: pd.DataFrame, daily: pd.DataFrame,
            params: BreakoutParams) -> pd.DataFrame:
    """Join 15m bars with trend, BTC regime and indicators.

    Args:
        m15: Closed 15m bars indexed by open time.
        h1: Closed 1h bars indexed by open time.
        daily: Closed BTC daily bars indexed by open time.
        params: Rule parameters.

    Returns:
        DataFrame of 15m rows ready for ``find_setups``.
    """
    m = m15[['open', 'high', 'low', 'close', 'volume']].copy()
    m['ct'] = m.index + BAR_15M
    m = m.reset_index(drop=True).sort_values('ct')
    m = pd.merge_asof(m, trend_frame(h1).sort_values('ct'), on='ct')
    m = pd.merge_asof(m, btc_frame(daily).sort_values('ct'), on='ct')
    return add_indicators(m, params)


def add_indicators(m: pd.DataFrame, params: BreakoutParams) -> pd.DataFrame:
    """Add ATR(14), 20-bar volume average and prior range to bars.

    Args:
        m: Bars with open/high/low/close/volume.
        params: Rule parameters.

    Returns:
        Bars with ``atr``, ``vavg``, ``hh`` and ``ll``, warm-up dropped.
    """
    prev = m['close'].shift()
    tr = pd.concat([m['high'] - m['low'], (m['high'] - prev).abs(),
                    (m['low'] - prev).abs()], axis=1).max(axis=1)
    m['atr'] = tr.ewm(alpha=1 / 14, adjust=False).mean()
    m['vavg'] = m['volume'].rolling(20).mean().shift()
    m['hh'] = m['high'].rolling(params.lookback).max().shift()
    m['ll'] = m['low'].rolling(params.lookback).min().shift()
    if 'btc' not in m:
        m['btc'] = np.nan
    return m.dropna(subset=['atr', 'vavg', 'hh', 'trend']).reset_index(drop=True)


def side_allowed(side: int, btc: float, params: BreakoutParams) -> bool:
    """BTC gate: longs only while the BTC regime is up.

    Args:
        side: +1 long or -1 short.
        btc: BTC regime (+1, -1, or NaN when unknown).
        params: Rule parameters.

    Returns:
        True when the side may trade.
    """
    if side < 0 or not params.btc_gate_longs or np.isnan(btc):
        return True
    return btc > 0


def breakout_side(row: Dict, params: BreakoutParams) -> int:
    """Direction of a trend-aligned volume breakout on one bar.

    Args:
        row: Prepared bar.
        params: Rule parameters.

    Returns:
        +1, -1, or 0 when there is no tradable breakout.
    """
    if row['volume'] <= row['vavg']:
        return 0
    side = 0
    if row['trend'] > 0 and row['close'] > row['hh']:
        side = 1
    elif row['trend'] < 0 and row['close'] < row['ll']:
        side = -1
    return side if side and side_allowed(side, row['btc'], params) else 0


def _touched(row: Dict, side: int, level: float, params: BreakoutParams) -> bool:
    """True when the bar comes back to the broken level.

    Args:
        row: Bar.
        side: Trade direction.
        level: Broken level.
        params: Rule parameters.

    Returns:
        Whether the level was retested.
    """
    reach = params.touch_atr * row['atr']
    if side > 0:
        return row['low'] <= level + reach
    return row['high'] >= level - reach


def _confirms(row: Dict, side: int, level: float) -> bool:
    """True for a candle in the trade direction closing beyond the level.

    Args:
        row: Bar.
        side: Trade direction.
        level: Broken level.

    Returns:
        Whether the bar confirms the retest.
    """
    with_trade = row['close'] > row['open'] if side > 0 else row['close'] < row['open']
    return with_trade and side * (row['close'] - level) > 0 and row['trend'] == side


def _order(row: Dict, side: int, level: float, swing: float,
           params: BreakoutParams) -> Optional[Dict]:
    """Stop order from a confirmation bar, or None if too extended.

    Args:
        row: Confirmation bar.
        side: Trade direction.
        level: Broken level.
        swing: Retest extreme so far.
        params: Rule parameters.

    Returns:
        Order dict or None.
    """
    trigger = row['high'] if side > 0 else row['low']
    if abs(trigger - level) > params.max_extension_atr * row['atr']:
        return None
    return {'side': side, 'start': row['ct'], 'trigger': trigger,
            'stop': swing - side * params.buffer_atr * row['atr'],
            'atr': row['atr']}


def retest(rows: List[Dict], i: int, side: int, level: float,
           params: BreakoutParams) -> Tuple[Optional[Dict], int]:
    """Walk bars after a breakout to a confirmation, failure or timeout.

    Args:
        rows: Prepared bars as dicts.
        i: Breakout bar position.
        side: Trade direction.
        level: Broken level.
        params: Rule parameters.

    Returns:
        (order or None, last bar position examined).
    """
    touched, swing = False, np.inf if side > 0 else -np.inf
    last = min(i + 1 + params.retest_bars, len(rows))
    for j in range(i + 1, last):
        r = rows[j]
        swing = min(swing, r['low']) if side > 0 else max(swing, r['high'])
        if side * (r['close'] - level) < -params.fail_atr * r['atr']:
            return None, j
        touched = touched or _touched(r, side, level, params)
        if touched and _confirms(r, side, level):
            return _order(r, side, level, swing, params), j
    return None, min(i + params.retest_bars, len(rows) - 1)


def find_setups(m: pd.DataFrame, params: BreakoutParams) -> List[Dict]:
    """Every breakout-retest stop order in the prepared bars.

    Args:
        m: Output of ``prepare``.
        params: Rule parameters.

    Returns:
        Orders with ``breakout_time`` and ``level`` added.
    """
    rows = m.to_dict('records')
    out, i = [], 0
    while i < len(rows):
        side = breakout_side(rows[i], params)
        if not side:
            i += 1
            continue
        level = rows[i]['hh'] if side > 0 else rows[i]['ll']
        order, j = retest(rows, i, side, level, params)
        if order:
            out.append(dict(order, breakout_time=rows[i]['ct'], level=level))
        i = j + 1
    return out


def latest_setups(m: pd.DataFrame, params: BreakoutParams) -> List[Dict]:
    """Orders confirmed on the most recent closed bar.

    Args:
        m: Output of ``prepare``.
        params: Rule parameters.

    Returns:
        Orders whose confirmation bar is the last row.
    """
    if m.empty:
        return []
    last = m['ct'].iloc[-1]
    return [s for s in find_setups(m, params) if s['start'] == last]


def stop_fill_price(side: int, trigger: float, bar: Dict) -> Optional[float]:
    """Fill price of a resting stop order on one 1m bar.

    Args:
        side: Trade direction.
        trigger: Stop-order price.
        bar: 1m bar with open/high/low.

    Returns:
        Fill price before slippage, or None if not triggered.
    """
    if side > 0 and bar['high'] >= trigger:
        return max(bar['open'], trigger)
    if side < 0 and bar['low'] <= trigger:
        return min(bar['open'], trigger)
    return None


def widen_stop(side: int, entry: float, stop: float, min_stop_pct: float) -> float:
    """Push the stop out to at least ``min_stop_pct`` from entry.

    Args:
        side: Trade direction.
        entry: Fill price.
        stop: Structure stop.
        min_stop_pct: Minimum stop distance in percent.

    Returns:
        The wider of the two stops.
    """
    floor = entry * (1 - side * min_stop_pct / 100)
    return min(stop, floor) if side > 0 else max(stop, floor)


def exit_on_bar(side: int, stop: float, target: float, bar: Dict,
                allow_target: bool) -> Optional[Tuple[float, str]]:
    """Stop or target hit on one 1m bar; the stop wins a tie.

    Args:
        side: Trade direction.
        stop: Stop price.
        target: Target price.
        bar: 1m bar with open/high/low.
        allow_target: False on the fill bar (target cannot fill there).

    Returns:
        (raw exit price, 'SL' or 'TP'), or None.
    """
    stop_hit = bar['low'] <= stop if side > 0 else bar['high'] >= stop
    if stop_hit:
        gapped = side * (bar['open'] - stop) < 0
        return (bar['open'] if gapped else stop), 'SL'
    if not allow_target:
        return None
    target_hit = bar['high'] >= target if side > 0 else bar['low'] <= target
    if target_hit:
        gapped = side * (bar['open'] - target) > 0
        return (bar['open'] if gapped else target), 'TP'
    return None
