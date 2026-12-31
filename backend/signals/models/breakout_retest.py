"""Models for the breakout-retest paper engine (15m entries, 1h trend).

Kept apart from the other bots so this strategy is measured on its own.
A setup is a confirmed retest with a resting stop order; the monitor
fills it on 1m bars and manages the trade to stop, target or time exit.
Paper only; fees, slippage and funding are netted into P/L.
"""
from decimal import Decimal

from django.db import models
from django.utils.translation import gettext_lazy as _

DEFAULT_BREAKOUT_SYMBOLS = [
    'BTCUSDT', 'ETHUSDT', 'SOLUSDT', 'BNBUSDT', 'DOGEUSDT',
    'AVAXUSDT', 'DOTUSDT', 'SEIUSDT', 'ARBUSDT', 'WLDUSDT',
]
DIRECTION_CHOICES = [('LONG', _('Long')), ('SHORT', _('Short'))]


class BreakoutRetestConfig(models.Model):
    """Singleton config for the breakout-retest paper engine."""

    name = models.CharField(max_length=50, default='default', unique=True)
    enabled = models.BooleanField(
        default=False,
        help_text=_("Master switch for the breakout-retest paper engine"),
    )
    symbols = models.JSONField(
        default=list, blank=True,
        help_text=_("Symbols to scan (default: the 10 backtested coins)"),
    )
    lookback = models.PositiveIntegerField(default=20, help_text=_("Bars in the broken range"))
    retest_bars = models.PositiveIntegerField(default=12, help_text=_("Bars allowed for the retest"))
    entry_bars = models.PositiveIntegerField(default=4, help_text=_("Bars the stop order stays valid"))
    min_stop_pct = models.FloatField(default=3.0, help_text=_("Minimum stop distance from entry (%)"))
    rr = models.FloatField(default=2.0, help_text=_("Target as a multiple of the stop distance"))
    btc_gate_longs = models.BooleanField(
        default=True, help_text=_("Longs only while BTC's daily close is above its 50-day SMA"),
    )
    max_hold_hours = models.PositiveIntegerField(default=120, help_text=_("Close after this long"))
    daily_stop_r = models.FloatField(
        default=3.0, help_text=_("No new entries after losing this many R today (UTC)"),
    )
    daily_stop_losses = models.PositiveIntegerField(
        default=3, help_text=_("No new entries after this many losses in a row today (UTC)"),
    )
    account_equity = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal('10000'),
        help_text=_("Starting paper equity (USDT)"),
    )
    margin_per_trade = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal('100.00'),
        help_text=_("Fixed margin (USDT) per trade; position = margin x leverage"),
    )
    leverage = models.PositiveIntegerField(default=10)
    taker_fee = models.DecimalField(max_digits=8, decimal_places=6, default=Decimal('0.0004'))
    maker_fee = models.DecimalField(max_digits=8, decimal_places=6, default=Decimal('0.0002'))
    slippage_rate = models.DecimalField(max_digits=8, decimal_places=6, default=Decimal('0.0002'))
    funding_rate_8h = models.DecimalField(max_digits=8, decimal_places=6, default=Decimal('0.0001'))
    funding_filter_enabled = models.BooleanField(
        default=False,
        help_text=_("Skip setups on the crowded side of funding (shorts when the 3-day average "
                    "is below 0, longs when above 0.01%/8h). Off = tag only."),
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'breakout_retest_config'
        verbose_name = _('Breakout Retest Config')
        verbose_name_plural = _('Breakout Retest Config')

    def __str__(self):
        return f"BreakoutRetestConfig({self.name}, enabled={self.enabled})"

    @classmethod
    def get_active(cls):
        """Return the config row, creating it with defaults if missing.

        Returns:
            The ``BreakoutRetestConfig`` named 'default'.
        """
        config, _created = cls.objects.get_or_create(
            name='default', defaults={'symbols': list(DEFAULT_BREAKOUT_SYMBOLS)},
        )
        return config

    def scan_symbols(self):
        """Configured symbols, or the default coins when unset.

        Returns:
            List of Binance futures symbols.
        """
        return self.symbols or list(DEFAULT_BREAKOUT_SYMBOLS)


class BreakoutRetestSetup(models.Model):
    """A confirmed retest with a resting stop order (the signal feed)."""

    STATUS_CHOICES = [
        ('PENDING', _('Pending')),
        ('FILLED', _('Filled')),
        ('EXPIRED', _('Expired')),
        ('SKIPPED', _('Skipped')),
    ]

    symbol = models.CharField(max_length=20, db_index=True)
    direction = models.CharField(max_length=10, choices=DIRECTION_CHOICES)
    breakout_time = models.DateTimeField(help_text=_("Close time of the breakout candle"))
    confirm_time = models.DateTimeField(help_text=_("Close time of the confirmation candle"))
    level = models.DecimalField(max_digits=20, decimal_places=8)
    trigger_price = models.DecimalField(max_digits=20, decimal_places=8)
    structure_stop = models.DecimalField(max_digits=20, decimal_places=8)
    atr = models.DecimalField(max_digits=20, decimal_places=8)
    valid_until = models.DateTimeField()
    checked_until = models.DateTimeField(help_text=_("Next 1m bar the monitor has not seen"))
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='PENDING', db_index=True)
    skip_reason = models.CharField(max_length=30, blank=True, default='')
    meta = models.JSONField(
        default=dict, blank=True, help_text=_("Funding and volatility tags recorded at the scan"),
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'breakout_retest_setups'
        ordering = ['-created_at']
        verbose_name = _('Breakout Retest Setup')
        verbose_name_plural = _('Breakout Retest Setups')
        constraints = [
            models.UniqueConstraint(fields=['symbol', 'breakout_time'], name='breakout_setup_per_breakout'),
        ]
        indexes = [models.Index(fields=['status', '-created_at'])]

    def __str__(self):
        return f"BR {self.direction} {self.symbol} @ {self.trigger_price} [{self.status}]"


class BreakoutRetestPaperTrade(models.Model):
    """A filled breakout-retest paper trade, closed net of costs."""

    STATUS_CHOICES = [
        ('OPEN', _('Open')),
        ('CLOSED_TP', _('Closed - Take Profit')),
        ('CLOSED_SL', _('Closed - Stop Loss')),
        ('CLOSED_TIME', _('Closed - Time Exit')),
        ('CLOSED_MANUAL', _('Closed - Manual')),
    ]

    setup = models.OneToOneField(
        BreakoutRetestSetup, null=True, blank=True, on_delete=models.SET_NULL, related_name='trade',
    )
    symbol = models.CharField(max_length=20, db_index=True)
    direction = models.CharField(max_length=10, choices=DIRECTION_CHOICES)
    entry_price = models.DecimalField(max_digits=20, decimal_places=8)
    stop_loss = models.DecimalField(max_digits=20, decimal_places=8)
    take_profit = models.DecimalField(max_digits=20, decimal_places=8)
    stop_pct = models.DecimalField(max_digits=8, decimal_places=4, help_text=_("Stop distance (%)"))
    quantity = models.DecimalField(max_digits=24, decimal_places=8)
    notional = models.DecimalField(max_digits=14, decimal_places=2)
    position_size = models.DecimalField(max_digits=14, decimal_places=2, help_text=_("Margin (USDT)"))
    risk_amount = models.DecimalField(max_digits=14, decimal_places=2, help_text=_("USDT risked to the stop"))
    leverage = models.PositiveIntegerField(default=10)
    entry_time = models.DateTimeField(help_text=_("Open time of the 1m bar that filled"))
    checked_until = models.DateTimeField(help_text=_("Next 1m bar the monitor has not seen"))
    exit_price = models.DecimalField(max_digits=20, decimal_places=8, null=True, blank=True)
    exit_time = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=14, choices=STATUS_CHOICES, default='OPEN', db_index=True)
    r_multiple = models.DecimalField(max_digits=10, decimal_places=4, default=0)
    profit_loss = models.DecimalField(max_digits=20, decimal_places=8, default=0, help_text=_("Net (USDT)"))
    fees_paid = models.DecimalField(max_digits=20, decimal_places=8, default=0)
    funding_paid = models.DecimalField(max_digits=20, decimal_places=8, default=0)
    profit_loss_percentage = models.DecimalField(max_digits=10, decimal_places=4, default=0)
    live_trade_id = models.PositiveIntegerField(
        null=True, blank=True, help_text=_("FuturesTrade id of the live order sent for this trade"),
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'breakout_retest_paper_trades'
        ordering = ['-created_at']
        verbose_name = _('Breakout Retest Paper Trade')
        verbose_name_plural = _('Breakout Retest Paper Trades')
        indexes = [
            models.Index(fields=['symbol', 'status']),
            models.Index(fields=['status', '-created_at']),
        ]

    def __str__(self):
        return f"BR {self.direction} {self.symbol} [{self.status}]"

    @property
    def side(self):
        """+1 for longs, -1 for shorts.

        Returns:
            Direction sign.
        """
        return 1 if self.direction == 'LONG' else -1
