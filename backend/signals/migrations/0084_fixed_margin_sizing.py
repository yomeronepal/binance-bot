"""Fixed $100 x 10x sizing for every paper bot, like Day Trading."""
from decimal import Decimal
from django.db import migrations, models


CONFIGS = ('BreakoutRetestConfig', 'OrderBlockStrategyConfig',
           'StockFvgConfig', 'StockMeanRevConfig')


def use_day_trading_sizing(apps, schema_editor):
    """Set every existing bot config to 100 USDT margin at 10x.

    Args:
        apps: Historical app registry.
        schema_editor: Unused.
    """
    for name in CONFIGS:
        apps.get_model('signals', name).objects.update(
            margin_per_trade=Decimal('100.00'), leverage=10)


class Migration(migrations.Migration):

    dependencies = [
        ('signals', '0083_breakout_live'),
    ]

    operations = [
        migrations.RemoveField(
            model_name='breakoutretestconfig',
            name='risk_per_trade_pct',
        ),
        migrations.RemoveField(
            model_name='orderblockstrategyconfig',
            name='risk_per_trade_pct',
        ),
        migrations.RemoveField(
            model_name='stockfvgconfig',
            name='risk_per_trade_pct',
        ),
        migrations.AddField(
            model_name='breakoutretestconfig',
            name='margin_per_trade',
            field=models.DecimalField(decimal_places=2, default=Decimal('100.00'), help_text='Fixed margin (USDT) per trade; position = margin x leverage', max_digits=12),
        ),
        migrations.AddField(
            model_name='orderblockstrategyconfig',
            name='margin_per_trade',
            field=models.DecimalField(decimal_places=2, default=Decimal('100.00'), help_text='Fixed margin (USDT) per trade; position = margin x leverage', max_digits=12),
        ),
        migrations.AddField(
            model_name='stockfvgconfig',
            name='margin_per_trade',
            field=models.DecimalField(decimal_places=2, default=Decimal('100.00'), help_text='Fixed margin (USDT) per trade; position = margin x leverage', max_digits=12),
        ),
        migrations.AddField(
            model_name='stockmeanrevconfig',
            name='margin_per_trade',
            field=models.DecimalField(decimal_places=2, default=Decimal('100.00'), help_text='Fixed margin (USDT) per trade; position = margin x leverage', max_digits=12),
        ),
        migrations.AlterField(
            model_name='orderblockstrategyconfig',
            name='account_equity',
            field=models.DecimalField(decimal_places=2, default=Decimal('10000'), help_text='Starting paper equity (USDT)', max_digits=14),
        ),
        migrations.AlterField(
            model_name='stockfvgconfig',
            name='leverage',
            field=models.PositiveIntegerField(default=10),
        ),
        migrations.AlterField(
            model_name='stockmeanrevconfig',
            name='leverage',
            field=models.PositiveIntegerField(default=10),
        ),
        migrations.AlterField(
            model_name='stockmeanrevconfig',
            name='max_positions',
            field=models.PositiveIntegerField(default=5, help_text='Open positions at most'),
        ),
        migrations.RunPython(use_day_trading_sizing, migrations.RunPython.noop),
    ]
