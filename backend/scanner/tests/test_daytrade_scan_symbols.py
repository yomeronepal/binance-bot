"""Unit tests for the day-trade scan-list data migration."""
import importlib
from types import SimpleNamespace

MIGRATION = importlib.import_module("signals.migrations.0073_daytrade_scan_symbols")


class FakeConfig:
    """Stand-in for a DayTradeStrategyConfig row."""

    def __init__(self, symbols):
        self.symbols = symbols
        self.saved = False

    def save(self, update_fields=None):
        """Record that the row was written."""
        self.saved = True


def fake_apps(configs):
    """App registry whose config model returns ``configs``."""
    model = SimpleNamespace(objects=SimpleNamespace(all=lambda: configs))
    return SimpleNamespace(get_model=lambda app, name: model)


def test_forward_replaces_old_default_list():
    """A config on the 4 majors moves to the 17-coin list."""
    config = FakeConfig(["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT"])
    MIGRATION.forward(fake_apps([config]), None)
    assert config.symbols == MIGRATION.NEW_SYMBOLS
    assert config.saved


def test_forward_keeps_custom_list():
    """A hand-edited list is left untouched."""
    config = FakeConfig(["*"])
    MIGRATION.forward(fake_apps([config]), None)
    assert config.symbols == ["*"]
    assert not config.saved


def test_backward_restores_old_list():
    """The reverse puts the 4 majors back."""
    config = FakeConfig(list(MIGRATION.NEW_SYMBOLS))
    MIGRATION.backward(fake_apps([config]), None)
    assert config.symbols == MIGRATION.OLD_SYMBOLS


def test_0074_starts_from_this_migrations_list():
    """The follow-up migration only rewrites configs on this list."""
    follow_up = importlib.import_module("signals.migrations.0074_daytrade_direction_cap")
    assert follow_up.PREVIOUS_SYMBOLS == MIGRATION.NEW_SYMBOLS
