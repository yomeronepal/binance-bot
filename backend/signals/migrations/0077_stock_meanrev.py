"""Add the daily stock mean-reversion paper engine tables."""
from decimal import Decimal
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('signals', '0076_daytrade_streak_pause'),
    ]

    operations = [
        migrations.CreateModel(
            name='StockMeanRevConfig',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(default='default', max_length=50, unique=True)),
                ('enabled', models.BooleanField(default=False, help_text='Master switch for the stock mean-reversion paper engine')),
                ('tickers', models.JSONField(blank=True, default=list, help_text='Stock tickers to scan (Yahoo spelling, e.g. BRK-B)')),
                ('rsi_period', models.PositiveIntegerField(default=2)),
                ('rsi_entry', models.FloatField(default=5.0, help_text='Buy when the RSI closes below this')),
                ('max_ibs', models.FloatField(default=0.25, help_text="Only buy when the close is in the bottom part of the day's range: (close - low) / (high - low) below this (0 = off)")),
                ('trend_sma_days', models.PositiveIntegerField(default=200, help_text='Only buy while the close is above this average')),
                ('exit_sma_days', models.PositiveIntegerField(default=5, help_text='Sell when the close is back above this average')),
                ('max_hold_days', models.PositiveIntegerField(default=10, help_text='Sell after this many sessions regardless')),
                ('max_positions', models.PositiveIntegerField(default=5, help_text='Open positions at most; each gets equity / this')),
                ('account_equity', models.DecimalField(decimal_places=2, default=Decimal('10000'), help_text='Starting paper equity (USDT)', max_digits=14)),
                ('leverage', models.PositiveIntegerField(default=1)),
                ('fee_rate', models.DecimalField(decimal_places=6, default=Decimal('0.0004'), max_digits=8)),
                ('slippage_rate', models.DecimalField(decimal_places=6, default=Decimal('0.0002'), max_digits=8)),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
            options={
                'verbose_name': 'Stock Mean-Reversion Config',
                'verbose_name_plural': 'Stock Mean-Reversion Config',
                'db_table': 'stock_meanrev_config',
            },
        ),
        migrations.CreateModel(
            name='StockMeanRevPaperTrade',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('ticker', models.CharField(db_index=True, max_length=12)),
                ('symbol', models.CharField(db_index=True, max_length=20)),
                ('direction', models.CharField(choices=[('LONG', 'Long')], default='LONG', max_length=10)),
                ('signal_date', models.DateField(help_text='Stock session whose close fired the entry')),
                ('rsi_at_entry', models.FloatField(default=0)),
                ('entry_price', models.DecimalField(decimal_places=8, max_digits=20)),
                ('quantity', models.DecimalField(decimal_places=8, max_digits=20)),
                ('notional', models.DecimalField(decimal_places=2, max_digits=14)),
                ('position_size', models.DecimalField(decimal_places=2, help_text='Margin (USDT)', max_digits=14)),
                ('leverage', models.PositiveIntegerField(default=1)),
                ('entry_time', models.DateTimeField()),
                ('exit_price', models.DecimalField(blank=True, decimal_places=8, max_digits=20, null=True)),
                ('exit_time', models.DateTimeField(blank=True, null=True)),
                ('sessions_held', models.PositiveIntegerField(default=0)),
                ('status', models.CharField(choices=[('OPEN', 'Open'), ('CLOSED_EXIT', 'Closed - Back above exit average'), ('CLOSED_TIME', 'Closed - Max hold reached'), ('CLOSED_MANUAL', 'Closed - Manual')], db_index=True, default='OPEN', max_length=14)),
                ('profit_loss', models.DecimalField(decimal_places=8, default=0, help_text='Net of fees, slippage and funding (USDT)', max_digits=20)),
                ('fees_paid', models.DecimalField(decimal_places=8, default=0, max_digits=20)),
                ('funding_paid', models.DecimalField(decimal_places=8, default=0, max_digits=20)),
                ('profit_loss_percentage', models.DecimalField(decimal_places=4, default=0, max_digits=10)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
            ],
            options={
                'verbose_name': 'Stock Mean-Reversion Paper Trade',
                'verbose_name_plural': 'Stock Mean-Reversion Paper Trades',
                'db_table': 'stock_meanrev_paper_trades',
                'ordering': ['-created_at'],
            },
        ),
        migrations.CreateModel(
            name='StockMeanRevSignal',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('ticker', models.CharField(db_index=True, max_length=12)),
                ('symbol', models.CharField(max_length=20)),
                ('signal_date', models.DateField()),
                ('close', models.DecimalField(decimal_places=8, max_digits=20)),
                ('rsi', models.FloatField()),
                ('ibs', models.FloatField(default=0.5, help_text="Close position in the day's range (0 = low)")),
                ('trend_sma', models.DecimalField(decimal_places=8, max_digits=20)),
                ('status', models.CharField(choices=[('EXECUTED', 'Executed'), ('SKIPPED', 'Skipped')], db_index=True, max_length=10)),
                ('skip_reason', models.CharField(blank=True, default='', max_length=40)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
            ],
            options={
                'verbose_name': 'Stock Mean-Reversion Signal',
                'verbose_name_plural': 'Stock Mean-Reversion Signals',
                'db_table': 'stock_meanrev_signals',
                'ordering': ['-created_at'],
            },
        ),
        migrations.AddConstraint(
            model_name='stockmeanrevsignal',
            constraint=models.UniqueConstraint(fields=('ticker', 'signal_date'), name='stock_meanrev_signal_dedup'),
        ),
        migrations.AddIndex(
            model_name='stockmeanrevpapertrade',
            index=models.Index(fields=['ticker', 'status'], name='stock_meanr_ticker_e1b8a1_idx'),
        ),
        migrations.AddIndex(
            model_name='stockmeanrevpapertrade',
            index=models.Index(fields=['status', '-created_at'], name='stock_meanr_status_e631dc_idx'),
        ),
    ]
