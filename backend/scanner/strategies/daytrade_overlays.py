"""Research overlays recorded on every day-trade signal.

Two backtest-supported overlays (Dec 2026 research, 30 coins, Apr 2024 to
Nov 2026) are computed at scan time and saved in the signal's meta:

- Funding crowding rule: skip shorts while the 3-day average funding is
  negative (shorts already crowded) and longs while it is above 0.01% per
  8h (longs crowded). Backtest: +14% P/L, -24% max drawdown. Recorded as a
  tag; enforced only when the config switch is on.
- Volatility size: BTC daily EWMA volatility forecast against its trailing
  one-year median; size = median / forecast clipped to 0.5..1.5. Recorded
  only, real sizing is unchanged.
"""
import math
from datetime import timedelta

FUNDING_WINDOW = timedelta(days=3)
FUNDING_SHORT_MIN_PCT = 0.0
FUNDING_LONG_MAX_PCT = 0.01
EWMA_LAMBDA = 0.94
VOL_SEED_DAYS = 30
VOL_MEDIAN_DAYS = 365
VOL_MIN_HISTORY = 120
SIZE_MIN, SIZE_MAX = 0.5, 1.5
RULE_SKIP, RULE_PASS, RULE_UNKNOWN = 'skip', 'pass', 'unknown'


def funding_3d_pct(events, now):
    """Average settled funding over the last three days, in % per 8h.

    Args:
        events: Binance fundingRate rows with fundingTime (ms) and
            fundingRate (string or float).
        now: Timezone-aware datetime of the scan.

    Returns:
        The mean rate times 100, or None when no event is in the window.
    """
    start_ms = (now - FUNDING_WINDOW).timestamp() * 1000
    end_ms = now.timestamp() * 1000
    rates = [float(e['fundingRate']) for e in events or []
             if start_ms <= float(e['fundingTime']) <= end_ms]
    if not rates:
        return None
    return sum(rates) / len(rates) * 100


def funding_rule(direction, funding_pct):
    """Whether the funding crowding rule would skip a signal.

    Args:
        direction: 'LONG' or 'SHORT'.
        funding_pct: 3-day average funding in % per 8h, or None.

    Returns:
        'skip', 'pass' or 'unknown' when funding is missing.
    """
    if funding_pct is None:
        return RULE_UNKNOWN
    if direction == 'SHORT' and funding_pct < FUNDING_SHORT_MIN_PCT:
        return RULE_SKIP
    if direction == 'LONG' and funding_pct > FUNDING_LONG_MAX_PCT:
        return RULE_SKIP
    return RULE_PASS


def _log_returns(closes):
    """Daily log returns of a close series."""
    return [math.log(b / a) for a, b in zip(closes, closes[1:]) if a > 0 and b > 0]


def ewma_vol_forecasts(closes, lam=EWMA_LAMBDA):
    """Next-day volatility forecasts after each daily close.

    Args:
        closes: Closed daily closes, oldest first.
        lam: EWMA decay.

    Returns:
        List of forecasts; the last one is the forecast for today.
    """
    returns = _log_returns(closes)
    if len(returns) <= VOL_SEED_DAYS:
        return []
    seed = returns[:VOL_SEED_DAYS]
    mean = sum(seed) / len(seed)
    variance = sum((r - mean) ** 2 for r in seed) / (len(seed) - 1)
    forecasts = []
    for r in returns:
        variance = lam * variance + (1 - lam) * r * r
        forecasts.append(math.sqrt(variance))
    return forecasts


def _median(values):
    """Median of a non-empty list."""
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[mid]
    return (ordered[mid - 1] + ordered[mid]) / 2


def vol_size_multiplier(closes):
    """Size multiplier from BTC's volatility forecast.

    Args:
        closes: Closed BTC daily closes, oldest first.

    Returns:
        Dict with forecast, median and multiplier, or None when there is
        not enough history.
    """
    forecasts = ewma_vol_forecasts(closes)
    if len(forecasts) < VOL_MIN_HISTORY:
        return None
    current = forecasts[-1]
    median = _median(forecasts[-VOL_MEDIAN_DAYS:])
    if current <= 0:
        return None
    multiplier = min(SIZE_MAX, max(SIZE_MIN, median / current))
    return {
        'btc_vol_pct': round(current * 100, 3),
        'btc_vol_median_pct': round(median * 100, 3),
        'vol_size_mult': round(multiplier, 3),
    }


def overlay_meta(direction, funding_events, btc_closes, now, enforce_funding=False):
    """Meta fields for a new signal, plus a skip reason when enforced.

    Args:
        direction: 'LONG' or 'SHORT'.
        funding_events: The symbol's recent fundingRate rows.
        btc_closes: Closed BTC daily closes, oldest first.
        now: Scan time.
        enforce_funding: True when the funding filter switch is on.

    Returns:
        Dict for the signal's meta; contains skip_reason
        'funding_filter' when the enforced rule skips the signal.
    """
    funding_pct = funding_3d_pct(funding_events, now)
    rule = funding_rule(direction, funding_pct)
    meta = {
        'funding_3d_pct': None if funding_pct is None else round(funding_pct, 5),
        'funding_rule': rule,
        'funding_enforced': bool(enforce_funding),
    }
    meta.update(vol_size_multiplier(btc_closes) or {'vol_size_mult': None})
    if enforce_funding and rule == RULE_SKIP:
        meta['skip_reason'] = 'funding_filter'
    return meta
