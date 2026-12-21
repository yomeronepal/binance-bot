"""Read-only API for the daily stock FVG paper engine.

Each variant (A, B) has its own trade, position and summary
endpoints in the shapes the shared BotPerformance frontend component
expects; the orders list covers both.
"""
from decimal import Decimal

from django.db.models import Q
from django.utils import timezone
from rest_framework import status as http_status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import AllowAny, IsAdminUser, IsAuthenticated
from rest_framework.response import Response

from signals.models.stock_fvg import StockFvgConfig, StockFvgOrder, StockFvgPaperTrade
from signals.serializers.stock_fvg import StockFvgOrderSerializer, StockFvgPaperTradeSerializer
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
        queryset: Trade or order queryset.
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


def _not_found():
    """404 response for an unknown variant.

    Returns:
        DRF ``Response``.
    """
    return Response({'detail': 'Unknown variant'}, status=http_status.HTTP_404_NOT_FOUND)


def _live_prices(symbols):
    """Current perpetual prices, empty on failure.

    Args:
        symbols: Perp symbols.

    Returns:
        Dict of symbol to Decimal price.
    """
    from scanner.tasks.stock_fvg_scanner import fetch_prices
    try:
        return fetch_prices(symbols)
    except Exception:
        return {}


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
        price = prices.get(p['symbol'])
        if price is None:
            continue
        unrealized = (price - Decimal(str(p['entry_price']))) * Decimal(str(p['quantity']))
        margin = Decimal(str(p['position_size'] or 0))
        p.update({
            'current_price': float(price),
            'unrealized_pnl': float(unrealized),
            'profit_loss': float(unrealized),
            'profit_loss_percentage': float(unrealized / margin * 100) if margin else 0,
            'trade_id': p['id'],
            'current_value': float(margin + unrealized),
            'has_real_time_price': True,
        })
        total += unrealized
    return positions, total


@api_view(['GET'])
@permission_classes([AllowAny])
def stock_fvg_orders_list(request):
    """Paginated buy limits of all variants. GET /api/stock-fvg/orders/"""
    queryset = _apply_filters(StockFvgOrder.objects.select_related('config'), request)
    variant = request.query_params.get('variant')
    if variant:
        queryset = queryset.filter(config__name=variant.upper())
    paginator = _paginator()
    page = paginator.paginate_queryset(queryset.order_by('-signal_date', '-gap_atr'), request)
    return paginator.get_paginated_response(StockFvgOrderSerializer(page, many=True).data)


@api_view(['GET'])
@permission_classes([AllowAny])
def stock_fvg_trades_list(request, variant):
    """Paginated paper trades of one variant."""
    config = StockFvgConfig.get_variant(variant)
    if config is None:
        return _not_found()
    queryset = _apply_filters(config.trades.select_related('config'), request)
    paginator = _paginator()
    page = paginator.paginate_queryset(queryset.order_by('-entry_time'), request)
    return paginator.get_paginated_response(StockFvgPaperTradeSerializer(page, many=True).data)


@api_view(['GET'])
@permission_classes([AllowAny])
def stock_fvg_open_positions(request, variant):
    """Open positions of one variant with live P/L."""
    config = StockFvgConfig.get_variant(variant)
    if config is None:
        return _not_found()
    queryset = _apply_filters(config.trades.filter(status='OPEN').select_related('config'), request)
    positions = list(StockFvgPaperTradeSerializer(queryset.order_by('-entry_time'), many=True).data)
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
def stock_fvg_close_trade(request, variant, trade_id):
    """Admin: close an open trade at the current price, net of costs."""
    from scanner.tasks.stock_fvg_scanner import close_trade
    trade = StockFvgPaperTrade.objects.filter(
        id=trade_id, status='OPEN', config__name=variant.upper(),
    ).select_related('config').first()
    if trade is None:
        return Response({'detail': 'Open trade not found'}, status=http_status.HTTP_404_NOT_FOUND)
    price = _live_prices([trade.symbol]).get(trade.symbol)
    if price is None:
        return Response({'detail': 'No live price available'},
                        status=http_status.HTTP_503_SERVICE_UNAVAILABLE)
    close_trade(trade, price, 'CLOSED_MANUAL', trade.config, timezone.now())
    return Response(StockFvgPaperTradeSerializer(trade).data)


