"""Serializers for the daily stock FVG engine."""
from rest_framework import serializers

from signals.models.stock_fvg import StockFvgOrder, StockFvgPaperTrade


class StockFvgOrderSerializer(serializers.ModelSerializer):
    """A buy limit placed on a gap signal."""

    variant = serializers.CharField(source='config.name', read_only=True)

    class Meta:
        model = StockFvgOrder
        fields = [
            'id', 'variant', 'ticker', 'symbol', 'signal_date', 'gap_low',
            'gap_high', 'gap_atr', 'atr', 'limit_price', 'signal_close',
            'status', 'skip_reason', 'created_at',
        ]


class StockFvgPaperTradeSerializer(serializers.ModelSerializer):
    """Stock FVG paper trade with net P/L."""

    variant = serializers.CharField(source='config.name', read_only=True)

    class Meta:
        model = StockFvgPaperTrade
        fields = [
            'id', 'variant', 'ticker', 'symbol', 'direction', 'signal_date',
            'entry_price', 'initial_stop', 'stop_loss', 'take_profit',
            'breakeven_moved', 'stop_pct', 'quantity', 'notional',
            'position_size', 'risk_amount', 'leverage', 'entry_time',
            'sessions_held', 'exit_price', 'exit_time', 'status',
            'r_multiple', 'profit_loss', 'fees_paid', 'funding_paid',
            'profit_loss_percentage', 'created_at',
        ]
