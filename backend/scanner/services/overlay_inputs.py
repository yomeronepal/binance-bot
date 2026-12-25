"""Cached market inputs for the funding and volatility overlays.

Shared by the day-trade and breakout-retest scanners so both read the
same BTC daily closes and funding history, fetched at most once per
cache period.
"""
import logging

from django.core.cache import cache

logger = logging.getLogger(__name__)

BTC_DAILY_LIMIT = 500
BTC_DAILY_TTL = 3600
FUNDING_LIMIT = 20
FUNDING_TTL = 900
BTC_CLOSES_KEY = 'daytrade_btc_daily_closes'
FUNDING_KEY = 'daytrade_funding_{}'


async def cached_fetch(key, ttl, fetch):
    """Return a cached value, or fetch and cache it.

    Args:
        key: Cache key.
        ttl: Seconds to keep a fetched value.
        fetch: Zero-argument coroutine function producing the value.

    Returns:
        The cached or fetched value, or None when the fetch fails.
    """
    value = cache.get(key)
    if value is not None:
        return value
    try:
        value = await fetch()
    except Exception as exc:
        logger.warning("Overlay fetch failed for %s: %s", key, exc)
        return None
    cache.set(key, value, timeout=ttl)
    return value


async def btc_daily_closes(client):
    """Closed BTC daily closes, oldest first.

    Args:
        client: Open BinanceFuturesClient.

    Returns:
        List of floats (empty when unavailable).
    """
    async def fetch():
        """Fetch daily klines and drop the forming candle."""
        klines = await client.get_klines('BTCUSDT', interval='1d', limit=BTC_DAILY_LIMIT)
        return [float(k[4]) for k in klines[:-1]]
    return await cached_fetch(BTC_CLOSES_KEY, BTC_DAILY_TTL, fetch) or []


async def funding_events(client, symbols):
    """Recent settled funding events per symbol.

    Args:
        client: Open BinanceFuturesClient.
        symbols: Futures symbols.

    Returns:
        Dict of symbol to a list of fundingRate rows.
    """
    out = {}
    for symbol in symbols:
        async def fetch(symbol=symbol):
            """Fetch one symbol's funding history."""
            return await client.get_funding_history(symbol, limit=FUNDING_LIMIT)
        out[symbol] = await cached_fetch(FUNDING_KEY.format(symbol), FUNDING_TTL, fetch) or []
    return out
