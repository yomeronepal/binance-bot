"""Serializers for the daily stock mean-reversion engine."""
from rest_framework import serializers

from signals.models.stock_meanrev import StockMeanRevPaperTrade, StockMeanRevSignal


class StockMeanRevSignalSerializer(serializers.ModelSerializer):
    """An entry signal on one stock session."""

    class Meta:
        model = StockMeanRevSignal
        fields = [
            'id', 'ticker', 'symbol', 'signal_date', 'close', 'rsi', 'ibs',
            'trend_sma', 'status', 'skip_reason', 'created_at',
        ]


class StockMeanRevPaperTradeSerializer(serializers.ModelSerializer):
    """Stock mean-reversion paper trade with net P/L."""

    class Meta:
        model = StockMeanRevPaperTrade
        fields = [
            'id', 'ticker', 'symbol', 'direction', 'signal_date',
            'rsi_at_entry', 'entry_price', 'quantity', 'notional',
            'position_size', 'leverage', 'entry_time', 'exit_price',
            'exit_time', 'sessions_held', 'status', 'profit_loss',
            'fees_paid', 'funding_paid', 'profit_loss_percentage',
            'created_at',
        ]
