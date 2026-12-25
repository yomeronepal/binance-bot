"""Read-only API for the breakout-retest paper engine.

Mirrors the order-block and stock endpoint shapes so the shared
BotPerformance frontend component renders it without changes.
"""
from decimal import Decimal

from django.utils import timezone
from rest_framework import status as http_status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import AllowAny, IsAdminUser
from rest_framework.response import Response

from signals.models.breakout_retest import (
    BreakoutRetestConfig,
    BreakoutRetestPaperTrade,
    BreakoutRetestSetup,
)
from signals.serializers.breakout_retest import (
    BreakoutRetestPaperTradeSerializer,
    BreakoutRetestSetupSerializer,
)
from signals.views.daytrade_health import funding_tally, vol_tally
from signals.views.public_paper_trading import _compute_performance_metrics


def _paginator():
    """Page-number paginator shared by the list endpoints.

    Returns:
        Configured ``PageNumberPagination``.
    """
    paginator = PageNumberPagination()
    paginator.page_size = 20
    paginator.page_size_query_param = 'page_size'
    paginator.max_page_size = 100
    return paginator


def _apply_filters(queryset, request):
    """Optional symbol and status filters.

    Args:
        queryset: Trade or setup queryset.
        request: DRF request.

    Returns:
        Filtered queryset.
    """
    symbol = request.query_params.get('symbol')
    status = request.query_params.get('status')
    if symbol:
        queryset = queryset.filter(symbol=symbol.upper())
    if status:
        queryset = queryset.filter(status=status.upper())
    return queryset


def _live_prices(symbols):
    """Current futures prices, empty on failure.

    Args:
        symbols: Futures symbols.

    Returns:
        Dict of symbol to Decimal price.
    """
    from scanner.tasks.breakout_retest_scanner import fetch_prices
    try:
        return fetch_prices(symbols)
    except Exception:
        return {}


def _unrealized(position, price):
    """Direction-aware unrealized P/L of one serialized position.

    Args:
        position: Serialized open trade.
        price: Current price (Decimal).

    Returns:
        Unrealized P/L as Decimal.
    """
    side = 1 if position['direction'] == 'LONG' else -1
    entry = Decimal(str(position['entry_price']))
    return side * (price - entry) * Decimal(str(position['quantity']))


def _price_change_pct(position, price):
    """Percent move of the price since entry.

    Args:
        position: Serialized open trade.
        price: Current price (Decimal).

    Returns:
        Percent change as float, 0 when entry is missing.
    """
    entry = Decimal(str(position['entry_price'] or 0))
    return float((price - entry) / entry * 100) if entry else 0.0


def _attach_live_pnl(positions):
    """Annotate open positions with price and unrealized P/L.

    Args:
        positions: Serialized open trades.

    Returns:
        Tuple (positions, total unrealized Decimal).
    """
    prices = _live_prices([p['symbol'] for p in positions])
    total = Decimal('0')
    for p in positions:
        p.update({'trade_id': p['id'], 'market_type': 'FUTURES'})
        price = prices.get(p['symbol'])
        if price is None:
            continue
        unrealized = _unrealized(p, price)
        margin = Decimal(str(p['position_size'] or 0))
        pct = float(unrealized / margin * 100) if margin else 0
        p.update({
            'current_price': float(price),
            'price_change_pct': _price_change_pct(p, price),
            'unrealized_pnl': float(unrealized),
            'unrealized_pnl_pct': pct,
            'profit_loss': float(unrealized),
            'profit_loss_percentage': pct,
            'current_value': float(margin + unrealized),
            'has_real_time_price': True,
        })
        total += unrealized
    return positions, total


@api_view(['GET'])
@permission_classes([AllowAny])
def breakout_retest_signals_list(request):
    """Paginated setups. GET /api/breakout-retest/signals/"""
    queryset = _apply_filters(BreakoutRetestSetup.objects.all(), request)
    paginator = _paginator()
    page = paginator.paginate_queryset(queryset.order_by('-confirm_time'), request)
    return paginator.get_paginated_response(BreakoutRetestSetupSerializer(page, many=True).data)


@api_view(['GET'])
@permission_classes([AllowAny])
def breakout_retest_trades_list(request):
    """Paginated paper trades. GET /api/breakout-retest/trades/"""
    queryset = _apply_filters(BreakoutRetestPaperTrade.objects.all(), request)
    paginator = _paginator()
    page = paginator.paginate_queryset(queryset.order_by('-entry_time'), request)
    return paginator.get_paginated_response(BreakoutRetestPaperTradeSerializer(page, many=True).data)


