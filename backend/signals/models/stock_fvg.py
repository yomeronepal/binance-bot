"""Models for the daily stock fair-value-gap long engine (paper only).

Trades Binance USDT-M stock perpetuals. Signals come from the real
stock's daily bars: a bullish fair value gap while the stock and SPY
are above their 200-day averages places a buy limit in the gap.
Two variants run side by side on the same signals:

  A: 2.5% stop, 5% target, limit at the gap bottom, valid 20
     sessions, stop to entry at +1R.
  B: 0.75 x ATR stop, 3R target, limit at the gap middle, valid 10
     sessions, stop to entry at +1R.

Each variant has its own paper equity, position cap and trades.
"""
from decimal import Decimal

from django.db import models
from django.utils.translation import gettext_lazy as _

VARIANT_DEFAULTS = {
    'A': {
        'label': '2.5% stop / 5% target',
        'stop_mode': 'PCT', 'stop_pct': 2.5, 'stop_atr': 0.75, 'rr': 2.0,
        'entry_level': 'BOTTOM', 'order_valid_days': 20,
    },
    'B': {
        'label': '0.75 ATR stop / 3R target',
        'stop_mode': 'ATR', 'stop_pct': 2.5, 'stop_atr': 0.75, 'rr': 3.0,
        'entry_level': 'MID', 'order_valid_days': 10,
    },
}


class StockFvgConfig(models.Model):
    """One variant of the stock FVG paper engine."""

    STOP_MODES = [('PCT', _('Fixed percent')), ('ATR', _('ATR multiple'))]
    ENTRY_LEVELS = [('BOTTOM', _('Gap bottom')), ('MID', _('Gap middle')), ('TOP', _('Gap top'))]

    name = models.CharField(max_length=10, unique=True, help_text=_("Variant id, e.g. A"))
    label = models.CharField(max_length=60, blank=True, default='')
    enabled = models.BooleanField(default=False, help_text=_("Master switch for this variant"))
    tickers = models.JSONField(
        default=list, blank=True,
        help_text=_("Yahoo tickers to scan; empty = every Binance single-stock perp"),
    )
    stop_mode = models.CharField(max_length=3, choices=STOP_MODES, default='PCT')
    stop_pct = models.FloatField(default=2.5, help_text=_("Stop below entry in % (PCT mode)"))
    stop_atr = models.FloatField(default=0.75, help_text=_("Stop below entry in ATRs (ATR mode)"))
    rr = models.FloatField(default=2.0, help_text=_("Target in multiples of the risk"))
    entry_level = models.CharField(max_length=6, choices=ENTRY_LEVELS, default='BOTTOM')
    order_valid_days = models.PositiveIntegerField(default=20, help_text=_("Sessions a buy limit rests"))
    breakeven_r = models.FloatField(default=1.0, help_text=_("Move stop to entry at this R (0 = off)"))
    max_hold_days = models.PositiveIntegerField(default=20, help_text=_("Close after this many sessions"))
    min_gap_atr = models.FloatField(default=0.25, help_text=_("Smallest gap, in ATRs"))
    trend_sma_days = models.PositiveIntegerField(default=200)
    market_filter = models.BooleanField(default=True, help_text=_("Only new orders while SPY > its 200-day avg"))
    max_positions = models.PositiveIntegerField(default=5)
    account_equity = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('10000'))
    margin_per_trade = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal('100.00'),
        help_text=_("Fixed margin (USDT) per trade; position = margin x leverage"),
    )
    leverage = models.PositiveIntegerField(default=10)
    taker_fee = models.DecimalField(max_digits=8, decimal_places=6, default=Decimal('0.0004'))
    maker_fee = models.DecimalField(max_digits=8, decimal_places=6, default=Decimal('0.0002'))
    slippage_rate = models.DecimalField(max_digits=8, decimal_places=6, default=Decimal('0.0002'))
    funding_rate_8h = models.DecimalField(max_digits=8, decimal_places=6, default=Decimal('0.0001'))
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'stock_fvg_config'
        ordering = ['name']
        verbose_name = _('Stock FVG Config')
        verbose_name_plural = _('Stock FVG Configs')

    def __str__(self):
        return f"StockFvgConfig({self.name}, enabled={self.enabled})"

    @classmethod
    def ensure_variants(cls):
        """Create variants A and B with their defaults if missing.

        Returns:
            List of all config rows, ordered by name.
        """
        for name, defaults in VARIANT_DEFAULTS.items():
            cls.objects.get_or_create(name=name, defaults=defaults)
        return list(cls.objects.all())

    @classmethod
    def get_variant(cls, name):
        """One variant by name, creating the defaults first.

        Args:
            name: Variant id, e.g. ``'A'``.

        Returns:
            The config row, or None if unknown.
        """
        cls.ensure_variants()
        return cls.objects.filter(name=name.upper()).first()


