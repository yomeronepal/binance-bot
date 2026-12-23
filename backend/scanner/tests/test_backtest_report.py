"""Tests for the saved monthly backtest reports."""
import pytest
from rest_framework.test import APIClient

from signals.views.backtest_report import REPORTS, load_report


@pytest.mark.parametrize('bot', REPORTS)
def test_report_files_are_consistent(bot):
    """Month rows add up to the summary and run Oct 2023 to Nov 2026."""
    report = load_report(bot)
    months = report['months']
    assert months[0]['month'] == '2023-10' and months[-1]['month'] == '2026-11'
    assert len(months) == report['summary']['months'] == 38
    assert sum(m['trades'] for m in months) == report['summary']['trades']
    total = sum(m['pnl'] for m in months)
    assert abs(total - report['summary']['total_pnl']) < 1
    assert abs(months[-1]['cum_pnl'] - report['summary']['total_pnl']) < 1


@pytest.mark.django_db
def test_endpoint_serves_report_and_404():
    """Known bots return their report, others 404."""
    client = APIClient()
    res = client.get('/api/backtest-report/stock-fvg-B/')
    assert res.status_code == 200
    assert res.json()['title'] == 'Stock FVG Bot B'
    assert client.get('/api/backtest-report/../settings/').status_code == 404
    assert client.get('/api/backtest-report/nope/').status_code == 404


SUMMARY = {'trades_per_week': 10.0, 'win_rate': 50.0, 'avg_pnl': 5.0, 'pnl_sd': 50.0,
           'month_p10': -200.0, 'month_median': 100.0, 'month_p90': 400.0}


def test_verdict_and_metric_range():
    """A value outside two standard errors is flagged."""
    from signals.backtest_compare import metric, verdict
    assert verdict(5, 0, 10) == 'within'
    assert verdict(-1, 0, 10) == 'below'
    row = metric('x', 'X', 30, 10, 5, 'usd')
    assert (row['low'], row['high'], row['verdict']) == (0, 20, 'above')
    pct = metric('w', 'W', 0, 30, 40, 'pct')
    assert (pct['low'], pct['high']) == (0, 100)


def test_trade_metrics_expected_values():
    """Expected totals scale with the live trade count."""
    from signals.backtest_compare import trade_metrics
    rows = {r['key']: r for r in trade_metrics([10.0, -5.0, 20.0, -5.0], SUMMARY)}
    assert rows['win_rate']['live'] == 50.0 and rows['win_rate']['verdict'] == 'within'
    assert rows['total_pnl']['expected'] == 20.0
    assert rows['total_pnl']['high'] == 220.0
    assert rows['avg_pnl']['live'] == 5.0
    assert trade_metrics([], SUMMARY) == []


@pytest.mark.django_db
def test_compare_uses_closed_live_trades():
    """Closed breakout trades after the live start are compared."""
    from datetime import datetime, timedelta, timezone as tz
    from decimal import Decimal
    from signals.backtest_compare import compare
    from signals.models.breakout_retest import BreakoutRetestPaperTrade
    start = datetime(2026, 12, 21, tzinfo=tz.utc)
    base = dict(symbol='BTCUSDT', direction='SHORT', entry_price=Decimal('100'), stop_loss=Decimal('103'),
                take_profit=Decimal('94'), stop_pct=Decimal('3'), quantity=Decimal('1'), notional=Decimal('100'),
                position_size=Decimal('10'), risk_amount=Decimal('50'), leverage=10, entry_time=start,
                checked_until=start)
    BreakoutRetestPaperTrade.objects.create(**base, status='CLOSED_SL', profit_loss=Decimal('-51'),
                                            exit_time=start + timedelta(hours=5))
    BreakoutRetestPaperTrade.objects.create(**base, status='CLOSED_TP', profit_loss=Decimal('98'),
                                            exit_time=start + timedelta(hours=9))
    BreakoutRetestPaperTrade.objects.create(**base, status='OPEN')
    out = compare('breakout', SUMMARY, now=datetime(2026, 12, 27, tzinfo=tz.utc))
    assert out['trades'] == 2 and out['weeks'] == 1.0
    rows = {r['key']: r for r in out['metrics']}
    assert rows['trades']['expected'] == 10.0
    assert rows['total_pnl']['live'] == 47.0
    assert out['months'] == [{'month': '2026-12', 'trades': 2, 'win_rate': 50.0, 'pnl': 47.0, 'verdict': 'within'}]
    assert out['small_sample'] is True
