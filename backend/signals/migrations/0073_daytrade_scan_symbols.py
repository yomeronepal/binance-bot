"""Move the day-trade scan list from the 4 majors to 17 chosen coins.

Only configs still on the old default list are changed, so a list an
operator edited by hand is left alone. The reverse restores the old
list on configs that hold exactly the new one.
"""
from django.db import migrations

OLD_SYMBOLS = ['BTCUSDT', 'ETHUSDT', 'SOLUSDT', 'BNBUSDT']
NEW_SYMBOLS = [
    'BTCUSDT', 'SOLUSDT', 'DOGEUSDT', 'ARBUSDT',
    'ETHUSDT', 'BNBUSDT', 'AVAXUSDT', 'HBARUSDT', 'ICPUSDT',
    'SEIUSDT', 'XLMUSDT', 'DOTUSDT', 'SUIUSDT', 'ADAUSDT',
    'WLDUSDT', 'ATOMUSDT', 'LINKUSDT',
]


def replace_symbols(apps, current, target):
    """Set ``target`` on every config whose symbols equal ``current``.

    Args:
        apps: Historical app registry passed by the migration runner.
        current: Symbol list a config must match to be updated.
        target: Symbol list to store.
    """
    config_model = apps.get_model('signals', 'DayTradeStrategyConfig')
    for config in config_model.objects.all():
        if sorted(config.symbols or []) == sorted(current):
            config.symbols = list(target)
            config.save(update_fields=['symbols'])


def forward(apps, schema_editor):
    """Apply the 17-coin scan list."""
    replace_symbols(apps, OLD_SYMBOLS, NEW_SYMBOLS)


def backward(apps, schema_editor):
    """Restore the 4-major scan list."""
    replace_symbols(apps, NEW_SYMBOLS, OLD_SYMBOLS)


class Migration(migrations.Migration):

    dependencies = [
        ('signals', '0072_daytradepapertrade_skip_reason_and_more'),
    ]

    operations = [
        migrations.RunPython(forward, backward),
    ]
