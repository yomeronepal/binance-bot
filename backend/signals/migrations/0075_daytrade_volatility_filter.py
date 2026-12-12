"""Add the day-trade entry volatility filter and switch it on.

Adds DayTradeStrategyConfig.max_entry_atr_pct: signals whose 15m ATR
is above this percentage of the entry price are dropped (0 = off).

Configs on the 0074 top-10 list get 1.0, the backtested value: win rate
32.8% -> 34.2% and $/trade +1.45 -> +2.55 over Oct 2023 - Nov 2026,
better in both halves. Hand-edited configs keep the filter off.
Reversible.
"""
import importlib

from django.db import migrations, models

TOP10_SYMBOLS = importlib.import_module(
    'signals.migrations.0074_daytrade_direction_cap').NEW_SYMBOLS
NEW_MAX_ATR_PCT = 1.0


def set_limit(apps, value):
    """Store ``value`` on configs scanning the top-10 list.

    Args:
        apps: Historical app registry passed by the migration runner.
        value: max_entry_atr_pct to store.
    """
    config_model = apps.get_model('signals', 'DayTradeStrategyConfig')
    for config in config_model.objects.all():
        if sorted(config.symbols or []) != sorted(TOP10_SYMBOLS):
            continue
        config.max_entry_atr_pct = value
        config.save(update_fields=['max_entry_atr_pct'])


def forward(apps, schema_editor):
    """Turn the filter on at the backtested 1.0%."""
    set_limit(apps, NEW_MAX_ATR_PCT)


def backward(apps, schema_editor):
    """Turn the filter off."""
    set_limit(apps, 0.0)


class Migration(migrations.Migration):

    dependencies = [
        ('signals', '0074_daytrade_direction_cap'),
    ]

    operations = [
        migrations.AddField(
            model_name='daytradestrategyconfig',
            name='max_entry_atr_pct',
            field=models.FloatField(
                default=0.0,
                help_text='Skip signals whose entry-timeframe ATR is above this % of the entry price (0 = off)',
            ),
        ),
        migrations.RunPython(forward, backward),
    ]