def _summary_payload(metrics, total_pnl, unrealized, config):
    """Summary fields in the shape BotPerformance expects.

    Args:
        metrics: Output of ``_compute_performance_metrics``.
        total_pnl: Realized plus unrealized P/L.
        unrealized: Unrealized P/L.
        config: ``StockFvgConfig``.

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
        'variant': config.name,
        'label': config.label,
        'max_concurrent_positions': config.max_positions,
    }


def _exit_mix(closed):
    """Count of closed trades by exit status.

    Args:
        closed: Closed trade queryset.

    Returns:
        Dict of status to count.
    """
    return {s: closed.filter(status=s).count()
            for s in ('CLOSED_TP', 'CLOSED_BE', 'CLOSED_SL', 'CLOSED_TIME', 'CLOSED_MANUAL')}


@api_view(['GET'])
@permission_classes([AllowAny])
def stock_fvg_summary(request, variant):
    """Performance summary of one variant."""
    config = StockFvgConfig.get_variant(variant)
    if config is None:
        return _not_found()
    base = _apply_filters(config.trades.all(), request)
    metrics = _compute_performance_metrics(base)
    positions = list(StockFvgPaperTradeSerializer(base.filter(status='OPEN'), many=True).data)
    _positions, unrealized = _attach_live_pnl(positions)
    unrealized = round(float(unrealized), 2)
    total_pnl = round(metrics['total_profit_loss'] + unrealized, 2)
    metrics['unrealized_pnl'], metrics['total_pnl'] = unrealized, total_pnl
    payload = _summary_payload(metrics, total_pnl, unrealized, config)
    closed = base.filter(status__startswith='CLOSED')
    payload['exit_mix'] = _exit_mix(closed)
    payload['pending_orders'] = config.orders.filter(status='PENDING').count()
    payload['recent_closed_trades'] = StockFvgPaperTradeSerializer(
        closed.select_related('config').order_by('-exit_time')[:10], many=True,
    ).data
    return Response(payload)


def _expiry_fields(order, now):
    """Sessions left and last fill day of a resting order.

    Args:
        order: ``StockFvgOrder`` with its config loaded.
        now: Aware datetime.

    Returns:
        Dict with ``sessions_left`` and ``expires_on`` (None unless
        the order is still pending).
    """
    from scanner.services.nyse_calendar import expiry
    if order.status != 'PENDING':
        return {'sessions_left': None, 'expires_on': None}
    left, last_day = expiry(order.signal_date, order.config.order_valid_days, now)
    return {'sessions_left': left, 'expires_on': last_day.isoformat()}


def _plan(order, now):
    """Entry, stop and target a variant uses for one order.

    Args:
        order: ``StockFvgOrder`` with its config loaded.
        now: Aware datetime, for the expiry countdown.

    Returns:
        Dict with the variant's status, prices, risk percent and
        expiry.
    """
    from scanner.strategies.stock_fvg_engine import stop_for, target_for
    config = order.config
    entry = float(order.limit_price)
    stop = stop_for(entry, float(order.atr), config)
    return {
        **_expiry_fields(order, now),
        'id': order.id,
        'status': order.status,
        'skip_reason': order.skip_reason,
        'limit': round(entry, 4),
        'stop': round(stop, 4),
        'target': round(target_for(entry, stop, config.rr), 4),
        'risk_pct': round((entry - stop) / entry * 100, 2),
    }


def _signal_row(order):
    """Shared fields of one stock's signal.

    Args:
        order: Any variant's order for the signal.

    Returns:
        Dict of signal fields with an empty ``variants`` map.
    """
    return {
        'ticker': order.ticker,
        'symbol': order.symbol,
        'signal_date': order.signal_date,
        'signal_close': float(order.signal_close),
        'gap_low': float(order.gap_low),
        'gap_high': float(order.gap_high),
        'gap_atr': order.gap_atr,
        'atr': float(order.atr),
        'variants': {},
    }


def _group_signals(orders, now):
    """One row per stock and signal day, holding each variant's plan.

    Args:
        orders: Orders to group.
        now: Aware datetime.

    Returns:
        Rows, newest signal day first, then largest gap first.
    """
    rows = {}
    for order in orders:
        row = rows.setdefault((order.ticker, order.signal_date), _signal_row(order))
        row['variants'][order.config.name] = _plan(order, now)
    return sorted(rows.values(), key=lambda r: (-r['signal_date'].toordinal(), -r['gap_atr']))


def _active_orders():
    """Every order of signals that still have a resting buy limit.

    Returns:
        Queryset of orders (all variants) of those signals.
    """
    keys = set(StockFvgOrder.objects.filter(status='PENDING').values_list('ticker', 'signal_date'))
    if not keys:
        return StockFvgOrder.objects.none()
    match = Q()
    for ticker, day in keys:
        match |= Q(ticker=ticker, signal_date=day)
    return StockFvgOrder.objects.select_related('config').filter(match)


def _attach_prices(rows):
    """Add the live perp price and its distance to the gap bottom.

    Args:
        rows: Signal rows; changed in place.
    """
    prices = _live_prices([r['symbol'] for r in rows])
    for row in rows:
        price = prices.get(row['symbol'])
        row['price'] = float(price) if price is not None else None
        row['to_gap_pct'] = round((row['gap_low'] / row['price'] - 1) * 100, 2) if price else None


@api_view(['GET'])
@permission_classes([AllowAny])
def stock_fvg_scan_status(request):
    """Whether a stock FVG scan is running, and how the last one went.

    Returns:
        Response with ``running`` and ``last``.
    """
    from scanner.tasks.stock_fvg_scanner import scan_state
    return Response(scan_state())


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def stock_fvg_scan_now(request):
    """Queue a manual stock FVG scan (admins only).

    Returns:
        202 with the scan state when queued, 409 when a scan is
        already queued or running, 403 for non-admin users.
    """
    from scanner.tasks.stock_fvg_scanner import queue_manual_scan, scan_state
    if not request.user.is_staff:
        return Response({'detail': 'Only admins can start a scan.'}, status=http_status.HTTP_403_FORBIDDEN)
    if not queue_manual_scan():
        return Response({**scan_state(), 'detail': 'A scan is already running.'},
                        status=http_status.HTTP_409_CONFLICT)
    return Response(scan_state(), status=http_status.HTTP_202_ACCEPTED)


@api_view(['GET'])
@permission_classes([AllowAny])
def stock_fvg_signals(request):
    """Gap signals with both variants' plans and expiry.

    GET /api/stock-fvg/signals/ lists active signals (any buy limit
    still resting, from any day), like the day-trade signals page.
    GET /api/stock-fvg/signals/?date=YYYY-MM-DD lists one scan day,
    whatever the orders' status.
    """
    dates = list(StockFvgOrder.objects.order_by('-signal_date')
                 .values_list('signal_date', flat=True).distinct()[:60])
    day = request.query_params.get('date')
    orders = StockFvgOrder.objects.select_related('config').filter(signal_date=day) if day else _active_orders()
    now = timezone.now()
    rows = _group_signals(orders, now)
    _attach_prices(rows)
    blocked = any(v['skip_reason'] == 'market_filter' for r in rows for v in r['variants'].values())
    return Response({
        'mode': 'day' if day else 'active',
        'date': day,
        'dates': dates,
        'market_ok': not blocked,
        'market_filter': dict(StockFvgConfig.objects.values_list('name', 'market_filter')),
        'count': len(rows),
        'signals': rows,
        'updated_at': timezone.now(),
    })
