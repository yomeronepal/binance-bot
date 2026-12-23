"""Monthly backtest report of each live bot, served from saved JSON.

The JSON files in ``signals/backtest_reports`` are produced offline by
``backtest_data/scripts/bot_reports.py`` from the backtest trade lists
that match each bot's live settings.
"""
import json
from pathlib import Path

from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from signals.backtest_compare import compare

REPORT_DIR = Path(__file__).resolve().parent.parent / 'backtest_reports'
REPORTS = ('daytrade', 'breakout', 'stock-meanrev', 'stock-fvg-A', 'stock-fvg-B')


def load_report(bot):
    """Saved backtest report of one bot.

    Args:
        bot: Report slug, one of ``REPORTS``.

    Returns:
        Report dict, or None when the bot has no report.
    """
    if bot not in REPORTS:
        return None
    path = REPORT_DIR / f'{bot}.json'
    return json.loads(path.read_text()) if path.exists() else None


@api_view(['GET'])
@permission_classes([AllowAny])
def backtest_report(request, bot):
    """Monthly backtest report. GET /api/backtest-report/<bot>/

    Args:
        request: DRF request.
        bot: Report slug.

    Returns:
        Report JSON with a ``live`` comparison block, or 404 when
        there is none.
    """
    report = load_report(bot)
    if report is None:
        return Response({'detail': 'No backtest report'}, status=status.HTTP_404_NOT_FOUND)
    report['live'] = compare(bot, report['summary'])
    return Response(report)
