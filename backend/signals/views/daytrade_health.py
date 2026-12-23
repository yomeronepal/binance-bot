"""Day-trade scan health and research-overlay tallies.

GET /api/daytrade/scan-health/ returns:
- scan: how many scheduled 15m scans ran in the last 24 hours.
- funding: closed system trades grouped by the funding rule tag.
- vol_size: closed P/L as traded and as the volatility size would have
  scaled it.
"""
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from scanner.tasks.daytrade_scan_health import scan_health

RULES = ('pass', 'skip', 'unknown')


def _closed_tagged_trades():
    """Closed system trades with their signal's overlay meta."""
    from signals.models.daytrade import DayTradePaperTrade
    rows = DayTradePaperTrade.objects.filter(
        user__isnull=True, status__startswith='CLOSED', signal__isnull=False,
    ).values_list('profit_loss', 'signal__meta')
    return [(float(pnl or 0), meta or {}) for pnl, meta in rows if 'funding_rule' in (meta or {})]


def funding_tally(trades):
    """Trades, wins and P/L per funding rule tag.

    Args:
        trades: List of (pnl, meta) pairs.

    Returns:
        Dict keyed by rule with trades, wins, win_rate and pnl.
    """
    out = {}
    for rule in RULES:
        pnls = [p for p, m in trades if m.get('funding_rule') == rule]
        wins = sum(1 for p in pnls if p > 0)
        out[rule] = {
            'trades': len(pnls),
            'wins': wins,
            'win_rate': round(wins / len(pnls) * 100, 1) if pnls else None,
            'pnl': round(sum(pnls), 2),
        }
    return out


def vol_tally(trades):
    """Actual P/L against P/L scaled by the recorded volatility size.

    Args:
        trades: List of (pnl, meta) pairs.

    Returns:
        Dict with trades, actual pnl and sized pnl (trades without a
        multiplier count at 1x).
    """
    sized = sum(p * (m.get('vol_size_mult') or 1.0) for p, m in trades)
    return {
        'trades': len(trades),
        'pnl': round(sum(p for p, _ in trades), 2),
        'sized_pnl': round(sized, 2),
    }


@api_view(['GET'])
@permission_classes([AllowAny])
def daytrade_scan_health(request):
    """Scan coverage plus funding and volatility tag tallies.

    GET /api/daytrade/scan-health/?hours=24
    """
    try:
        hours = max(1, min(48, int(request.query_params.get('hours', 24))))
    except ValueError:
        hours = 24
    trades = _closed_tagged_trades()
    return Response({
        'scan': scan_health(timezone.now(), hours),
        'funding': funding_tally(trades),
        'vol_size': vol_tally(trades),
    })
