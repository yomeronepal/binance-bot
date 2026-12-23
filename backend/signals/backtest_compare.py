"""Compare a bot's live paper results with its backtest.

The backtest and live periods do not overlap, so live results are
checked against what the backtest expects for the same number of
trades and weeks: each figure gets the backtest's expected value and
an approximate 95% range (two standard errors).
"""
import math
from datetime import datetime, timezone as dt_timezone

from django.utils import timezone

LIVE_START = {
    'daytrade': datetime(2026, 12, 10, tzinfo=dt_timezone.utc),
    'breakout': datetime(2026, 12, 20, tzinfo=dt_timezone.utc),
    'stock-meanrev': datetime(2026, 12, 20, tzinfo=dt_timezone.utc),
    'stock-fvg-A': datetime(2026, 12, 20, tzinfo=dt_timezone.utc),
    'stock-fvg-B': datetime(2026, 12, 20, tzinfo=dt_timezone.utc),
}
MIN_SAMPLE = 30


def _daytrade():
    """System day-trade paper trades."""
    from signals.models.daytrade import DayTradePaperTrade
    return DayTradePaperTrade.objects.filter(user__isnull=True)


def _breakout():
    """Breakout-retest paper trades."""
    from signals.models.breakout_retest import BreakoutRetestPaperTrade
    return BreakoutRetestPaperTrade.objects.all()


def _stock_meanrev():
    """Stock RSI(2) paper trades."""
    from signals.models.stock_meanrev import StockMeanRevPaperTrade
    return StockMeanRevPaperTrade.objects.all()


def _stock_fvg(name):
    """Stock FVG paper trades of one variant.

    Args:
        name: Variant id, 'A' or 'B'.

    Returns:
        Queryset factory.
    """
    def trades():
        from signals.models.stock_fvg import StockFvgPaperTrade
        return StockFvgPaperTrade.objects.filter(config__name=name)
    return trades


LIVE_TRADES = {
    'daytrade': _daytrade,
    'breakout': _breakout,
    'stock-meanrev': _stock_meanrev,
    'stock-fvg-A': _stock_fvg('A'),
    'stock-fvg-B': _stock_fvg('B'),
}


def closed_trades(bot, since):
    """Closed live trades of a bot as (exit_time, pnl, status).

    Args:
        bot: Report slug.
        since: Live start datetime.

    Returns:
        List of tuples, oldest exit first.
    """
    qs = LIVE_TRADES[bot]().filter(status__startswith='CLOSED', exit_time__gte=since)
    return [(t.exit_time, float(t.profit_loss or 0), t.status) for t in qs.order_by('exit_time')]


def verdict(value, low, high):
    """Where a live value sits against the expected range.

    Args:
        value: Live value.
        low: Lower bound.
        high: Upper bound.

    Returns:
        'within', 'above' or 'below'.
    """
    if value < low:
        return 'below'
    if value > high:
        return 'above'
    return 'within'


def metric(key, label, live, expected, spread, unit):
    """One comparison row with a two-standard-error range.

    Args:
        key: Row id.
        label: Display label.
        live: Live value.
        expected: Backtest expected value.
        spread: One standard error.
        unit: 'usd', 'pct' or 'count'.

    Returns:
        Row dict.
    """
    low, high = expected - 2 * spread, expected + 2 * spread
    if unit in ('pct', 'count'):
        low = max(low, 0.0)
    if unit == 'pct':
        high = min(high, 100.0)
    return {'key': key, 'label': label, 'unit': unit, 'live': round(live, 2),
            'expected': round(expected, 2), 'low': round(low, 2), 'high': round(high, 2),
            'verdict': verdict(live, low, high)}


def trade_metrics(pnls, s):
    """Win rate, average and total P/L rows.

    Args:
        pnls: Live closed-trade P/L values.
        s: Backtest summary.

    Returns:
        List of row dicts (empty when there are no trades).
    """
    n = len(pnls)
    if not n:
        return []
    p = s['win_rate'] / 100
    wins = sum(1 for x in pnls if x > 0)
    sd = s['pnl_sd']
    return [
        metric('win_rate', 'Win rate', wins / n * 100, p * 100, math.sqrt(p * (1 - p) / n) * 100, 'pct'),
        metric('avg_pnl', 'Average P/L per trade', sum(pnls) / n, s['avg_pnl'], sd / math.sqrt(n), 'usd'),
        metric('total_pnl', 'Total P/L', sum(pnls), s['avg_pnl'] * n, sd * math.sqrt(n), 'usd'),
    ]


def month_rows(trades, s):
    """Live months with the backtest's typical month range.

    Args:
        trades: Output of ``closed_trades``.
        s: Backtest summary.

    Returns:
        List of month dicts, oldest first.
    """
    months = {}
    for exit_time, pnl, _status in trades:
        row = months.setdefault(exit_time.strftime('%Y-%m'), {'trades': 0, 'wins': 0, 'pnl': 0.0})
        row['trades'] += 1
        row['wins'] += pnl > 0
        row['pnl'] += pnl
    return [{'month': m, 'trades': r['trades'], 'win_rate': round(r['wins'] / r['trades'] * 100, 1),
             'pnl': round(r['pnl'], 2), 'verdict': verdict(r['pnl'], s['month_p10'], s['month_p90'])}
            for m, r in sorted(months.items())]


def compare(bot, summary, now=None):
    """Live versus backtest block for one bot.

    Args:
        bot: Report slug.
        summary: Backtest report summary.
        now: Current time (defaults to now).

    Returns:
        Comparison dict, or None for a bot without live trades.
    """
    if bot not in LIVE_TRADES:
        return None
    now = now or timezone.now()
    since = LIVE_START[bot]
    trades = closed_trades(bot, since)
    pnls = [pnl for _t, pnl, _s in trades]
    weeks = max((now - since).total_seconds() / 604800, 1 / 7)
    expected_n = summary['trades_per_week'] * weeks
    rows = [metric('trades', 'Closed trades', len(pnls), expected_n, math.sqrt(expected_n), 'count')]
    return {
        'since': since.date().isoformat(), 'weeks': round(weeks, 1), 'trades': len(pnls),
        'manual_closes': sum(1 for _t, _p, status in trades if status == 'CLOSED_MANUAL'),
        'small_sample': len(pnls) < MIN_SAMPLE, 'min_sample': MIN_SAMPLE,
        'metrics': rows + trade_metrics(pnls, summary),
        'typical_month': {'p10': summary['month_p10'], 'median': summary['month_median'], 'p90': summary['month_p90']},
        'months': month_rows(trades, summary),
    }
