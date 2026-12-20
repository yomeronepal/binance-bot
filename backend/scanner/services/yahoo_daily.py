"""Daily stock bars from Yahoo Finance's public chart endpoint.

Used by the stock mean-reversion engine, whose rules need years of the
real stock's sessions (Binance's stock perpetuals only exist since
2026). Only completed sessions are returned.
"""
import logging
from datetime import time

import pandas as pd
import requests

from scanner.strategies.stock_meanrev_engine import bars_frame

logger = logging.getLogger(__name__)

CHART_URL = 'https://query1.finance.yahoo.com/v8/finance/chart/{ticker}'
HEADERS = {'User-Agent': 'Mozilla/5.0'}
SESSION_CLOSE = time(16, 5)
DEFAULT_TZ = 'America/New_York'


def _chart(ticker):
    """Raw chart result for two years of daily bars.

    Args:
        ticker: Stock ticker, e.g. ``NVDA``.

    Returns:
        The ``chart.result[0]`` dict from Yahoo.

    Raises:
        requests.RequestException: On network or HTTP errors.
        KeyError, IndexError, TypeError: On an unexpected payload.
    """
    response = requests.get(
        CHART_URL.format(ticker=ticker),
        params={'range': '2y', 'interval': '1d'},
        headers=HEADERS,
        timeout=20,
    )
    response.raise_for_status()
    return response.json()['chart']['result'][0]


def completed_sessions(bars, now):
    """Drop today's session if the market has not closed yet.

    Args:
        bars: Session-dated bars in exchange-local dates.
        now: Current time as a tz-aware timestamp in exchange time.

    Returns:
        Bars of completed sessions only.
    """
    if bars.empty:
        return bars
    today = now.normalize().tz_localize(None)
    if bars.index[-1] >= today and now.time() < SESSION_CLOSE:
        return bars[bars.index < today]
    return bars


def fetch_bars(ticker, now=None):
    """Completed daily bars of a stock, or None on failure.

    Args:
        ticker: Stock ticker.
        now: Optional tz-aware current time (defaults to now).

    Returns:
        DataFrame (``close``, ``high``, ``low``) indexed by session
        date, or None.
    """
    try:
        result = _chart(ticker)
        tz = result['meta'].get('exchangeTimezoneName') or DEFAULT_TZ
        bars = bars_frame(
            result['timestamp'],
            result['indicators']['quote'][0],
            tz,
        )
    except (requests.RequestException, KeyError, IndexError, TypeError, ValueError) as exc:
        logger.warning("Stock MR: Yahoo fetch failed for %s: %s", ticker, exc)
        return None
    current = (now or pd.Timestamp.now(tz='UTC')).tz_convert(tz)
    return completed_sessions(bars, current)
