"""Breakout-retest paper engine: config, setups and paper trades."""
from decimal import Decimal
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('signals', '0077_stock_meanrev'),
    ]

    operations = [
        migrations.CreateModel(
            name='BreakoutRetestConfig',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(default='default', max_length=50, unique=True)),
                ('enabled', models.BooleanField(default=False, help_text='Master switch for the breakout-retest paper engine')),
                ('symbols', models.JSONField(blank=True, default=list, help_text='Symbols to scan (default: the 10 backtested coins)')),
                ('lookback', models.PositiveIntegerField(default=20, help_text='Bars in the broken range')),
                ('retest_bars', models.PositiveIntegerField(default=12, help_text='Bars allowed for the retest')),
                ('entry_bars', models.PositiveIntegerField(default=4, help_text='Bars the stop order stays valid')),
                ('min_stop_pct', models.FloatField(default=3.0, help_text='Minimum stop distance from entry (%)')),
                ('rr', models.FloatField(default=2.0, help_text='Target as a multiple of the stop distance')),
                ('btc_gate_longs', models.BooleanField(default=True, help_text="Longs only while BTC's daily close is above its 50-day SMA")),
                ('max_hold_hours', models.PositiveIntegerField(default=120, help_text='Close after this long')),
                ('daily_stop_r', models.FloatField(default=3.0, help_text='No new entries after losing this many R today (UTC)')),
                ('daily_stop_losses', models.PositiveIntegerField(default=3, help_text='No new entries after this many losses in a row today (UTC)')),
                ('account_equity', models.DecimalField(decimal_places=2, default=Decimal('10000'), help_text='Starting paper equity (USDT)', max_digits=14)),
                ('risk_per_trade_pct', models.FloatField(default=0.5, help_text='Percent of equity risked per trade')),
                ('leverage', models.PositiveIntegerField(default=10)),
                ('taker_fee', models.DecimalField(decimal_places=6, default=Decimal('0.0004'), max_digits=8)),
                ('maker_fee', models.DecimalField(decimal_places=6, default=Decimal('0.0002'), max_digits=8)),
                ('slippage_rate', models.DecimalField(decimal_places=6, default=Decimal('0.0002'), max_digits=8)),
                ('funding_rate_8h', models.DecimalField(decimal_places=6, default=Decimal('0.0001'), max_digits=8)),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
            options={
                'verbose_name': 'Breakout Retest Config',
                'verbose_name_plural': 'Breakout Retest Config',
                'db_table': 'breakout_retest_config',
            },
        ),
        migrations.CreateModel(
            name='BreakoutRetestPaperTrade',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('symbol', models.CharField(db_index=True, max_length=20)),
                ('direction', models.CharField(choices=[('LONG', 'Long'), ('SHORT', 'Short')], max_length=10)),
                ('entry_price', models.DecimalField(decimal_places=8, max_digits=20)),
                ('stop_loss', models.DecimalField(decimal_places=8, max_digits=20)),
                ('take_profit', models.DecimalField(decimal_places=8, max_digits=20)),
                ('stop_pct', models.DecimalField(decimal_places=4, help_text='Stop distance (%)', max_digits=8)),
                ('quantity', models.DecimalField(decimal_places=8, max_digits=24)),
                ('notional', models.DecimalField(decimal_places=2, max_digits=14)),
                ('position_size', models.DecimalField(decimal_places=2, help_text='Margin (USDT)', max_digits=14)),
                ('risk_amount', models.DecimalField(decimal_places=2, help_text='USDT risked to the stop', max_digits=14)),
                ('leverage', models.PositiveIntegerField(default=10)),
                ('entry_time', models.DateTimeField(help_text='Open time of the 1m bar that filled')),
                ('checked_until', models.DateTimeField(help_text='Next 1m bar the monitor has not seen')),
                ('exit_price', models.DecimalField(blank=True, decimal_places=8, max_digits=20, null=True)),
                ('exit_time', models.DateTimeField(blank=True, null=True)),
                ('status', models.CharField(choices=[('OPEN', 'Open'), ('CLOSED_TP', 'Closed - Take Profit'), ('CLOSED_SL', 'Closed - Stop Loss'), ('CLOSED_TIME', 'Closed - Time Exit'), ('CLOSED_MANUAL', 'Closed - Manual')], db_index=True, default='OPEN', max_length=14)),
                ('r_multiple', models.DecimalField(decimal_places=4, default=0, max_digits=10)),
                ('profit_loss', models.DecimalField(decimal_places=8, default=0, help_text='Net (USDT)', max_digits=20)),
                ('fees_paid', models.DecimalField(decimal_places=8, default=0, max_digits=20)),
                ('funding_paid', models.DecimalField(decimal_places=8, default=0, max_digits=20)),
                ('profit_loss_percentage', models.DecimalField(decimal_places=4, default=0, max_digits=10)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
            ],
            options={
                'verbose_name': 'Breakout Retest Paper Trade',
                'verbose_name_plural': 'Breakout Retest Paper Trades',
                'db_table': 'breakout_retest_paper_trades',
                'ordering': ['-created_at'],
            },
        ),
        migrations.CreateModel(
            name='BreakoutRetestSetup',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('symbol', models.CharField(db_index=True, max_length=20)),
                ('direction', models.CharField(choices=[('LONG', 'Long'), ('SHORT', 'Short')], max_length=10)),
                ('breakout_time', models.DateTimeField(help_text='Close time of the breakout candle')),
                ('confirm_time', models.DateTimeField(help_text='Close time of the confirmation candle')),
                ('level', models.DecimalField(decimal_places=8, max_digits=20)),
                ('trigger_price', models.DecimalField(decimal_places=8, max_digits=20)),
                ('structure_stop', models.DecimalField(decimal_places=8, max_digits=20)),
                ('atr', models.DecimalField(decimal_places=8, max_digits=20)),
                ('valid_until', models.DateTimeField()),
                ('checked_until', models.DateTimeField(help_text='Next 1m bar the monitor has not seen')),
                ('status', models.CharField(choices=[('PENDING', 'Pending'), ('FILLED', 'Filled'), ('EXPIRED', 'Expired'), ('SKIPPED', 'Skipped')], db_index=True, default='PENDING', max_length=10)),
                ('skip_reason', models.CharField(blank=True, default='', max_length=30)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
            ],
            options={
                'verbose_name': 'Breakout Retest Setup',
                'verbose_name_plural': 'Breakout Retest Setups',
                'db_table': 'breakout_retest_setups',
                'ordering': ['-created_at'],
                'indexes': [models.Index(fields=['status', '-created_at'], name='breakout_re_status_bdf2a9_idx')],
            },
        ),
        migrations.AddConstraint(
            model_name='breakoutretestsetup',
            constraint=models.UniqueConstraint(fields=('symbol', 'breakout_time'), name='breakout_setup_per_breakout'),
        ),
        migrations.AddField(
            model_name='breakoutretestpapertrade',
            name='setup',
            field=models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='trade', to='signals.breakoutretestsetup'),
        ),
        migrations.AddIndex(
            model_name='breakoutretestpapertrade',
            index=models.Index(fields=['symbol', 'status'], name='breakout_re_symbol_90085a_idx'),
        ),
        migrations.AddIndex(
            model_name='breakoutretestpapertrade',
            index=models.Index(fields=['status', '-created_at'], name='breakout_re_status_f5e112_idx'),
        ),
    ]
