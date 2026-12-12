"""Unit tests for the day-trade losing-streak pause."""
import importlib
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import mock

from scanner.tasks import daytrade_executor
from signals.models.daytrade import (
    DEFAULT_DAYTRADE_PAUSE_AFTER_LOSSES,
    DEFAULT_DAYTRADE_PAUSE_HOURS,
)
from signals.services import skip_reason
from signals.services.skip_reason import last_pause_start

MIGRATION = importlib.import_module("signals.migrations.0076_daytrade_streak_pause")
T0 = datetime(2026, 12, 1, tzinfo=timezone.utc)


def closes(pnls):
    """(exit_time, pnl) pairs one hour apart starting at T0."""
    return [(T0 + timedelta(hours=i), p) for i, p in enumerate(pnls)]


def fake_model(rows):
    """Paper-trade model whose newest-first query returns ``rows``."""
    query = mock.MagicMock()
    query.filter.return_value.order_by.return_value.values_list.return_value = list(reversed(rows))
    return SimpleNamespace(objects=query)


def test_no_pause_below_threshold():
    """Seven losses in a row do not start an 8-loss pause."""
    assert last_pause_start(closes([-1] * 7), 8) is None


def test_pause_starts_at_eighth_loss():
    """The pause starts at the close that completes the run."""
    assert last_pause_start(closes([-1] * 8), 8) == T0 + timedelta(hours=7)


def test_winner_resets_the_run():
    """A winning close restarts the count."""
    assert last_pause_start(closes([-1] * 7 + [5] + [-1] * 7), 8) is None


def test_count_restarts_after_a_pause():
    """A second pause needs a fresh run of eight losses."""
    assert last_pause_start(closes([-1] * 12), 8) == T0 + timedelta(hours=7)
    assert last_pause_start(closes([-1] * 16), 8) == T0 + timedelta(hours=15)


def test_flat_close_counts_as_loss():
    """A zero result is not a winner (fees make it a loss)."""
    assert last_pause_start(closes([-1] * 7 + [0]), 8) is not None


def test_reason_during_and_after_pause():
    """'streak_pause' within the window, '' once it has passed."""
    model = fake_model(closes([-1] * 8))
    started = T0 + timedelta(hours=7)
    assert skip_reason.streak_pause_reason(model, {}, 8, 48, now=started + timedelta(hours=47)) == "streak_pause"
    assert skip_reason.streak_pause_reason(model, {}, 8, 48, now=started + timedelta(hours=48)) == ""


def test_reason_off_when_disabled():
    """With 0 losses configured nothing is queried."""
    model = fake_model([])
    assert skip_reason.streak_pause_reason(model, {}, 0, 48) == ""
    model.objects.filter.assert_not_called()


def test_executor_prefers_streak_pause_tag():
    """The pause tag wins over the daily breaker tag."""
    cfg = SimpleNamespace(pause_after_losses=8, pause_hours=48)
    with mock.patch.object(skip_reason, "streak_pause_reason", return_value="streak_pause"), \
            mock.patch.object(daytrade_executor, "_breaker_skip_reason", return_value="breaker"):
        assert daytrade_executor._skip_reason(cfg) == "streak_pause"
    with mock.patch.object(skip_reason, "streak_pause_reason", return_value=""), \
            mock.patch.object(daytrade_executor, "_breaker_skip_reason", return_value="breaker"):
        assert daytrade_executor._skip_reason(cfg) == "breaker"


def test_executor_survives_errors():
    """A failing pause check never blocks a trade from opening."""
    with mock.patch.object(skip_reason, "streak_pause_reason", side_effect=RuntimeError("db")):
        assert daytrade_executor._streak_pause_reason(SimpleNamespace(pause_after_losses=8, pause_hours=48)) == ""


class FakeConfig:
    """Stand-in for a DayTradeStrategyConfig row."""

    def __init__(self, symbols):
        self.symbols = symbols
        self.pause_after_losses, self.pause_hours = 0, 48
        self.saved = False

    def save(self, update_fields=None):
        """Record that the row was written."""
        self.saved = True


def fake_apps(configs):
    """App registry whose config model returns ``configs``."""
    model = SimpleNamespace(objects=SimpleNamespace(all=lambda: configs))
    return SimpleNamespace(get_model=lambda app, name: model)


def test_migration_turns_pause_on_and_off():
    """Top-10 configs get 8 / 48; reverse turns it off; custom lists untouched."""
    top10, custom = FakeConfig(list(MIGRATION.TOP10_SYMBOLS)), FakeConfig(["BTCUSDT"])
    MIGRATION.forward(fake_apps([top10, custom]), None)
    assert (top10.pause_after_losses, top10.pause_hours) == (8, 48)
    assert not custom.saved
    MIGRATION.backward(fake_apps([top10]), None)
    assert top10.pause_after_losses == 0


def test_fresh_install_defaults_match_migration():
    """New installs get the same pause the migration applies."""
    assert (DEFAULT_DAYTRADE_PAUSE_AFTER_LOSSES, DEFAULT_DAYTRADE_PAUSE_HOURS) == (
        MIGRATION.NEW_PAUSE_AFTER_LOSSES, MIGRATION.NEW_PAUSE_HOURS)
