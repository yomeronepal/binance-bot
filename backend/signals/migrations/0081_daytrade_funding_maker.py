"""Day-trade switches for the funding filter and maker-fee targets."""
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('signals', '0080_trade_journal_note'),
    ]

    operations = [
        migrations.AddField(
            model_name='daytradestrategyconfig',
            name='funding_filter_enabled',
            field=models.BooleanField(
                default=False,
                help_text=(
                    'Skip shorts when 3-day funding < 0 and longs when > 0.01%/8h '
                    '(off = record the funding tag only)'
                ),
            ),
        ),
        migrations.AddField(
            model_name='daytradestrategyconfig',
            name='tp_maker_fee',
            field=models.BooleanField(
                default=False,
                help_text=(
                    'Book paper take-profit exits at the maker fee with no slippage, as a '
                    'resting limit target would. Live orders still use TAKE_PROFIT_MARKET.'
                ),
            ),
        ),
    ]
