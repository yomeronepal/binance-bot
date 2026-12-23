"""Serializers for the breakout-retest paper engine."""
from rest_framework import serializers

from signals.models.breakout_retest import BreakoutRetestPaperTrade, BreakoutRetestSetup


class BreakoutRetestSetupSerializer(serializers.ModelSerializer):
    """A confirmed retest and its stop order."""

    class Meta:
        model = BreakoutRetestSetup
        fields = [
            'id', 'symbol', 'direction', 'breakout_time', 'confirm_time',
            'level', 'trigger_price', 'structure_stop', 'atr', 'valid_until',
            'status', 'skip_reason', 'meta', 'created_at',
        ]


class BreakoutRetestPaperTradeSerializer(serializers.ModelSerializer):
    """Breakout-retest paper trade with net P/L."""

    class Meta:
        model = BreakoutRetestPaperTrade
        fields = [
            'id', 'symbol', 'direction', 'entry_price', 'stop_loss',
            'take_profit', 'stop_pct', 'quantity', 'notional',
            'position_size', 'risk_amount', 'leverage', 'entry_time',
            'exit_price', 'exit_time', 'status', 'r_multiple',
            'profit_loss', 'fees_paid', 'funding_paid',
            'profit_loss_percentage', 'created_at',
        ]