@api_view(['GET'])
@permission_classes([AllowAny])
def breakout_retest_open_positions(request):
    """Open positions with live P/L. GET /api/breakout-retest/positions/"""
    queryset = _apply_filters(BreakoutRetestPaperTrade.objects.filter(status='OPEN'), request)
    positions = list(BreakoutRetestPaperTradeSerializer(queryset.order_by('-entry_time'), many=True).data)
    positions, unrealized = _attach_live_pnl(positions)
    return Response({
        'count': len(positions),
        'positions': positions,
        'total_unrealized_pnl': float(unrealized),
        'total_investment': round(sum(float(p['position_size'] or 0) for p in positions), 2),
        'total_current_value': round(sum(float(p.get('current_value') or 0) for p in positions), 2),
    })


@api_view(['POST'])
@permission_classes([IsAdminUser])
def breakout_retest_close_trade(request, trade_id):
    """Admin: close an open trade at the current price, net of costs."""
    from scanner.tasks.breakout_retest_scanner import close_trade
    try:
        trade = BreakoutRetestPaperTrade.objects.get(id=trade_id, status='OPEN')
    except BreakoutRetestPaperTrade.DoesNotExist:
        return Response({'detail': 'Open trade not found'}, status=http_status.HTTP_404_NOT_FOUND)
    price = _live_prices([trade.symbol]).get(trade.symbol)
    if price is None:
        return Response({'detail': 'No live price available'},
                        status=http_status.HTTP_503_SERVICE_UNAVAILABLE)
    close_trade(trade, price, 'CLOSED_MANUAL', BreakoutRetestConfig.get_active(), timezone.now())
    return Response(BreakoutRetestPaperTradeSerializer(trade).data)


def _summary_payload(metrics, total_pnl, unrealized, config):
    """Summary fields in the shape BotPerformance expects.

    Args:
        metrics: Output of ``_compute_performance_metrics``.
        total_pnl: Realized plus unrealized P/L.
        unrealized: Unrealized P/L.
        config: ``BreakoutRetestConfig``.

    Returns:
        Response dict.
    """
    initial = float(config.account_equity)
    realized = metrics['total_profit_loss']
    return {
        'performance': metrics,
        'open_trades_count': metrics['open_trades'],
        'bot_total_pnl': total_pnl,
        'bot_win_rate': metrics['win_rate'],
        'bot_total_trades': metrics['total_trades'],
        'bot_realized_pnl': realized,
        'bot_unrealized_pnl': unrealized,
        'total_trades': metrics['total_trades'],
        'open_trades': metrics['open_trades'],
        'win_rate': metrics['win_rate'],
        'profitable_trades': metrics['profitable_trades'],
        'losing_trades': metrics['losing_trades'],
        'realized_pnl': realized,
        'unrealized_pnl': unrealized,
        'total_profit_loss': total_pnl,
        'avg_profit_loss': metrics['avg_profit_loss'],
        'best_trade': metrics['best_trade'],
        'worst_trade': metrics['worst_trade'],
        'initial_balance': initial,
        'roi_percent': round(total_pnl / initial * 100, 2) if initial else 0,
        'enabled': config.enabled,
    }


@api_view(['GET'])
@permission_classes([AllowAny])
def breakout_retest_summary(request):
    """Performance summary. GET /api/breakout-retest/summary/"""
    base = _apply_filters(BreakoutRetestPaperTrade.objects.all(), request)
    metrics = _compute_performance_metrics(base)
    positions = list(BreakoutRetestPaperTradeSerializer(base.filter(status='OPEN'), many=True).data)
    _positions, unrealized = _attach_live_pnl(positions)
    unrealized = round(float(unrealized), 2)
    total_pnl = round(metrics['total_profit_loss'] + unrealized, 2)
    metrics['unrealized_pnl'] = unrealized
    metrics['total_pnl'] = total_pnl
    payload = _summary_payload(metrics, total_pnl, unrealized, BreakoutRetestConfig.get_active())
    recent = base.filter(status__startswith='CLOSED').order_by('-exit_time')[:10]
    payload['recent_closed_trades'] = BreakoutRetestPaperTradeSerializer(recent, many=True).data
    return Response(payload)


def _closed_tagged_trades():
    """Closed trades whose setup carries the overlay tags.

    Returns:
        List of (pnl, meta) pairs.
    """
    rows = BreakoutRetestPaperTrade.objects.filter(
        status__startswith='CLOSED', setup__isnull=False,
    ).values_list('profit_loss', 'setup__meta')
    return [(float(pnl or 0), meta or {}) for pnl, meta in rows if 'funding_rule' in (meta or {})]


@api_view(['GET'])
@permission_classes([AllowAny])
def breakout_retest_overlay_stats(request):
    """Closed trades by funding tag and at the volatility size.

    GET /api/breakout-retest/overlay-stats/
    """
    trades = _closed_tagged_trades()
    return Response({'funding': funding_tally(trades), 'vol_size': vol_tally(trades)})
