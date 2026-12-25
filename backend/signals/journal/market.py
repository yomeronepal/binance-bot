"""Candles, live prices and chart-series helpers for the journal."""
from datetime import datetime, timezone as dt_timezone

import numpy as np
import pandas as pd
import requests
from django.core.cache import cache

FAPI = 'https://fapi.binance.com/fapi/v1'
INTERVAL = {'5m': pd.Timedelta(minutes=5), '15m': pd.Timedelta(minutes=15), '1h': pd.Timedelta(hours=1),
            '4h': pd.Timedelta(hours=4), '1d': pd.Timedelta(days=1)}
CRYPTO_TIMEFRAMES = ('5m', '15m', '1h', '4h', '1d')
PAGE = 1500
CANDLE_TTL = 60
PRICE_TTL = 5


def utc(value):
    """Tz-aware UTC timestamp.

    Args:
        value: Datetime, string or pandas timestamp.

    Returns:
        ``pd.Timestamp`` in UTC.
    """
    ts = pd.Timestamp(value)
    return ts.tz_localize('UTC') if ts.tz is None else ts.tz_convert('UTC')


def pick_timeframe(tf, default):
    """Chart timeframe to use, falling back to the bot's own.

    Args:
        tf: Requested timeframe or None.
        default: The bot's native timeframe.

    Returns:
        A key of ``INTERVAL``.
    """
    return tf if tf in CRYPTO_TIMEFRAMES else default


def floor_to(ts, interval):
    """Start of the bar that contains ``ts``.

    Args:
        ts: UTC timestamp.
        interval: Key of ``INTERVAL``.

    Returns:
        Bar open time.
    """
    return utc(ts).floor(INTERVAL[interval])


def _klines_page(symbol, interval, start_ms, end_ms):
    """One page of Binance futures klines.

    Args:
        symbol: Futures symbol.
        interval: Kline interval.
        start_ms: First open time (ms).
        end_ms: Last open time (ms).

    Returns:
        List of raw kline rows.

    Raises:
        requests.HTTPError: On a failed request.
    """
    params = {'symbol': symbol, 'interval': interval, 'startTime': start_ms,
              'endTime': end_ms, 'limit': PAGE}
    resp = requests.get(f'{FAPI}/klines', params=params, timeout=10)
    resp.raise_for_status()
    return resp.json()


def _frame(rows):
    """OHLCV frame indexed by UTC open time.

    Args:
        rows: Raw kline rows.

    Returns:
        DataFrame with open, high, low, close and volume.
    """
    cols = ['open', 'high', 'low', 'close', 'volume']
    if not rows:
        return pd.DataFrame(columns=cols, dtype=float)
    df = pd.DataFrame([r[:6] for r in rows], columns=['t'] + cols)
    df.index = pd.to_datetime(df.pop('t').astype('int64'), unit='ms', utc=True)
    df = df.astype(float)
    return df[~df.index.duplicated()].sort_index()


def _fetch_klines(symbol, interval, start, end):
    """Every kline between two open times, paging as needed.

    Args:
        symbol: Futures symbol.
        interval: Kline interval.
        start: First open time.
        end: Last open time.

    Returns:
        Raw kline rows.
    """
    step = int(INTERVAL[interval].total_seconds() * 1000)
    cursor, stop, rows = int(start.timestamp() * 1000), int(end.timestamp() * 1000), []
    while cursor <= stop:
        page = _klines_page(symbol, interval, cursor, stop)
        rows.extend(page)
        if len(page) < PAGE:
            break
        cursor = page[-1][0] + step
    return rows


def crypto_bars(symbol, interval, start, end):
    """Futures bars whose open time lies in [start, end], cached briefly.

    Args:
        symbol: Futures symbol.
        interval: A key of ``INTERVAL``.
        start: First open time (any tz-aware time).
        end: Last open time.

    Returns:
        OHLCV DataFrame indexed by UTC open time.
    """
    start, end = floor_to(start, interval), floor_to(end, interval)
    key = f'journal:k:{symbol}:{interval}:{int(start.timestamp())}:{int(end.timestamp())}'
    frame = cache.get(key)
    if frame is None:
        frame = _frame(_fetch_klines(symbol, interval, start, end))
        cache.set(key, frame, CANDLE_TTL)
    return frame


def closed_until(frame, interval, close_time):
    """Bars that had closed by ``close_time``.

    Args:
        frame: OHLCV frame indexed by open time.
        interval: Bar interval key.
        close_time: Cut-off time.

    Returns:
        Filtered frame.
    """
    return frame[frame.index + INTERVAL[interval] <= utc(close_time)]


def live_price(symbol):
    """Latest futures price, or None when unavailable.

    Args:
        symbol: Futures symbol.

    Returns:
        Float price or None.
    """
    key = f'journal:p:{symbol}'
    price = cache.get(key)
    if price is not None:
        return price
    try:
        resp = requests.get(f'{FAPI}/ticker/price', params={'symbol': symbol}, timeout=5)
        resp.raise_for_status()
        price = float(resp.json()['price'])
    except (requests.RequestException, KeyError, ValueError):
        return None
    cache.set(key, price, PRICE_TTL)
    return price


def epoch(ts):
    """Chart time (UNIX seconds) of a timestamp.

    Args:
        ts: Timestamp.

    Returns:
        Integer seconds.
    """
    return int(utc(ts).timestamp())


def candles(frame):
    """Candlestick points for the chart.

    Args:
        frame: OHLCV frame.

    Returns:
        List of dicts with time/open/high/low/close.
    """
    return [{'time': epoch(r.Index), 'open': float(r.open), 'high': float(r.high), 'low': float(r.low), 'close': float(r.close)}
            for r in frame[['open', 'high', 'low', 'close']].itertuples()]


def volume(frame):
    """Volume histogram points coloured by candle direction.

    Args:
        frame: OHLCV frame.

    Returns:
        List of histogram points.
    """
    up, down = 'rgba(34,197,94,0.45)', 'rgba(239,68,68,0.45)'
    return [{'time': epoch(r.Index), 'value': float(r.volume), 'color': up if r.close >= r.open else down}
            for r in frame[['open', 'close', 'volume']].itertuples()]


def points(series):
    """Line points of a series, NaNs dropped.

    Args:
        series: pandas Series indexed by time.

    Returns:
        List of time/value dicts.
    """
    clean = series.replace([np.inf, -np.inf], np.nan).dropna()
    return [{'time': epoch(t), 'value': float(v)} for t, v in clean.items()]


def line(series_id, label, color, series, **style):
    """Named line series for the chart.

    Args:
        series_id: Stable id.
        label: Legend text.
        color: CSS colour.
        series: pandas Series.
        **style: Extra options (``dashed``, ``type``, ``width``).

    Returns:
        Series dict.
    """
    return dict({'id': series_id, 'label': label, 'color': color, 'data': points(series)}, **style)


def window(frame, start, end):
    """Rows of a frame between two times (inclusive).

    Args:
        frame: Frame indexed by time.
        start: First time.
        end: Last time.

    Returns:
        Filtered frame.
    """
    return frame[(frame.index >= utc(start)) & (frame.index <= utc(end))]


def now_utc():
    """Current UTC time.

    Returns:
        ``pd.Timestamp``.
    """
    return pd.Timestamp(datetime.now(dt_timezone.utc))
