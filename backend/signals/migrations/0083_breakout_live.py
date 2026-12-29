"""Breakout-retest live execution switch, slot share and trade link."""
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('signals', '0082_breakout_funding_tags'),
    ]

    operations = [
        migrations.AddField(
            model_name='futurestradingsettings',
            name='breakout_live_enabled',
            field=models.BooleanField(
                default=False,
                help_text=(
                    'Place REAL Binance orders when the breakout-retest bot fills a paper '
                    'trade (still requires the global is_enabled switch).'
                ),
            ),
        ),
        migrations.AddField(
            model_name='futurestradingsettings',
            name='breakout_max_live_trades',
            field=models.PositiveIntegerField(
                default=2,
                help_text=(
                    'Most live breakout-retest positions open at once; its share of the '
                    'max_concurrent_trades slots.'
                ),
            ),
        ),
        migrations.AddField(
            model_name='breakoutretestpapertrade',
            name='live_trade_id',
            field=models.PositiveIntegerField(
                blank=True, null=True, help_text='FuturesTrade id of the live order sent for this trade',
            ),
        ),
    ]