class StockFvgOrder(models.Model):
    """A resting buy limit placed after a gap signal."""

    STATUS_CHOICES = [
        ('PENDING', _('Pending')),
        ('FILLED', _('Filled')),
        ('EXPIRED', _('Expired')),
        ('SKIPPED', _('Skipped')),
    ]

    config = models.ForeignKey(StockFvgConfig, on_delete=models.CASCADE, related_name='orders')
    ticker = models.CharField(max_length=12, db_index=True)
    symbol = models.CharField(max_length=20, db_index=True)
    signal_date = models.DateField()
    gap_low = models.DecimalField(max_digits=20, decimal_places=8)
    gap_high = models.DecimalField(max_digits=20, decimal_places=8)
    gap_atr = models.FloatField(help_text=_("Gap size in ATRs (deeper fills first)"))
    atr = models.DecimalField(max_digits=20, decimal_places=8)
    limit_price = models.DecimalField(max_digits=20, decimal_places=8)
    signal_close = models.DecimalField(max_digits=20, decimal_places=8)
    status = models.CharField(max_length=8, choices=STATUS_CHOICES, default='PENDING', db_index=True)
    skip_reason = models.CharField(max_length=40, blank=True, default='')
    checked_until = models.DateTimeField(help_text=_("1m bars before this are processed"))
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'stock_fvg_orders'
        ordering = ['-created_at']
        verbose_name = _('Stock FVG Order')
        verbose_name_plural = _('Stock FVG Orders')
        constraints = [
            models.UniqueConstraint(fields=['config', 'ticker', 'signal_date'], name='stock_fvg_order_dedup'),
        ]
        indexes = [models.Index(fields=['config', 'status'])]

    def __str__(self):
        return f"FVG-{self.config.name} {self.ticker} {self.signal_date} [{self.status}]"


class StockFvgPaperTrade(models.Model):
    """A simulated long on a stock perpetual, closed net of costs."""

    STATUS_CHOICES = [
        ('OPEN', _('Open')),
        ('CLOSED_TP', _('Closed - Target')),
        ('CLOSED_SL', _('Closed - Stop')),
        ('CLOSED_BE', _('Closed - Breakeven')),
        ('CLOSED_TIME', _('Closed - Max hold')),
        ('CLOSED_MANUAL', _('Closed - Manual')),
    ]
    DIRECTION_CHOICES = [('LONG', _('Long'))]

    config = models.ForeignKey(StockFvgConfig, on_delete=models.CASCADE, related_name='trades')
    order = models.OneToOneField(StockFvgOrder, on_delete=models.CASCADE, related_name='trade')
    ticker = models.CharField(max_length=12, db_index=True)
    symbol = models.CharField(max_length=20, db_index=True)
    direction = models.CharField(max_length=10, choices=DIRECTION_CHOICES, default='LONG')
    signal_date = models.DateField()
    entry_price = models.DecimalField(max_digits=20, decimal_places=8)
    initial_stop = models.DecimalField(max_digits=20, decimal_places=8)
    stop_loss = models.DecimalField(max_digits=20, decimal_places=8)
    take_profit = models.DecimalField(max_digits=20, decimal_places=8)
    breakeven_moved = models.BooleanField(default=False)
    max_high = models.DecimalField(max_digits=20, decimal_places=8, null=True, blank=True)
    stop_pct = models.DecimalField(max_digits=10, decimal_places=4)
    quantity = models.DecimalField(max_digits=24, decimal_places=8)
    notional = models.DecimalField(max_digits=14, decimal_places=2)
    position_size = models.DecimalField(max_digits=14, decimal_places=2, help_text=_("Margin (USDT)"))
    risk_amount = models.DecimalField(max_digits=14, decimal_places=2)
    leverage = models.PositiveIntegerField(default=2)
    entry_time = models.DateTimeField()
    checked_until = models.DateTimeField()
    sessions_held = models.PositiveIntegerField(default=0)
    exit_price = models.DecimalField(max_digits=20, decimal_places=8, null=True, blank=True)
    exit_time = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=14, choices=STATUS_CHOICES, default='OPEN', db_index=True)
    r_multiple = models.DecimalField(max_digits=10, decimal_places=4, default=0)
    profit_loss = models.DecimalField(max_digits=20, decimal_places=8, default=0)
    fees_paid = models.DecimalField(max_digits=20, decimal_places=8, default=0)
    funding_paid = models.DecimalField(max_digits=20, decimal_places=8, default=0)
    profit_loss_percentage = models.DecimalField(max_digits=10, decimal_places=4, default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'stock_fvg_paper_trades'
        ordering = ['-created_at']
        verbose_name = _('Stock FVG Paper Trade')
        verbose_name_plural = _('Stock FVG Paper Trades')
        indexes = [
            models.Index(fields=['config', 'status']),
            models.Index(fields=['status', '-created_at']),
        ]

    def __str__(self):
        return f"FVG-{self.config.name} {self.ticker} [{self.status}]"
