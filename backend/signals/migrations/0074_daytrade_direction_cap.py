"""Add day-trade direction, exposure and long-gate settings; apply them.

Adds to DayTradeStrategyConfig:
* allowed_direction (BOTH/LONG/SHORT),
* max_open_same_direction (0 = no cap),
* long_btc_sma_days (longs only while BTC > its N-day SMA, 0 = off).

Configs still on the 17-coin default list from 0073 move to the
backtested setup: the top-10 coins, both directions, longs only while
BTC's daily close is above its 50-day average, at most 6 open trades in
one direction. Hand-edited configs keep their values (with the neutral
BOTH / no-cap / gate-off defaults). Reversible.
"""
from django.db import migrations, models

PREVIOUS_SYMBOLS = [
    'BTCUSDT', 'SOLUSDT', 'DOGEUSDT', 'ARBUSDT',
    'ETHUSDT', 'BNBUSDT', 'AVAXUSDT', 'HBARUSDT', 'ICPUSDT',
    'SEIUSDT', 'XLMUSDT', 'DOTUSDT', 'SUIUSDT', 'ADAUSDT',
    'WLDUSDT', 'ATOMUSDT', 'LINKUSDT',
]
NEW_SYMBOLS = [
    'DOTUSDT', 'SEIUSDT', 'AVAXUSDT', 'SOLUSDT', 'DOGEUSDT',
    'ARBUSDT', 'BTCUSDT', 'WLDUSDT', 'ETHUSDT', 'BNBUSDT',
]
NEW_DIRECTION, NEW_CAP, NEW_LONG_SMA = 'BOTH', 6, 50
NEUTRAL = {'allowed_direction': 'BOTH', 'max_open_same_direction': 0, 'long_btc_sma_days': 0}
FIELDS = ['symbols', 'allowed_direction', 'max_open_same_direction', 'long_btc_sma_days']


def apply_setup(apps, current, symbols, settings):
    """Store symbols and settings on configs whose symbols equal ``current``.

    Args:
        apps: Historical app registry passed by the migration runner.
        current: Symbol list a config must match to be updated.
        symbols: Symbol list to store.
        settings: Dict of the three new fields to store.
    """
    config_model = apps.get_model('signals', 'DayTradeStrategyConfig')
    for config in config_model.objects.all():
        if sorted(config.symbols or []) != sorted(current):
            continue
        config.symbols = list(symbols)
        for name, value in settings.items():
            setattr(config, name, value)
        config.save(update_fields=FIELDS)


def forward(apps, schema_editor):
    """Move default configs to the backtested top-10 setup."""
    apply_setup(apps, PREVIOUS_SYMBOLS, NEW_SYMBOLS, {
        'allowed_direction': NEW_DIRECTION,
        'max_open_same_direction': NEW_CAP,
        'long_btc_sma_days': NEW_LONG_SMA,
    })


def backward(apps, schema_editor):
    """Restore the 17-coin, both-direction, uncapped, ungated setup."""
    apply_setup(apps, NEW_SYMBOLS, PREVIOUS_SYMBOLS, NEUTRAL)


class Migration(migrations.Migration):

    dependencies = [
        ('signals', '0073_daytrade_scan_symbols'),
    ]

    operations = [
        migrations.AddField(
            model_name='daytradestrategyconfig',
            name='allowed_direction',
            field=models.CharField(
                choices=[('BOTH', 'Long and short'), ('LONG', 'Long only'), ('SHORT', 'Short only')],
                default='BOTH',
                help_text='Directions the engine may signal; others are dropped before a signal is created',
                max_length=5,
            ),
        ),
        migrations.AddField(
            model_name='daytradestrategyconfig',
            name='max_open_same_direction',
            field=models.PositiveIntegerField(
                default=0,
                help_text='Max open paper trades in one direction; extra signals expire (0 = no cap)',
            ),
        ),
        migrations.AddField(
            model_name='daytradestrategyconfig',
            name='long_btc_sma_days',
            field=models.PositiveIntegerField(
                default=0,
                help_text="Longs only while BTC's last daily close is above its N-day average (0 = off)",
            ),
        ),
        migrations.RunPython(forward, backward),
    ]
