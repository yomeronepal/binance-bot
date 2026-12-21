"""Create the trade journal notes table."""
from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('signals', '0079_stock_fvg'),
    ]

    operations = [
        migrations.CreateModel(
            name='TradeJournalNote',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('bot', models.CharField(help_text='daytrade, breakout or stockfvg', max_length=20)),
                ('kind', models.CharField(help_text='signal or trade', max_length=10)),
                ('object_id', models.PositiveIntegerField()),
                ('text', models.TextField(blank=True, default='')),
                ('tags', models.JSONField(blank=True, default=list)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('user', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='journal_notes', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'verbose_name': 'Trade Journal Note',
                'verbose_name_plural': 'Trade Journal Notes',
                'db_table': 'trade_journal_notes',
                'ordering': ['-updated_at'],
            },
        ),
        migrations.AddConstraint(
            model_name='tradejournalnote',
            constraint=models.UniqueConstraint(fields=('user', 'bot', 'kind', 'object_id'), name='journal_note_unique'),
        ),
    ]
