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
