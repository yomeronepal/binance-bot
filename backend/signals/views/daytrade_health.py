"""Day-trade scan health and research-overlay tallies.

GET /api/daytrade/scan-health/ returns:
- scan: how many scheduled 15m scans ran in the last 24 hours.
- funding: closed system trades grouped by the funding rule tag.
- vol_size: closed P/L as traded and as the volatility size would have
  scaled it.
- vol_pause: the volatility pause setting, BTC's current 30-day
  volatility and the signals the pause skipped in the last 30 days.
"""
from datetime import timedelta

from django.core.cache import cache
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from scanner.services.overlay_inputs import BTC_CLOSES_KEY
from scanner.strategies.daytrade_overlays import btc_vol30_pct, vol_paused
from scanner.tasks.daytrade_scan_health import scan_health

RULES = ('pass', 'skip', 'unknown')
SKIP_WINDOW = timedelta(days=30)
BACKTEST = {
    'period': 'Oct 2023 - Nov 2026, 10 live coins',
    'pnl_without': 7805, 'pnl_with': 8931,
    'drawdown_without': 1291, 'drawdown_with': 1201,
    'walk_forward_without': 6195, 'walk_forward_with': 6968,
    'signals_skipped_pct': 12,
}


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


def _latest_vol():
    """BTC 30-day volatility from cached closes or the newest signal.

    Returns:
        Tuple (volatility % a year or None, source label).
    """
    vol = btc_vol30_pct(cache.get(BTC_CLOSES_KEY) or [])
    if vol is not None:
        return vol, 'btc_daily_closes'
    from signals.models.daytrade import DayTradeSignal
    meta = (DayTradeSignal.objects.filter(meta__has_key='btc_vol30_pct')
            .order_by('-created_at').values_list('meta', flat=True).first())
    if meta and meta.get('btc_vol30_pct') is not None:
        return float(meta['btc_vol30_pct']), 'last_signal'
    return None, 'unknown'


def _skipped_signals(now):
    """Signals the volatility pause skipped in the last 30 days.

    Args:
        now: Reference time.

    Returns:
        Dict with count and the newest skip time (ISO) or None.
    """
    from signals.models.daytrade import DayTradeSignal
    rows = DayTradeSignal.objects.filter(
        meta__skip_reason='vol_pause', created_at__gte=now - SKIP_WINDOW)
    last = rows.order_by('-created_at').values_list('created_at', flat=True).first()
    return {'count': rows.count(), 'last_at': last.isoformat() if last else None}


def vol_pause_status(now):
    """Volatility pause setting, current reading and recent skips.

    Args:
        now: Reference time.

    Returns:
        Dict for the scan-health response.
    """
    from signals.models.daytrade import DayTradeStrategyConfig
    config = DayTradeStrategyConfig.get_active()
    enabled = bool(getattr(config, 'vol_pause_enabled', False))
    limit = float(getattr(config, 'vol_pause_max_pct', 55.0) or 55.0)
    vol, source = _latest_vol()
    return {
        'enabled': enabled,
        'max_pct': limit,
        'btc_vol30_pct': None if vol is None else round(vol, 1),
        'source': source,
        'paused': vol_paused(vol, limit if enabled else None),
        'skipped_30d': _skipped_signals(now),
        'backtest': BACKTEST,
    }


@api_view(['GET'])
@permission_classes([AllowAny])
def daytrade_scan_health(request):
    """Scan coverage, overlay tallies and the volatility pause.

    GET /api/daytrade/scan-health/?hours=24
    """
    try:
        hours = max(1, min(48, int(request.query_params.get('hours', 24))))
    except ValueError:
        hours = 24
    trades = _closed_tagged_trades()
    now = timezone.now()
    return Response({
        'scan': scan_health(now, hours),
        'funding': funding_tally(trades),
        'vol_size': vol_tally(trades),
        'vol_pause': vol_pause_status(now),
    })
