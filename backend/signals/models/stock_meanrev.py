"""Models for the daily stock mean-reversion engine (paper only).

Trades Binance USDT-M stock perpetuals (TradFi contracts such as
NVDAUSDT). Signals come from the real stock's daily bars: buy a stock
that is above its 200-day average after a sharp 2-day RSI dip that
closed in the bottom quarter of the day's range, sell when it closes
back above its 5-day average or after 10 sessions.
Long only, equal-sized positions, a cap on open positions, P/L net of
fees, slippage and the funding actually charged while held.
"""
from decimal import Decimal

from django.db import models
from django.utils.translation import gettext_lazy as _

DEFAULT_STOCK_MR_TICKERS = [
    'AAPL', 'MSFT', 'NVDA', 'META', 'AMZN', 'GOOGL', 'TSLA', 'AVGO',
    'ORCL', 'JPM', 'WMT', 'LLY', 'AMD', 'TSM', 'V', 'HD', 'DIS',
    'CSCO', 'QCOM', 'INTC', 'BRK-B', 'MU',
]


def perp_symbol(ticker):
    """Binance perpetual symbol for a stock ticker.

    Args:
        ticker: Stock ticker as listed on Yahoo, e.g. ``BRK-B``.

    Returns:
        The USDT-M symbol, e.g. ``BRKBUSDT``.
    """
    return ticker.replace('-', '').replace('.', '').upper() + 'USDT'


class StockMeanRevConfig(models.Model):
    """Singleton config for the stock mean-reversion paper engine."""

    name = models.CharField(max_length=50, default='default', unique=True)
    enabled = models.BooleanField(
        default=False,
        help_text=_("Master switch for the stock mean-reversion paper engine"),
    )
    tickers = models.JSONField(
        default=list,
        blank=True,
        help_text=_("Stock tickers to scan (Yahoo spelling, e.g. BRK-B)"),
    )
    rsi_period = models.PositiveIntegerField(default=2)
    rsi_entry = models.FloatField(
        default=5.0, help_text=_("Buy when the RSI closes below this"),
    )
    max_ibs = models.FloatField(
        default=0.25,
        help_text=_(
            "Only buy when the close is in the bottom part of the day's "
            "range: (close - low) / (high - low) below this (0 = off)"
        ),
    )
    trend_sma_days = models.PositiveIntegerField(
        default=200, help_text=_("Only buy while the close is above this average"),
    )
    exit_sma_days = models.PositiveIntegerField(
        default=5, help_text=_("Sell when the close is back above this average"),
    )
    max_hold_days = models.PositiveIntegerField(
        default=10, help_text=_("Sell after this many sessions regardless"),
    )
    max_positions = models.PositiveIntegerField(
        default=5, help_text=_("Open positions at most"),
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
    fee_rate = models.DecimalField(max_digits=8, decimal_places=6, default=Decimal('0.0004'))
    slippage_rate = models.DecimalField(max_digits=8, decimal_places=6, default=Decimal('0.0002'))
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'stock_meanrev_config'
        verbose_name = _('Stock Mean-Reversion Config')
        verbose_name_plural = _('Stock Mean-Reversion Config')

    def __str__(self):
        return f"StockMeanRevConfig({self.name}, enabled={self.enabled})"

    @classmethod
    def get_active(cls):
        """Return the config row, creating it with defaults if missing.

        Returns:
            The single ``StockMeanRevConfig`` row.
        """
        config, _created = cls.objects.get_or_create(
            name='default',
            defaults={'tickers': list(DEFAULT_STOCK_MR_TICKERS)},
        )
        return config

    def scan_tickers(self):
        """Configured tickers, or the defaults when unset.

        Returns:
            List of stock tickers.
        """
        return self.tickers or list(DEFAULT_STOCK_MR_TICKERS)


class StockMeanRevPaperTrade(models.Model):
    """A simulated long on a stock perpetual, closed net of costs."""

    STATUS_CHOICES = [
        ('OPEN', _('Open')),
        ('CLOSED_EXIT', _('Closed - Back above exit average')),
        ('CLOSED_TIME', _('Closed - Max hold reached')),
        ('CLOSED_MANUAL', _('Closed - Manual')),
    ]
    DIRECTION_CHOICES = [('LONG', _('Long'))]

    ticker = models.CharField(max_length=12, db_index=True)
    symbol = models.CharField(max_length=20, db_index=True)
    direction = models.CharField(max_length=10, choices=DIRECTION_CHOICES, default='LONG')
    signal_date = models.DateField(help_text=_("Stock session whose close fired the entry"))
    rsi_at_entry = models.FloatField(default=0)
    entry_price = models.DecimalField(max_digits=20, decimal_places=8)
    quantity = models.DecimalField(max_digits=20, decimal_places=8)
    notional = models.DecimalField(max_digits=14, decimal_places=2)
    position_size = models.DecimalField(max_digits=14, decimal_places=2, help_text=_("Margin (USDT)"))
    leverage = models.PositiveIntegerField(default=1)
    entry_time = models.DateTimeField()
    exit_price = models.DecimalField(max_digits=20, decimal_places=8, null=True, blank=True)
    exit_time = models.DateTimeField(null=True, blank=True)
    sessions_held = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=14, choices=STATUS_CHOICES, default='OPEN', db_index=True)
    profit_loss = models.DecimalField(
        max_digits=20, decimal_places=8, default=0,
        help_text=_("Net of fees, slippage and funding (USDT)"),
    )
    fees_paid = models.DecimalField(max_digits=20, decimal_places=8, default=0)
    funding_paid = models.DecimalField(max_digits=20, decimal_places=8, default=0)
    profit_loss_percentage = models.DecimalField(max_digits=10, decimal_places=4, default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'stock_meanrev_paper_trades'
        ordering = ['-created_at']
        verbose_name = _('Stock Mean-Reversion Paper Trade')
        verbose_name_plural = _('Stock Mean-Reversion Paper Trades')
        indexes = [
            models.Index(fields=['ticker', 'status']),
            models.Index(fields=['status', '-created_at']),
        ]

    def __str__(self):
        return f"SMR {self.ticker} [{self.status}]"


class StockMeanRevSignal(models.Model):
    """An entry signal on one stock session, traded or skipped."""

    STATUS_CHOICES = [
        ('EXECUTED', _('Executed')),
        ('SKIPPED', _('Skipped')),
    ]

    ticker = models.CharField(max_length=12, db_index=True)
    symbol = models.CharField(max_length=20)
    signal_date = models.DateField()
    close = models.DecimalField(max_digits=20, decimal_places=8)
    rsi = models.FloatField()
    ibs = models.FloatField(default=0.5, help_text=_("Close position in the day's range (0 = low)"))
    trend_sma = models.DecimalField(max_digits=20, decimal_places=8)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, db_index=True)
    skip_reason = models.CharField(max_length=40, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'stock_meanrev_signals'
        ordering = ['-created_at']
        verbose_name = _('Stock Mean-Reversion Signal')
        verbose_name_plural = _('Stock Mean-Reversion Signals')
        constraints = [
            models.UniqueConstraint(
                fields=['ticker', 'signal_date'],
                name='stock_meanrev_signal_dedup',
            ),
        ]

    def __str__(self):
        return f"SMR {self.ticker} {self.signal_date} [{self.status}]"
