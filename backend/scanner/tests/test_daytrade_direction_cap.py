"""Unit tests for the day-trade direction filter, long gate and exposure cap."""
import asyncio
import importlib
from types import SimpleNamespace
from unittest import mock

import pandas as pd

from scanner.strategies.daytrade_signal_engine import (
    DayTradeSignalConfig,
    DayTradeSignalEngine,
    btc_above_sma,
)
from scanner.tasks import daytrade_executor, daytrade_scanner
from signals.models.daytrade import (
    DEFAULT_DAYTRADE_DIRECTION,
    DEFAULT_DAYTRADE_LONG_BTC_SMA_DAYS,
    DEFAULT_DAYTRADE_MAX_SAME_DIRECTION,
    DEFAULT_DAYTRADE_SYMBOLS,
)

MIGRATION = importlib.import_module("signals.migrations.0074_daytrade_direction_cap")


class FakeConfig:
    """Stand-in for a DayTradeStrategyConfig row."""

    def __init__(self, symbols, **settings):
        self.symbols = symbols
        self.allowed_direction = settings.get("allowed_direction", "BOTH")
        self.max_open_same_direction = settings.get("max_open_same_direction", 0)
        self.long_btc_sma_days = settings.get("long_btc_sma_days", 0)
        self.saved = False

    def save(self, update_fields=None):
        """Record that the row was written."""
        self.saved = True


def fake_apps(configs):
    """App registry whose config model returns ``configs``."""
    model = SimpleNamespace(objects=SimpleNamespace(all=lambda: configs))
    return SimpleNamespace(get_model=lambda app, name: model)


def daily(closes):
    """Daily candle frame with the given closes."""
    return pd.DataFrame({"close": closes})


def test_both_allows_long_and_short():
    """The default lets the engine signal either side."""
    cfg = DayTradeSignalConfig()
    assert cfg.direction_allowed("LONG") and cfg.direction_allowed("SHORT")


def test_short_only_blocks_longs():
    """SHORT drops long candidates and keeps shorts."""
    cfg = DayTradeSignalConfig(allowed_direction="SHORT")
    assert not cfg.direction_allowed("LONG")
    assert cfg.direction_allowed("SHORT")


def test_from_db_reads_new_settings():
    """from_db carries the direction and long gate through."""
    row = mock.MagicMock(allowed_direction="BOTH", long_btc_sma_days=50, symbols=["BTCUSDT"],
                         sl_percentage=2.5, tp_percentage=6.0, margin_per_trade=100)
    cfg = DayTradeSignalConfig.from_db(row)
    assert (cfg.allowed_direction, cfg.long_btc_sma_days) == ("BOTH", 50)


def test_btc_above_sma():
    """The gate compares the last close with the N-day average."""
    assert btc_above_sma(daily([1, 1, 1, 2]), 4)
    assert not btc_above_sma(daily([2, 2, 2, 1]), 4)
    assert not btc_above_sma(daily([1, 2]), 4)


def test_long_gate_off_by_default():
    """Without long_btc_sma_days longs are never gated."""
    assert DayTradeSignalEngine(DayTradeSignalConfig()).long_gate_open()


def test_long_gate_follows_market_state():
    """With the gate on, longs open only when BTC is above its average."""
    engine = DayTradeSignalEngine(DayTradeSignalConfig(long_btc_sma_days=50))
    assert not engine.long_gate_open()
    engine.long_market_ok = False
    assert not engine.long_gate_open()
    engine.long_market_ok = True
    assert engine.long_gate_open()


def test_scanner_gate_reads_btc_daily():
    """The scanner fetches BTC daily candles and drops the forming one."""
    cfg = DayTradeSignalConfig(long_btc_sma_days=3)
    klines = [[0, "1", "1", "1", c, "1", 0, "0", 0, "0", "0", "0"] for c in ("1", "1", "3", "0")]
    client = SimpleNamespace(get_klines=mock.AsyncMock(return_value=klines))
    assert asyncio.run(daytrade_scanner._long_market_ok(client, cfg)) is True
    client.get_klines.assert_awaited_once_with("BTCUSDT", interval="1d", limit=5)


def test_scanner_gate_closes_longs_on_fetch_error():
    """If BTC data cannot be fetched, longs stay closed for the scan."""
    cfg = DayTradeSignalConfig(long_btc_sma_days=50)
    client = SimpleNamespace(get_klines=mock.AsyncMock(side_effect=RuntimeError("down")))
    assert asyncio.run(daytrade_scanner._long_market_ok(client, cfg)) is None


def test_scanner_gate_skipped_when_off():
    """No BTC request is made when the gate is off."""
    client = SimpleNamespace(get_klines=mock.AsyncMock())
    assert asyncio.run(daytrade_scanner._long_market_ok(client, DayTradeSignalConfig())) is True
    client.get_klines.assert_not_called()


def test_cap_rule():
    """The cap refuses a trade only once the limit is filled."""
    assert not daytrade_executor.direction_cap_reached(5, 6)
    assert daytrade_executor.direction_cap_reached(6, 6)
    assert not daytrade_executor.direction_cap_reached(50, 0)


def test_no_cap_skips_the_query():
    """With cap 0 no trades are counted."""
    with mock.patch("signals.models.daytrade.DayTradePaperTrade") as model:
        assert not daytrade_executor._direction_capped("SHORT", SimpleNamespace(max_open_same_direction=0))
        model.objects.filter.assert_not_called()


def test_capped_signal_is_expired():
    """A signal refused by the cap is expired with a reason, not left ACTIVE."""
    signal = mock.MagicMock(status="ACTIVE", meta={"conditions": {}}, direction="SHORT", symbol="SOLUSDT")
    daytrade_executor._expire_capped_signal(signal)
    assert signal.status == "EXPIRED"
    assert signal.meta["skip_reason"] == "direction_cap"
    signal.save.assert_called_once()


def test_migration_moves_default_config():
    """A config on the 17-coin default gets the backtested setup."""
    config = FakeConfig(list(MIGRATION.PREVIOUS_SYMBOLS))
    MIGRATION.forward(fake_apps([config]), None)
    assert config.symbols == MIGRATION.NEW_SYMBOLS
    assert (config.allowed_direction, config.max_open_same_direction, config.long_btc_sma_days) == (
        "BOTH", 6, 50)


def test_migration_keeps_custom_config():
    """A hand-edited list is left alone."""
    config = FakeConfig(["BTCUSDT"])
    MIGRATION.forward(fake_apps([config]), None)
    assert not config.saved and config.long_btc_sma_days == 0


def test_migration_reverse():
    """The reverse restores the 17 coins, no cap, gate off."""
    config = FakeConfig(list(MIGRATION.NEW_SYMBOLS), max_open_same_direction=6, long_btc_sma_days=50)
    MIGRATION.backward(fake_apps([config]), None)
    assert (config.max_open_same_direction, config.long_btc_sma_days) == (0, 0)
    assert config.symbols == MIGRATION.PREVIOUS_SYMBOLS


def test_fresh_install_defaults_match_migration():
    """New installs get the same setup the migration applies."""
    assert DEFAULT_DAYTRADE_SYMBOLS == MIGRATION.NEW_SYMBOLS
    assert (DEFAULT_DAYTRADE_DIRECTION, DEFAULT_DAYTRADE_MAX_SAME_DIRECTION,
            DEFAULT_DAYTRADE_LONG_BTC_SMA_DAYS) == (
        MIGRATION.NEW_DIRECTION, MIGRATION.NEW_CAP, MIGRATION.NEW_LONG_SMA)
