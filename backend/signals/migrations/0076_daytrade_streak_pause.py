"""Add the day-trade losing-streak pause and switch it on.

Adds DayTradeStrategyConfig.pause_after_losses (0 = off) and
pause_hours. After that many losing system trades in a row, counted
across days and sessions, new trades are tagged skip_reason
'streak_pause' for pause_hours: they stay visible as paper trades but are
excluded from "taken" stats and never sent live.

Configs on the 0074 top-10 list get 8 losses / 48 hours, the backtested
value: max drawdown $2,217 -> $1,291, worst month -$1,153 -> -$648,
total $9,146 -> $7,831 (Oct 2023 - Nov 2026). Hand-edited configs keep
it off. Reversible.
"""
import importlib

from django.db import migrations, models

TOP10_SYMBOLS = importlib.import_module(
    'signals.migrations.0074_daytrade_direction_cap').NEW_SYMBOLS
NEW_PAUSE_AFTER_LOSSES, NEW_PAUSE_HOURS = 8, 48


def set_pause(apps, losses, hours):
    """Store the pause on configs scanning the top-10 list.

    Args:
        apps: Historical app registry passed by the migration runner.
        losses: pause_after_losses to store.
        hours: pause_hours to store.
    """
    config_model = apps.get_model('signals', 'DayTradeStrategyConfig')
    for config in config_model.objects.all():
        if sorted(config.symbols or []) != sorted(TOP10_SYMBOLS):
            continue
        config.pause_after_losses, config.pause_hours = losses, hours
        config.save(update_fields=['pause_after_losses', 'pause_hours'])


def forward(apps, schema_editor):
    """Turn the pause on at 8 losses / 48 hours."""
    set_pause(apps, NEW_PAUSE_AFTER_LOSSES, NEW_PAUSE_HOURS)


def backward(apps, schema_editor):
    """Turn the pause off."""
    set_pause(apps, 0, 48)


class Migration(migrations.Migration):

    dependencies = [
        ('signals', '0075_daytrade_volatility_filter'),
    ]

    operations = [
        migrations.AddField(
            model_name='daytradestrategyconfig',
            name='pause_after_losses',
            field=models.PositiveIntegerField(
                default=0,
                help_text='Pause after this many losing system trades in a row, across days (0 = off)',
            ),
        ),
        migrations.AddField(
            model_name='daytradestrategyconfig',
            name='pause_hours',
            field=models.PositiveIntegerField(
                default=48,
                help_text='Hours the streak pause lasts; trades opened meanwhile are tagged streak_pause',
            ),
        ),
        migrations.AlterField(
            model_name='daytradepapertrade',
            name='skip_reason',
            field=models.CharField(
                blank=True, db_index=True, default='', max_length=16,
                help_text="Live gate that skipped this trade: ''=taken, 'breaker', 'streak_pause'.",
            ),
        ),
        migrations.RunPython(forward, backward),
    ]
