import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('signals', '0084_fixed_margin_sizing'),
    ]

    operations = [
        migrations.AddField(
            model_name='daytradestrategyconfig',
            name='vol_pause_enabled',
            field=models.BooleanField(default=True, help_text="No new entries while BTC's 30-day volatility (at the last daily close) is above the limit; signals are kept as EXPIRED with skip reason vol_pause"),
        ),
        migrations.AddField(
            model_name='daytradestrategyconfig',
            name='vol_pause_max_pct',
            field=models.FloatField(default=55.0, help_text='Volatility pause limit, annualised % (backtest: 55)', validators=[django.core.validators.MinValueValidator(10.0), django.core.validators.MaxValueValidator(300.0)]),
        ),
    ]
