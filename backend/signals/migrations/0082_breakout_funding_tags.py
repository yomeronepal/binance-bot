"""Breakout-retest funding switch and setup overlay tags."""
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('signals', '0081_daytrade_funding_maker'),
    ]

    operations = [
        migrations.AddField(
            model_name='breakoutretestconfig',
            name='funding_filter_enabled',
            field=models.BooleanField(
                default=False,
                help_text=(
                    'Skip setups on the crowded side of funding (shorts when the 3-day average '
                    'is below 0, longs when above 0.01%/8h). Off = tag only.'
                ),
            ),
        ),
        migrations.AddField(
            model_name='breakoutretestsetup',
            name='meta',
            field=models.JSONField(
                blank=True, default=dict, help_text='Funding and volatility tags recorded at the scan',
            ),
        ),
    ]
