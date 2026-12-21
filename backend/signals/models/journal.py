"""Personal trade-journal notes on bot signals and trades."""
from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


class TradeJournalNote(models.Model):
    """One user's notes and tags on a bot signal or trade."""

    TAG_CHOICES = ['followed', 'skipped', 'mistake', 'good setup', 'bad setup', 'lesson']

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='journal_notes')
    bot = models.CharField(max_length=20, help_text=_("daytrade, breakout or stockfvg"))
    kind = models.CharField(max_length=10, help_text=_("signal or trade"))
    object_id = models.PositiveIntegerField()
    text = models.TextField(blank=True, default='')
    tags = models.JSONField(default=list, blank=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'trade_journal_notes'
        ordering = ['-updated_at']
        constraints = [
            models.UniqueConstraint(fields=['user', 'bot', 'kind', 'object_id'], name='journal_note_unique'),
        ]
        verbose_name = _('Trade Journal Note')
        verbose_name_plural = _('Trade Journal Notes')

    def __str__(self):
        return f'{self.bot}/{self.kind}/{self.object_id} by {self.user_id}'
