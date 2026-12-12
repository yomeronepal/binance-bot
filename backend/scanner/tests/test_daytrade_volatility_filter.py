"""Unit tests for the day-trade entry volatility filter."""
import importlib
from types import SimpleNamespace
from unittest import mock

import numpy as np
import pandas as pd

from scanner.strategies.daytrade_signal_engine import (
    DayTradeSignalConfig,
    DayTradeSignalEngine,
)
from signals.models.daytrade import DEFAULT_DAYTRADE_MAX_ENTRY_ATR_PCT

MIGRATION = importlib.import_module("signals.migrations.0075_daytrade_volatility_filter")


class FakeConfig:
    """Stand-in for a DayTradeStrategyConfig row."""

    def __init__(self, symbols, max_entry_atr_pct=0.0):
        self.symbols = symbols
        self.max_entry_atr_pct = max_entry_atr_pct
        self.saved = False

    def save(self, update_fields=None):
        """Record that the row was written."""
        self.saved = True


def fake_apps(configs):
    """App registry whose config model returns ``configs``."""
    model = SimpleNamespace(objects=SimpleNamespace(all=lambda: configs))
    return SimpleNamespace(get_model=lambda app, name: model)


def candles(n, atr_ratio):
    """15m-like frame whose ATR is roughly ``atr_ratio`` of price."""
    close = np.full(n, 100.0)
    return pd.DataFrame({
        "open": close, "high": close * (1 + atr_ratio / 2),
        "low": close * (1 - atr_ratio / 2), "close": close,
        "volume": np.full(n, 1000.0),
    }, index=pd.date_range("2026-01-01", periods=n, freq="15min", tz="UTC"))


def test_filter_off_by_default():
    """With 0 every signal passes."""
    assert DayTradeSignalConfig().volatility_ok(50.0, 100.0)


def test_filter_limit():
    """ATR at the limit passes, above it is dropped."""
    cfg = DayTradeSignalConfig(max_entry_atr_pct=1.0)
    assert cfg.volatility_ok(1.0, 100.0)
    assert not cfg.volatility_ok(1.01, 100.0)
    assert not cfg.volatility_ok(1.0, 0.0)


def test_from_db_reads_limit():
    """from_db carries the limit through."""
    row = mock.MagicMock(max_entry_atr_pct=1.0, allowed_direction="BOTH", long_btc_sma_days=0,
                         symbols=["BTCUSDT"], sl_percentage=2.5, tp_percentage=6.0, margin_per_trade=100)
    assert DayTradeSignalConfig.from_db(row).max_entry_atr_pct == 1.0


def test_evaluate_drops_volatile_entry():
    """evaluate stops before scoring when the entry ATR is too high."""
    engine = DayTradeSignalEngine(DayTradeSignalConfig(max_entry_atr_pct=1.0))
    with mock.patch.object(engine, "_has_enough_data", return_value=True), \
            mock.patch.object(engine, "_higher_tf_trend", return_value="BEARISH"), \
            mock.patch.object(engine, "_trend_strength_ok", return_value=True), \
            mock.patch.object(engine, "_regime_ok") as regime:
        assert engine.evaluate("SOLUSDT", candles(60, 0.05), candles(60, 0.05)) is None
        regime.assert_not_called()


def test_evaluate_keeps_calm_entry():
    """A calm entry candle reaches the next filter."""
    engine = DayTradeSignalEngine(DayTradeSignalConfig(max_entry_atr_pct=1.0))
    with mock.patch.object(engine, "_has_enough_data", return_value=True), \
            mock.patch.object(engine, "_higher_tf_trend", return_value="BEARISH"), \
            mock.patch.object(engine, "_trend_strength_ok", return_value=True), \
            mock.patch.object(engine, "_regime_ok", return_value=False) as regime:
        assert engine.evaluate("SOLUSDT", candles(60, 0.005), candles(60, 0.005)) is None
        regime.assert_called_once()


def test_migration_turns_filter_on():
    """A config on the top-10 list gets 1.0."""
    config = FakeConfig(list(MIGRATION.TOP10_SYMBOLS))
    MIGRATION.forward(fake_apps([config]), None)
    assert config.max_entry_atr_pct == 1.0 and config.saved


def test_migration_keeps_custom_config():
    """A hand-edited list keeps the filter off."""
    config = FakeConfig(["BTCUSDT"])
    MIGRATION.forward(fake_apps([config]), None)
    assert not config.saved and config.max_entry_atr_pct == 0.0


def test_migration_reverse():
    """The reverse turns the filter off."""
    config = FakeConfig(list(MIGRATION.TOP10_SYMBOLS), max_entry_atr_pct=1.0)
    MIGRATION.backward(fake_apps([config]), None)
    assert config.max_entry_atr_pct == 0.0


def test_fresh_install_default_matches_migration():
    """New installs get the same limit the migration applies."""
    assert DEFAULT_DAYTRADE_MAX_ENTRY_ATR_PCT == MIGRATION.NEW_MAX_ATR_PCT
